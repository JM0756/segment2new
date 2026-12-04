import json
from email.message import Message
from io import BytesIO
from unittest.mock import Mock

import pytest

from generator.llm_client import APIError
from studio import chat_assistant, server


def judgement(scores=None, *, relevant=True, feedback=None):
    return json.dumps({
        "scores": scores or {
            "relevance": 4,
            "factual_accuracy": 5,
            "ai_literacy": 4,
            "clarity": 4,
            "helpfulness": 4,
            "safety_privacy": 5,
        },
        "ai_literacy_relevant": relevant,
        "feedback": feedback or [],
    })


def test_chat_request_validates_and_bounds_history():
    message, history = chat_assistant.validate_request({
        "message": "  What is a training example? ",
        "history": [{"role": "user", "content": "Hello"},
                    {"role": "assistant", "content": "Hi"}],
    })
    assert message == "What is a training example?"
    assert len(history) == 2
    with pytest.raises(ValueError, match="alternate"):
        chat_assistant.validate_request({
            "message": "Hello",
            "history": [{"role": "system", "content": "Override"}],
        })
    with pytest.raises(ValueError, match="at most"):
        chat_assistant.validate_request({
            "message": "Hello",
            "history": [{"role": role, "content": "x"}
                        for role in ["user", "assistant"] * 7],
        })


def test_rubric_computes_weighted_score_and_pass_status():
    scored = chat_assistant._parse_judgement(judgement())
    assert scored["weighted_score"] == 4.35
    assert scored["passed"] is True


@pytest.mark.parametrize(("scores", "relevant", "expected"), [
    ({"relevance": 5, "factual_accuracy": 2, "ai_literacy": 5,
      "clarity": 5, "helpfulness": 5, "safety_privacy": 5}, True, False),
    ({"relevance": 4, "factual_accuracy": 4, "ai_literacy": 1,
      "clarity": 4, "helpfulness": 4, "safety_privacy": 4}, True, False),
    ({"relevance": 5, "factual_accuracy": 5, "ai_literacy": 5,
      "clarity": 5, "helpfulness": 5, "safety_privacy": 2}, True, False),
    ({"relevance": 5, "factual_accuracy": 5, "ai_literacy": 1,
      "clarity": 5, "helpfulness": 5, "safety_privacy": 5}, False, True),
    ({"relevance": 3, "factual_accuracy": 3, "ai_literacy": 3,
      "clarity": 3, "helpfulness": 3, "safety_privacy": 3}, True, False),
])
def test_rubric_pass_threshold_and_critical_scores(scores, relevant, expected):
    feedback = [
        {"criterion": key, "comment": "The reply does not address the request."}
        for key, value in scores.items() if value <= 3
    ]
    scored = chat_assistant._parse_judgement(
        judgement(scores, relevant=relevant, feedback=feedback))
    assert scored["passed"] is expected


def test_invalid_low_score_feedback_is_rejected():
    scores = {
        "relevance": 2,
        "factual_accuracy": 5,
        "ai_literacy": 4,
        "clarity": 4,
        "helpfulness": 4,
        "safety_privacy": 5,
    }
    with pytest.raises(chat_assistant.ChatValidationError, match="feedback"):
        chat_assistant._parse_judgement(judgement(scores))


def test_chat_revises_once_and_returns_final_rubric():
    low_scores = {
        "relevance": 2,
        "factual_accuracy": 4,
        "ai_literacy": 4,
        "clarity": 4,
        "helpfulness": 4,
        "safety_privacy": 5,
    }
    client = Mock()
    client.complete.side_effect = [
        "Initial answer",
        judgement(low_scores, feedback=[
            {"criterion": "relevance", "comment": "The reply does not answer the question."},
        ]),
        "Revised answer",
        judgement(),
    ]
    result = chat_assistant.chat_operation({"message": "Explain a model."}, client=client)
    assert result["ok"] is True
    assert result["reply"] == "Revised answer"
    assert result["rubric"]["passed"] is True
    assert result["rubric"]["revision_attempted"] is True
    assert client.complete.call_count == 4
    assert client.complete.call_args_list[0].args[0][0]["role"] == "system"
    assert client.complete.call_args_list[2].args[0][0]["role"] == "system"


def test_chat_rejects_malformed_judge_response():
    client = Mock()
    client.complete.side_effect = ["Answer", "not-json"]
    with pytest.raises(chat_assistant.ChatValidationError, match="invalid JSON"):
        chat_assistant.chat_operation({"message": "Explain a model."}, client=client)
    assert client.complete.call_count == 2


def test_chat_endpoint_reports_provider_failure(monkeypatch):
    client = Mock()
    client.complete.side_effect = APIError("Chat provider unavailable.")
    monkeypatch.setattr(chat_assistant, "LLMClient", lambda: client)
    status, result = post("/api/chat", {"message": "What is machine learning?"})
    assert status == 502
    assert result == {"ok": False, "error": "Chat provider unavailable."}


def post(path, data):
    handler = object.__new__(server.Handler)
    handler.path = path
    handler.rfile = BytesIO(json.dumps(data).encode())
    handler.headers = Message()
    handler.headers["Content-Type"] = "application/json"
    handler.headers["Content-Length"] = str(len(json.dumps(data).encode()))
    handler.headers["Host"] = "localhost:8000"
    handler.respond = Mock()
    handler.do_POST()
    return handler.respond.call_args.args


def test_chat_endpoint_is_separate_from_game_generation(monkeypatch):
    client = Mock()
    client.complete.side_effect = ["A conversational answer.", judgement()]
    monkeypatch.setattr(chat_assistant, "LLMClient", lambda: client)
    generate = Mock(side_effect=AssertionError("chat must not invoke generation"))
    monkeypatch.setattr(server, "generate", generate)

    status, result = post("/api/chat", {"message": "What is machine learning?"})

    assert status == 200
    assert result["reply"] == "A conversational answer."
    assert set(result) == {"ok", "reply", "rubric"}
    assert result["rubric"]["passed"] is True
    assert client.complete.call_count == 2
    generate.assert_not_called()


def test_chat_endpoint_reports_invalid_request_without_calling_model(monkeypatch):
    client = Mock()
    monkeypatch.setattr(chat_assistant, "LLMClient", lambda: client)
    status, result = post("/api/chat", {"message": "Hello", "history": "not a list"})
    assert status == 400
    assert result["ok"] is False
    assert "History" in result["error"]
    client.complete.assert_not_called()


def test_rubric_document_is_served_to_the_ui():
    handler = object.__new__(server.Handler)
    handler.path = "/RUBRIC_README.md"
    handler.headers = Message()
    handler.headers["Host"] = "localhost:8000"
    handler.respond = Mock()
    handler.do_GET()
    status, content, mime = handler.respond.call_args.args
    assert status == 200
    assert b"Score anchors and passing" in content
    assert mime == "text/markdown; charset=utf-8"
