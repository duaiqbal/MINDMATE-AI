"""API contract for assistant turns and dialogue act (CI5)."""

from fastapi.testclient import TestClient

from app.api.chat import get_gateway, split_history
from app.api.schemas import HistoryTurn
from app.chat.acts import VALID_ACTS
from app.llm.gateway import GatewayConfig, LlmGateway
from app.main import create_app


def _client(prompts: list[str] | None = None) -> TestClient:
    app = create_app()

    def provider(model: str, prompt: str) -> str:
        if prompts is not None:
            prompts.append(prompt)
        return "I'm here. What's on your mind?"

    gw = LlmGateway(GatewayConfig(model_name="t"), provider)
    app.dependency_overrides[get_gateway] = lambda: gw
    return TestClient(app)


def test_old_style_request_still_works():
    r = _client().post(
        "/v1/chat",
        json={
            "message": "I feel tired",
            "history": [{"text": "bad day", "emotion": "sadness", "language": "en"}],
        },
    )
    assert r.status_code == 200


def test_assistant_turns_reach_the_prompt():
    prompts: list[str] = []
    r = _client(prompts).post(
        "/v1/chat",
        json={
            "message": "I feel tired",
            "history": [
                {"role": "user", "text": "bad day"},
                {"role": "assistant", "text": "zebra marker reply"},
            ],
        },
    )
    assert r.status_code == 200
    assert any("MindMate: zebra marker reply" in p for p in prompts)


def test_split_history_user_only_patterns_and_valid_acts():
    turns = [
        HistoryTurn(text="u1"),
        HistoryTurn(role="assistant", text="a1", act="reflect"),
        HistoryTurn(role="assistant", text="a2", act="bogus"),
        HistoryTurn(text="u2", act="reflect"),
    ]
    users, recent, acts = split_history(turns)
    assert [t.text for t in users] == ["u1", "u2"]
    assert [r for r, _ in recent] == ["user", "assistant", "assistant", "user"]
    assert acts == ["reflect"]


def test_invalid_role_is_422():
    r = _client().post(
        "/v1/chat",
        json={"message": "hi", "history": [{"role": "system", "text": "x"}]},
    )
    assert r.status_code == 422


def test_unknown_language_emotion_act_are_coerced():
    r = _client().post(
        "/v1/chat",
        json={
            "message": "hi",
            "history": [
                {
                    "role": "assistant",
                    "text": "x",
                    "language": "xx",
                    "emotion": "bogus",
                    "act": "bogus",
                }
            ],
        },
    )
    assert r.status_code == 200
    t = HistoryTurn(text="x", language="xx", emotion="bogus", act="bogus")
    assert (t.language, t.emotion, t.act) == ("en", None, None)


def test_response_has_valid_dialogue_act():
    r = _client().post("/v1/chat", json={"message": "I had a rough day"})
    assert r.status_code == 200
    assert r.json()["dialogue_act"] in VALID_ACTS


def test_recent_challenge_act_blocks_another_challenge():
    r = _client().post(
        "/v1/chat",
        json={
            "message": "I always fail at everything",
            "history": [
                {"role": "user", "text": "I failed my exam"},
                {"role": "assistant", "text": "That sounds hard.", "act": "challenge_gently"},
            ],
        },
    )
    assert r.status_code == 200
    assert r.json()["dialogue_act"] != "challenge_gently"


def test_oversized_history_is_422():
    history = [
        {"role": "assistant" if i % 2 else "user", "text": "x"} for i in range(201)
    ]
    r = _client().post("/v1/chat", json={"message": "hi", "history": history})
    assert r.status_code == 422
