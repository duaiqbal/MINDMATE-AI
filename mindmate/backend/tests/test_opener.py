"""Opener endpoint and seed chooser."""

# ruff: noqa: E501
import random

import yaml
from fastapi.testclient import TestClient

from app.chat.dialogue import is_mood_question
from app.chat.opener import DEFAULT_SEEDS_PATH, choose_opener
from app.main import create_app

OWNER_SEEDS = [
    "What is something happening around you lately that has made you think differently about people or society?",
    "Which subject have you found yourself thinking about more than usual recently?",
    "Do you think people's actions are influenced more by their experiences or by their personal values?",
    "What is one idea or issue you would genuinely enjoy discussing today?",
]

client = TestClient(create_app())


def _post(**body):
    return client.post("/v1/chat/opener", json=body)


def test_english_seed_index_returns_each_owner_seed():
    for i, seed in enumerate(OWNER_SEEDS):
        r = _post(language="en", seed_index=i)
        assert r.status_code == 200
        data = r.json()
        assert data["opener"] == seed
        assert data["source"] == "seed"
        assert data["seeds_version"] == "opener-seeds-0.1.0"


def test_english_random_choice_is_one_of_the_seeds():
    for s in range(10):
        c = choose_opener("en", rng=random.Random(s))
        assert c.text in OWNER_SEEDS


def test_english_endpoint_without_index_returns_a_seed():
    assert _post(language="en", recent_topics=["work"]).json()["opener"] in OWNER_SEEDS


def test_roman_urdu_returns_null_and_no_english_seed():
    r = _post(language="roman_ur", seed_index=0)
    assert r.status_code == 200
    data = r.json()
    assert data["opener"] is None
    assert data["source"] == "none"
    assert data["language"] == "roman_ur"


def test_no_seed_is_a_mood_question():
    for seed in OWNER_SEEDS:
        assert not is_mood_question(seed, "en")
    for i in range(4):
        assert not is_mood_question(_post(language="en", seed_index=i).json()["opener"], "en")


def test_defensive_filter_drops_mood_question(tmp_path):
    p = tmp_path / "seeds.yaml"
    p.write_text(
        yaml.safe_dump(
            {
                "version": "t-1",
                "seeds": {"en": ["How are you feeling today?", "What topic interests you?"]},
            }
        ),
        encoding="utf-8",
    )
    for i in range(3):
        c = choose_opener("en", seed_index=i, seeds_path=p)
        assert c.text == "What topic interests you?"
        assert c.version == "t-1"


def test_unknown_language_is_422():
    assert _post(language="ur").status_code == 422
    assert _post(language="en", seed_index=-1).status_code == 422


def test_seed_index_wraps_modulo():
    assert choose_opener("en", seed_index=5).text == OWNER_SEEDS[1]
    assert _post(language="en", seed_index=103).json()["opener"] == OWNER_SEEDS[3]


def test_missing_seeds_file_returns_null(tmp_path):
    c = choose_opener("en", seeds_path=tmp_path / "nope.yaml")
    assert c.text is None
    assert c.version == "unset"
    assert c.source == "none"


def test_default_seeds_file_has_empty_roman_urdu():
    doc = yaml.safe_load(DEFAULT_SEEDS_PATH.read_text(encoding="utf-8"))
    assert doc["seeds"]["roman_ur"] == []
