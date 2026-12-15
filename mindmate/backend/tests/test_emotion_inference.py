"""English inference: aggregation, temperature, registry, session reuse.

Synthetic-logit tests need no artifacts. The real-inference tests skip cleanly
when ml/export/en/ or onnxruntime/tokenizers are absent.
"""

import json
import math
from pathlib import Path

import pytest

from app.emotion import LABELS
from app.emotion.calibration import calibrate, core_log_odds, fine_scores, softmax
from app.emotion.classifier import (
    EmotionClassifier,
    EmotionPrediction,
    EnglishGoEmotionsAdapter,
    ModelNotAvailable,
    get_classifier,
)

MINDMATE = Path(__file__).resolve().parents[2]
CAL = json.loads((MINDMATE / "ml" / "models" / "en_calibration.json").read_text("utf-8"))
FINE = CAL["fine_labels"]
F2C = CAL["fine_to_core"]
TEMP = CAL["temperature"]


def _logits(**kw: float) -> list[float]:
    """28 logits, all very negative except the named labels."""
    out = [-8.0] * len(FINE)
    for name, v in kw.items():
        out[FINE.index(name)] = v
    return out


def _adapter(temperature: float = TEMP) -> EnglishGoEmotionsAdapter:
    a = EnglishGoEmotionsAdapter(Path("."), Path("."))
    a._fine_labels = list(FINE)
    a._fine_to_core = dict(F2C)
    a._temperature = temperature
    a.version = "test"
    return a


# ------------------------------------------------------------- aggregation
def test_fear_and_nervousness_give_fear_anxiety():
    pred = _adapter().predict_from_fine_logits(_logits(fear=3.0, nervousness=2.0))
    assert pred.label == "fear_anxiety"
    assert "fear" in pred.fine_labels and "nervousness" in pred.fine_labels


def test_strong_neutral_gives_neutral():
    pred = _adapter().predict_from_fine_logits(_logits(neutral=4.0))
    assert pred.label == "neutral"


def test_disgust_only_boosts_no_core_label():
    base = core_log_odds(fine_scores(_logits()), FINE, F2C, list(LABELS))
    with_disgust = core_log_odds(
        fine_scores(_logits(disgust=6.0, surprise=6.0)), FINE, F2C, list(LABELS)
    )
    assert with_disgust == base


def test_core_score_is_max_over_group():
    lo = core_log_odds(fine_scores(_logits(anger=-1.0, annoyance=2.0)), FINE, F2C, list(LABELS))
    assert lo[LABELS.index("anger")] == pytest.approx(2.0)  # logit(sigmoid(2)) == 2


def test_scores_are_a_distribution_over_labels():
    pred = _adapter().predict_from_fine_logits(_logits(joy=2.5, sadness=0.5))
    assert tuple(pred.scores) == LABELS
    assert all(0.0 <= v <= 1.0 for v in pred.scores.values())
    assert sum(pred.scores.values()) == pytest.approx(1.0)
    assert pred.confidence == pytest.approx(max(pred.scores.values()))
    assert len(pred.fine_scores) == 28
    assert len(pred.fine_labels) <= 3
    assert all(pred.fine_scores[n] >= 0.3 for n in pred.fine_labels)
    ranked = [pred.fine_scores[n] for n in pred.fine_labels]
    assert ranked == sorted(ranked, reverse=True)


# -------------------------------------------------------------- temperature
def test_temperature_above_one_lowers_max_probability():
    lo = core_log_odds(fine_scores(_logits(joy=3.0)), FINE, F2C, list(LABELS))
    assert max(calibrate(lo, 1.7)) < max(calibrate(lo, 1.0))


def test_temperature_one_equals_plain_softmax():
    lo = core_log_odds(fine_scores(_logits(joy=3.0, fear=1.0)), FINE, F2C, list(LABELS))
    assert calibrate(lo, 1.0) == pytest.approx(softmax(lo))


def test_calibrate_rejects_nonpositive_temperature():
    with pytest.raises(ValueError):
        calibrate([0.0, 1.0], 0.0)


def test_matches_numpy_reference_of_eval_script():
    np = pytest.importorskip("numpy")
    logits = np.array([_logits(joy=1.3, love=0.2, fear=-0.5, neutral=0.9)])
    s = 1.0 / (1.0 + np.exp(-logits))
    groups = [[i for i, f in enumerate(FINE) if F2C[f] == c] for c in LABELS]
    core = np.clip(np.stack([s[:, g].max(axis=1) for g in groups], axis=1), 1e-6, 1 - 1e-6)
    z = np.log(core / (1 - core)) / TEMP
    e = np.exp(z - z.max(axis=1, keepdims=True))
    ref = (e / e.sum(axis=1, keepdims=True))[0]
    got = _adapter().predict_from_fine_logits(logits[0].tolist()).scores
    assert [got[k] for k in LABELS] == pytest.approx(ref.tolist(), abs=1e-9)


def test_prediction_constructor_is_backward_compatible():
    p = EmotionPrediction("joy", 0.9)
    assert p.fine_scores == {} and p.fine_labels == []


# ---------------------------------------------------------------- registry
def test_roman_urdu_is_unavailable_until_task_5():
    with pytest.raises(ModelNotAvailable):
        EmotionClassifier().predict("mujhe acha lag raha hai", language="roman_ur")


def test_unknown_language_is_unavailable():
    with pytest.raises(ModelNotAvailable):
        EmotionClassifier().predict("hello", language="xx")


def test_missing_export_dir_raises_model_not_available(tmp_path):
    clf = EmotionClassifier(export_dir=tmp_path / "none", models_dir=tmp_path / "none")
    with pytest.raises(ModelNotAvailable):
        clf.predict("I feel anxious")


def test_get_classifier_returns_one_shared_instance():
    assert get_classifier() is get_classifier()


# -------------------------------------------------------- real inference
def _real_available() -> bool:
    if not (MINDMATE / "ml" / "export" / "en" / "model_quantized.onnx").exists():
        return False
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
        import tokenizers  # noqa: F401
    except ImportError:
        return False
    return True


real = pytest.mark.skipif(
    not _real_available(), reason="ml/export/en/ or onnxruntime/tokenizers missing"
)


@pytest.fixture(scope="module")
def real_clf():
    return EmotionClassifier()


@real
def test_real_joyful_sentence_is_joy(real_clf):
    pred = real_clf.predict("I finally passed my exam and I am so happy!", language="en")
    assert pred.label == "joy"
    assert len(pred.fine_scores) == 28
    assert tuple(pred.scores) == LABELS
    assert sum(pred.scores.values()) == pytest.approx(1.0)
    assert pred.model_version.startswith("SamLowe/roberta-base-go_emotions-onnx@")
    assert pred.model_version.endswith(f"+T{TEMP:.3f}")


@real
def test_real_long_text_is_truncated_not_rejected(real_clf):
    pred = real_clf.predict("I am worried. " * 400, language="en")
    assert pred.label in LABELS


@real
def test_two_predictions_reuse_one_session(monkeypatch):
    import onnxruntime as ort

    calls = []
    real_cls = ort.InferenceSession

    def counting(*a, **k):
        calls.append(1)
        return real_cls(*a, **k)

    monkeypatch.setattr(ort, "InferenceSession", counting)
    clf = EmotionClassifier()
    clf.predict("I am nervous about tomorrow", language="en")
    session = clf._adapters["en"].session
    clf.predict("This is so annoying", language="en")
    assert len(calls) == 1
    assert clf._adapters["en"].session is session
    assert math.isfinite(clf.predict("ok", language="en").confidence)
