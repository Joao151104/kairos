"""Chamada comparativa ao Claude — etapa 6 do funil hierárquico (~30 -> 5).

Substitui o antigo fluxo de scoring individual por segmento (uma chamada
`claude -p` por segmento, até ~300 chamadas) por UMA ÚNICA chamada que recebe
os ~30 candidatos já filtrados/pontuados/diversificados localmente e devolve
o Top N como JSON estruturado, comparando-os entre si. Ver
prompts/comparative_ranking_criteria.md para os critérios editoriais.

Roda via `claude -p` (Claude Code CLI) em vez do SDK `anthropic` direto: assim
usa o login da assinatura Claude Pro/Max já configurada na máquina (`claude`
sem ANTHROPIC_API_KEY no ambiente), sem consumir crédito avulso da API. Se
ANTHROPIC_API_KEY estiver setada no ambiente, o próprio `claude` CLI passa a
usá-la no lugar do login — nesse caso a chamada volta a ser billada como uso
de API normal.
"""

import json
import logging
import subprocess
from pathlib import Path

from app.config import get_settings
from app.schemas.segment import ClaudeRankResult

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2  # 1 tentativa original + 1 retry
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
    """Faz o parsing/validação da resposta do Claude. Levanta ValueError/ValidationError
    em caso de JSON malformado ou fora do schema — usado tanto em produção quanto
    diretamente nos testes (não requer chamada de rede)."""
    cleaned = _strip_markdown_fences(raw_text)
    data = json.loads(cleaned)
    return ClaudeRankResult(**data)


def build_candidates_prompt(candidates: list[dict], *, final_clip_count: int) -> str:
    """`candidates`: [{"id": int, "start": float, "end": float, "text": str}, ...].
    `id` é sequencial (1..N) — não o UUID do Segment — para manter o prompt
    curto; o orquestrador (rank.py) faz o mapeamento de volta pro Segment real."""
    lines = [
        f"Compare os {len(candidates)} candidatos abaixo entre si e selecione os "
        f"{final_clip_count} melhores, seguindo os critérios do system prompt.\n"
    ]
    for c in candidates:
        duration = c["end"] - c["start"]
        lines.append(f"[{c['id']}] ({c['start']:.0f}s–{c['end']:.0f}s, {duration:.0f}s): {c['text']}")
    return "\n".join(lines)


def _call_claude(prompt: str) -> str:
    """Roda `claude -p` sem ferramentas (--tools "") — chamada de texto pura,
    sem acesso a bash/arquivos, então não há prompt de permissão pra travar a
    execução headless. --json-schema garante que a saída bate com
    ClaudeRankResult sem depender de parsing de markdown fences."""
    settings = get_settings()
    system_prompt = load_comparative_ranking_criteria()

    result = subprocess.run(
        [
            "claude",
            "-p",
            prompt,
            "--system-prompt",
            system_prompt,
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
    return json.dumps(payload["structured_output"])


def rank_candidates_with_claude(candidates: list[dict], *, final_clip_count: int) -> ClaudeRankResult | None:
    """Chama o Claude uma única vez para comparar todos os candidatos; tenta de
    novo uma vez se a chamada falhar ou a resposta vier malformada. Retorna
    None se as duas tentativas falharem (o caller marca os candidatos como
    scoring_failed e segue) — nenhuma exceção escapa daqui."""
    prompt = build_candidates_prompt(candidates, final_clip_count=final_clip_count)

    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            raw_text = _call_claude(prompt)
            return parse_ranking_response(raw_text)
        except Exception as exc:  # noqa: BLE001 - chamada de API externa: qualquer falha deve virar retry/scoring_failed
            last_error = exc
            logger.warning(
                "rank_candidates_with_claude_attempt_failed",
                extra={"attempt": attempt, "error": str(exc)},
            )

    logger.error("rank_candidates_with_claude_failed", extra={"error": str(last_error)})
    return None
