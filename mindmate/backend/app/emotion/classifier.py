"""Emotion classifier inference (quantized ONNX, CPU only).

Loads per-language quantized ONNX models + tokenizers from ml/export and returns
a calibrated-confidence prediction. Training happens off-machine (Colab/Kaggle);
only inference runs here.

If the model artifacts are absent, the loader raises ModelNotAvailable. It NEVER
fabricates a prediction. Callers should route "model unavailable" to a safe path
(e.g. the reasoning gate's clarify), not a guess.

Architecture (per design.md): per-language models — one for en, one for roman_ur.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from app.emotion import LABELS

_EXPORT_DIR = Path(__file__).resolve().parents[3] / "ml" / "export"
_MODEL_PATHS = {
    "en": _EXPORT_DIR / "emotion_en_int8.onnx",
    "roman_ur": _EXPORT_DIR / "emotion_roman_ur_int8.onnx",
}
_TOKENIZER_PATHS = {
    "en": _EXPORT_DIR / "en_tokenizer",
    "roman_ur": _EXPORT_DIR / "roman_ur_tokenizer",
}
MODEL_VERSION_FILE = _EXPORT_DIR / "model_version.txt"


class ModelNotAvailable(RuntimeError):
    """Raised when the ONNX model artifacts are not present."""


@dataclass(frozen=True)
class EmotionPrediction:
    label: str
    confidence: float
    scores: dict[str, float] = field(default_factory=dict)
    model_version: str = "unset"


def model_version() -> str:
    """Read model version from ml/export/model_version.txt (cached on first read)."""
    if MODEL_VERSION_FILE.exists():
        return MODEL_VERSION_FILE.read_text(encoding="utf-8").strip()
    return "model-missing"


def softmax(logits: list[float]) -> list[float]:
    import math

    m = max(logits)
    exps = [math.exp(x - m) for x in logits]
    total = sum(exps)
    return [e / total for e in exps]


class EmotionClassifier:
    """Thin wrapper around per-language ONNX Runtime sessions.

    Kept import-light: onnxruntime + transformers are only imported when a model
    actually loads, so the skeleton (and its tests) run without the heavy
    dependencies installed.

    Architecture: per-language models. The classifier selects the model by the
    detected language (from language.identifier). If the language is not en or
    roman_ur, raises ModelNotAvailable.
    """

    def __init__(self):
        self._sessions: dict[str, object] = {}     # lang -> ort.InferenceSession
        self._tokenizers: dict[str, object] = {}   # lang -> AutoTokenizer
        self._version = model_version()

    def _ensure_loaded(self, lang: str) -> None:
        """Load the ONNX session + tokenizer for the given language, if not cached."""
        if lang in self._sessions:
            return
        if lang not in _MODEL_PATHS:
            raise ModelNotAvailable(
                f"No model for language '{lang}'. Supported: {list(_MODEL_PATHS.keys())}"
            )
        model_path = _MODEL_PATHS[lang]
        tok_path = _TOKENIZER_PATHS[lang]
        if not model_path.exists():
            raise ModelNotAvailable(
                f"ONNX model not found at {model_path}. "
                "Train + export it in ml/notebooks first (see ml/README or design.md)."
            )
        if not tok_path.exists():
            raise ModelNotAvailable(
                f"Tokenizer not found at {tok_path}. "
                "Export it alongside the ONNX model (see ml/notebooks)."
            )
        try:
            import onnxruntime as ort  # imported lazily on purpose
        except ImportError as exc:  # pragma: no cover
            raise ModelNotAvailable("onnxruntime not installed") from exc
        try:
            from transformers import AutoTokenizer  # pragma: no cover
        except ImportError as exc:  # pragma: no cover
            raise ModelNotAvailable("transformers not installed") from exc

        self._sessions[lang] = ort.InferenceSession(
            str(model_path), providers=["CPUExecutionProvider"]
        )
        self._tokenizers[lang] = AutoTokenizer.from_pretrained(str(tok_path))

    def predict_from_logits(self, logits: list[float]) -> EmotionPrediction:
        """Turn raw logits into a calibrated prediction (used in tests + real inference)."""
        probs = softmax(logits)
        scores = dict(zip(LABELS, probs, strict=True))
        best = max(scores, key=scores.__getitem__)
        return EmotionPrediction(
            label=best,
            confidence=scores[best],
            scores=scores,
            model_version=self._version,
        )

    def predict(self, text: str, *, language: str = "en") -> EmotionPrediction:
        """Run the ONNX model on text for the given language.

        Raises ModelNotAvailable if the model or tokenizer is absent, or if the
        language is unsupported.

        The caller (orchestrator) detects the language via language.identifier and
        passes it here.
        """
        self._ensure_loaded(language)
        tok = self._tokenizers[language]
        session = self._sessions[language]

        # Tokenize (truncation + padding to match training). max_length=128 per
        # the notebook's training config.
        inputs = tok(
            text,
            truncation=True,
            max_length=128,
            padding="max_length",
            return_tensors="np",
        )
        # Run ONNX session. Input names depend on the model; typically
        # input_ids, attention_mask. Output is logits (batch_size, num_labels).
        allowed_inputs = ["input_ids", "attention_mask", "token_type_ids"]
        ort_inputs = {k: v for k, v in inputs.items() if k in allowed_inputs}
        ort_outs = session.run(None, ort_inputs)
        logits = ort_outs[0][0].tolist()  # (batch=1, num_labels=5) -> list[float]
        return self.predict_from_logits(logits)
