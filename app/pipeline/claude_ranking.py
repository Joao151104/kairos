"""Etapa final do funil: uma única chamada ao Claude compara os ~30 candidatos
e devolve o top N em JSON. Critérios em assets/prompts/comparative_ranking_criteria.md.

Backends: "cli" usa `claude -p` com o login da assinatura (se ANTHROPIC_API_KEY
estiver no ambiente, a CLI passa a cobrar pela API); "api" usa o SDK.
"""

import json
import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.config import get_settings
from app.schemas.segment import ClaudeRankResult

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

CLIP_JSON_SCHEMA = json.dumps(
    {
        "type": "object",
        "properties": {
            "clips": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "rank": {"type": "integer"},
                        "score": {"type": "number"},
                        "reason": {"type": "string"},
                        "title": {"type": "string", "maxLength": 40},
                    },
                    "required": ["id", "rank", "score", "reason", "title"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["clips"],
        "additionalProperties": False,
    }
)


def load_comparative_ranking_criteria() -> str:
    settings = get_settings()
    return settings.comparative_ranking_criteria_path.read_text(encoding="utf-8")


def _strip_markdown_fences(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        if text.endswith("```"):
            text = text.rsplit("```", 1)[0]
        if text.startswith("json"):
            text = text[len("json") :]
    return text.strip()


def parse_ranking_response(raw_text: str) -> ClaudeRankResult:
    cleaned = _strip_markdown_fences(raw_text)
    data = json.loads(cleaned)
    return ClaudeRankResult(**data)


def build_candidates_prompt(candidates: list[dict], *, final_clip_count: int) -> str:
    # ids sequenciais (1..N) em vez do UUID para o prompt ficar curto
    lines = [
        f"Compare os {len(candidates)} candidatos abaixo entre si e selecione os "
        f"{final_clip_count} melhores, seguindo os critérios do system prompt.\n"
    ]
    for c in candidates:
        duration = c["end"] - c["start"]
        lines.append(f"[{c['id']}] ({c['start']:.0f}s–{c['end']:.0f}s, {duration:.0f}s): {c['text']}")
    return "\n".join(lines)


@dataclass
class RankingOutcome:
    result: ClaudeRankResult | None
    usage: dict = field(default_factory=dict)


# US$ por 1M tokens (entrada, saída), para estimar o custo no backend api
API_PRICES_PER_MTOK = {
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-haiku-5-5": (0.10, 0.50),
}


def _call_claude_cli(prompt: str) -> tuple[str, dict]:
    # sem ferramentas, então não tem prompt de permissão travando o modo headless
    settings = get_settings()
    result = subprocess.run(
        [
            "claude",
            "-p",
            prompt,
            "--system-prompt",
            load_comparative_ranking_criteria(),
            "--tools",
            "",
            "--model",
            settings.anthropic_model,
            "--output-format",
            "json",
            "--json-schema",
            CLIP_JSON_SCHEMA,
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=settings.claude_ranking_timeout_seconds,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"claude CLI saiu com código {result.returncode}")

    payload = json.loads(result.stdout)
    usage = payload.get("usage") or {}
    return json.dumps(payload["structured_output"]), {
        "backend": "cli",
        "model": settings.anthropic_model,
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "cost_usd": payload.get("total_cost_usd"),
        "duration_ms": payload.get("duration_ms"),
    }


def _api_schema() -> dict:
    # sem maxLength: nem todo modo de saída estruturada aceita
    schema = json.loads(CLIP_JSON_SCHEMA)
    schema["properties"]["clips"]["items"]["properties"]["title"].pop("maxLength", None)
    return schema


def _call_anthropic_api(prompt: str) -> tuple[str, dict]:
    import os

    import anthropic

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY não definida: o ranking via API (RANKER_BACKEND=api) precisa da chave. "
            "No Docker, rode `ANTHROPIC_API_KEY=sk-ant-... docker compose up`."
        )
    settings = get_settings()
    client = anthropic.Anthropic(timeout=settings.claude_ranking_timeout_seconds)
    response = client.messages.create(
        model=settings.anthropic_model,
        max_tokens=16000,
        system=load_comparative_ranking_criteria(),
        messages=[{"role": "user", "content": prompt}],
        output_config={"format": {"type": "json_schema", "schema": _api_schema()}},
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude recusou a solicitação de ranking")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Resposta do Claude truncada (max_tokens)")

    text = next(block.text for block in response.content if block.type == "text")
    in_tokens, out_tokens = response.usage.input_tokens, response.usage.output_tokens
    prices = API_PRICES_PER_MTOK.get(settings.anthropic_model)
    cost = round((in_tokens * prices[0] + out_tokens * prices[1]) / 1_000_000, 5) if prices else None
    return text, {
        "backend": "api",
        "model": settings.anthropic_model,
        "input_tokens": in_tokens,
        "output_tokens": out_tokens,
        "cost_usd": cost,
        "request_id": response._request_id,
    }


BACKENDS: dict[str, Callable[[str], tuple[str, dict]]] = {
    "cli": _call_claude_cli,
    "api": _call_anthropic_api,
}


def rank_candidates_with_claude(candidates: list[dict], *, final_clip_count: int) -> RankingOutcome:
    """Tenta duas vezes. Se falhar, devolve result=None e não levanta."""
    backend_name = get_settings().ranker_backend
    call = BACKENDS[backend_name]
    prompt = build_candidates_prompt(candidates, final_clip_count=final_clip_count)

    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            raw_text, usage = call(prompt)
            return RankingOutcome(result=parse_ranking_response(raw_text), usage={**usage, "attempts": attempt})
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            logger.warning(
                "rank_candidates_with_claude_attempt_failed",
                extra={"attempt": attempt, "backend": backend_name, "error": str(exc)},
            )

    logger.error("rank_candidates_with_claude_failed", extra={"error": str(last_error)})
    return RankingOutcome(result=None, usage={"backend": backend_name, "error": str(last_error)[:500]})
