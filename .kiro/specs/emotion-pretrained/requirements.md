# Emotion Model via Pre-trained Models (Phase 1) - Requirements

Supersedes `.kiro/specs/emotion-model/` (local per-language training). The owner decided not to train models (storage and time) and to use pre-trained models instead. Source of truth: `mindmate/docs/MINDMATE_MASTER_PLAN.md` section 8.

## Decisions in force (defaults recommended to the owner; reversible)
- English model: `SamLowe/roberta-base-go_emotions-onnx` (MIT; 28 GoEmotions labels, multi-label, sigmoid; int8 ONNX `onnx/model_quantized.onnx` shipped by the author). Pin repo revision `90ee0c1c4796d370e68968687b8ba51fc11224f4`.
- Roman Urdu model: `Inferencelab/roman-urdu-emotion-xlmr-v2` (Apache-2.0; 7 labels; custom MLP head; PyTorch only). Pin repo revision `6edee71a6596b8e65de1eecca936c2b6da9675b1`. Its ONNX conversion runs in Colab, never on the laptop.
- Three layers: 5 core labels (`joy, sadness, fear_anxiety, anger, neutral`) drive the decision table, gate and safety; fine labels are for display and the prompt only; a human-authored 100+ feeling vocabulary is a later step.
- 28 -> 5 mapping uses the existing Ekman grouping (`ml/data/raw/goemotions/ekman_mapping.json` + `ml/data/label_maps.yaml`); `disgust` and `surprise` map to no core label (same as the dataset preparation). Roman Urdu: `happy->joy, sad->sadness, fear->fear_anxiety, anger->anger, none->neutral`, `disgust`/`surprise` to no core label.

## Hard rules
- Only quantized ONNX inference runs locally (CPU, `CPUExecutionProvider`). No training, no CUDA, no PyTorch on the laptop.
- Frozen test sets are used for final reporting only; calibration and thresholds use the validation split only.
- Metrics per language with n and 95% intervals; never pooled. The Roman Urdu frozen test set is contaminated (the model was trained on RUEmoCorp), so Roman Urdu metrics on it are reported as "in-distribution, not generalisation", and an independent hand-written set is required for a real claim.
- Model artifacts are gitignored (`mindmate/ml/export/*.onnx` is in `.gitignore`); commit only small metadata (label maps, calibration JSON, checksums, version files).
- No new dependency without a one-line reason in `docs/decisions/`; pin exact versions.
- Never log message text. Tests must not call the network or any LLM.

## Requirements
- **EP1** English model artifacts fetched reproducibly with sha256, loaded on CPU, label order recorded.
- **EP2** English evaluation on the frozen test split: 28->5 aggregation, temperature fitted on validation, macro-F1, per-class P/R/F1, accuracy with Wilson CI, bootstrap macro-F1 CI, ECE, latency p50/p95, report in `docs/eval_reports/`.
- **EP3** Backend inference for English: one long-lived classifier, calibrated core distribution, fine labels exposed, Roman Urdu still safely unavailable until EP4.
- **EP4** Roman Urdu conversion notebook for Colab (owner runs it) with parity check and size record.
- **EP5** Roman Urdu wiring and evaluation (frozen set flagged contaminated; independent set when humans provide it).
- **EP6** Clarify threshold tuned per language on validation only.