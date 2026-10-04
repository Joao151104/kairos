import json

import pytest
from pydantic import ValidationError

from app.pipeline.claude_ranking import build_candidates_prompt, parse_ranking_response

VALID_PAYLOAD = {
    "clips": [
        {"id": 3, "rank": 1, "score": 9.4, "reason": "Ideia forte e autocontida."},
        {"id": 12, "rank": 2, "score": 9.1, "reason": "Boa emoção, conclusão satisfatória."},
    ]
}


def test_parse_ranking_response_plain_json():
    result = parse_ranking_response(json.dumps(VALID_PAYLOAD))
    assert len(result.clips) == 2
    assert result.clips[0].id == 3
    assert result.clips[0].rank == 1


def test_parse_ranking_response_strips_markdown_fences():
    fenced = "```json\n" + json.dumps(VALID_PAYLOAD) + "\n```"
    result = parse_ranking_response(fenced)
    assert result.clips[0].score == 9.4


def test_parse_ranking_response_strips_generic_fences_without_language_tag():
    fenced = "```\n" + json.dumps(VALID_PAYLOAD) + "\n```"
    result = parse_ranking_response(fenced)
    assert result.clips[1].id == 12


def test_parse_ranking_response_invalid_json_raises():
    with pytest.raises(json.JSONDecodeError):
        parse_ranking_response("isso não é JSON")


def test_parse_ranking_response_missing_required_field_raises():
    invalid = {"clips": [{"rank": 1, "score": 9.0, "reason": "ok"}]}  # falta "id"
    with pytest.raises(ValidationError):
        parse_ranking_response(json.dumps(invalid))


def test_parse_ranking_response_out_of_range_score_raises():
    payload = json.loads(json.dumps(VALID_PAYLOAD))
    payload["clips"][0]["score"] = 15.0  # fora do range 0-10
    with pytest.raises(ValidationError):
        parse_ranking_response(json.dumps(payload))


def test_parse_ranking_response_defaults_reason_when_absent():
    payload = {"clips": [{"id": 1, "rank": 1, "score": 8.0}]}
    result = parse_ranking_response(json.dumps(payload))
    assert result.clips[0].reason == ""


def test_parse_ranking_response_empty_clips_list_is_valid():
    result = parse_ranking_response(json.dumps({"clips": []}))
    assert result.clips == []


def test_build_candidates_prompt_includes_all_ids_and_final_count():
    candidates = [
        {"id": 1, "start": 10.0, "end": 55.0, "text": "primeiro candidato"},
        {"id": 2, "start": 60.0, "end": 120.0, "text": "segundo candidato"},
    ]
    prompt = build_candidates_prompt(candidates, final_clip_count=5)

    assert "[1]" in prompt
    assert "[2]" in prompt
    assert "primeiro candidato" in prompt
    assert "segundo candidato" in prompt
    assert "5 melhores" in prompt
