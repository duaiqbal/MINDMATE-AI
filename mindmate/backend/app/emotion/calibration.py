"""Pure functions for the English (GoEmotions, 28-label multi-label) path.

No third-party imports, so they run and are tested without onnxruntime. They
mirror ``ml/eval/emotion_eval.py`` (``core_logodds`` + ``softmax(l / T)``) step
for step, so the metrics in docs/eval_reports/emotion_en.md describe this code:

  1. sigmoid over the 28 logits           -> fine scores
  2. core score = max fine score over the fine labels mapped to that core label
     (labels mapped to no core, e.g. disgust/surprise, contribute nothing)
  3. clip to [1e-6, 1 - 1e-6], log-odds   -> l_c = log(s_c / (1 - s_c))
  4. calibrated p = softmax(l / T), T fitted on the validation split
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

CLIP_LO = 1e-6
CLIP_HI = 1.0 - 1e-6

# Display / prompt use only; never an input to the decision table.
FINE_TOP_K = 3
FINE_MIN_SCORE = 0.3


def sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def softmax(values: Sequence[float]) -> list[float]:
    m = max(values)
    exps = [math.exp(v - m) for v in values]
    total = sum(exps)
    return [e / total for e in exps]


def fine_scores(logits: Sequence[float]) -> list[float]:
    """Per-fine-label sigmoid (labels are independent, so these do not sum to 1)."""
    return [sigmoid(float(z)) for z in logits]


def core_log_odds(
    fine: Sequence[float],
    fine_labels: Sequence[str],
    fine_to_core: Mapping[str, str | None],
    core_labels: Sequence[str],
) -> list[float]:
    """Max fine score per core group, clipped, as log-odds (in ``core_labels`` order)."""
    if len(fine) != len(fine_labels):
        raise ValueError(f"expected {len(fine_labels)} logits, got {len(fine)}")
    best = dict.fromkeys(core_labels, CLIP_LO)
    for score, name in zip(fine, fine_labels, strict=True):
        core = fine_to_core.get(name)
        if core is not None and score > best[core]:
            best[core] = score
    out = []
    for c in core_labels:
        s = min(max(best[c], CLIP_LO), CLIP_HI)
        out.append(math.log(s / (1.0 - s)))
    return out


def calibrate(log_odds: Sequence[float], temperature: float) -> list[float]:
    """Temperature-scaled softmax over the core log-odds."""
    if not temperature > 0:
        raise ValueError("temperature must be > 0")
    return softmax([v / temperature for v in log_odds])


def top_fine_labels(
    fine: Sequence[float],
    fine_labels: Sequence[str],
    *,
    k: int = FINE_TOP_K,
    min_score: float = FINE_MIN_SCORE,
) -> list[str]:
    """Up to ``k`` fine labels with sigmoid >= ``min_score``, highest first."""
    ranked = sorted(zip(fine, fine_labels, strict=True), key=lambda p: -p[0])
    return [name for score, name in ranked[:k] if score >= min_score]
