# Implementation Plan: Emotion Model Phase

## Overview

Train per-language emotion classifiers on the frozen datasets and export
quantized ONNX artifacts so the backend classifier stops raising
ModelNotAvailable. Training runs in Colab/Kaggle (GPU); only quantized ONNX
inference runs locally on CPU (no CUDA, no local training).

Rules (tech.md / product.md):
- Test sets are FROZEN. Never train or tune on the test split.
- Tune thresholds on the validation split only.
- Report metrics per language (en, roman_ur) with sample sizes and 95% CIs.
- Never pool the two languages into one headline number.
- Pin versions; confirm any library API against official docs; mark anything
  unconfirmed as UNVERIFIED.

Architecture decision (locked): per-language models - one model for en, one for
roman_ur. Reversible by owner request.

## Task Dependency Graph

Task 1 (notebook) is the critical path - cut-line phase. The owner must run it
in Colab to produce ONNX + eval output before the local-only tasks can finish.

1 -> 2 -> 3 : notebook exports ONNX before the backend wires real inference and
tests it.
1 -> 5 : the per-language eval reports use the notebook output.
2 -> 4 : thresholds are tuned on val and set in config after inference works.

```json
{
  "waves": [
    { "wave": 1, "tasks": ["1"] },
    { "wave": 2, "tasks": ["2", "5"] },
    { "wave": 3, "tasks": ["3", "4"] }
  ]
}
```

## Tasks

- [ ] 1. Training notebook: per-language emotion models + int8 ONNX export
  - In ml/notebooks, create a Colab/Kaggle notebook that, for EACH language (en,
    roman_ur), loads emotion_{lang}.jsonl and emotion_{lang}.test.FROZEN.jsonl,
    trains a text classifier on the train split with class weighting (en is
    imbalanced, especially fear_anxiety), tunes only on the validation split,
    and evaluates on the FROZEN test split reporting per-language accuracy,
    macro F1, per-class F1, sample sizes, and 95% confidence intervals. Never
    pool the two languages into one number.
  - Export a quantized int8 ONNX model per language to ml/export:
    emotion_en_int8.onnx and emotion_roman_ur_int8.onnx, with the tokenizer
    config alongside each, and write ml/export/model_version.txt.
  - The ONNX output logits MUST follow the label order
    (joy, sadness, fear_anxiety, anger, neutral).
  - Acceptance: a valid .ipynb that loads the exact processed schema; eval is
    per-language with CIs; it exports two int8 ONNX files + tokenizer config +
    model_version.txt.
  - Verification: nbformat validates the notebook; a CPU-only check confirms an
    exported ONNX loads with CPUExecutionProvider and its output dimension is 5.
    Actual training must be run by the owner in Colab; it cannot run on this
    CPU-only dev machine.
  - Requirements: EM1

- [~] 2. Backend: per-language ONNX selection + real inference wiring
  - Update EmotionClassifier to load and select the model by detected language
    and finish predict() (tokenize, session.run, softmax via
    predict_from_logits). With models present it returns a real
    EmotionPrediction; with models absent it still raises ModelNotAvailable.
  - Verification: pytest backend/tests/test_emotion_classifier.py passes.
  - Requirements: EM2

- [~] 3. Real-inference tests
  - Extend tests for real ONNX inference (shape, label order, confidence range)
    using exported models, keeping the synthetic-logit property tests.
  - Verification: pytest backend/tests -q passes.
  - Requirements: EM3

- [~] 4. Tune thresholds on the validation split only
  - Set config/thresholds.yaml from validation-split performance; log
    threshold_version in analysis provenance.
  - Verification: thresholds unchanged on test; provenance includes
    threshold_version.
  - Requirements: EM4

- [~] 5. Per-language evaluation reports
  - Write docs/eval_reports/emotion_en.md and emotion_roman_ur.md with sample
    sizes, per-class F1, accuracy, and 95% CIs. Never pooled.
  - Verification: both reports exist and match the notebook output.
  - Requirements: EM5

## Notes

Data contract (ml/data/processed):
- One JSONL file per language: emotion_en.jsonl, emotion_roman_ur.jsonl.
- Each row: text, label, language, source, split (train/val/test).
- label is one of: joy, sadness, fear_anxiety, anger, neutral.
- Frozen test files: emotion_en.test.FROZEN.jsonl,
  emotion_roman_ur.test.FROZEN.jsonl.

Backend ONNX contract (backend/app/emotion):
- LABELS = (joy, sadness, fear_anxiety, anger, neutral) - this order maps model
  output logits to labels.
- Inference uses CPUExecutionProvider only.
- Expects model files at ml/export/ and a model_version.txt.
