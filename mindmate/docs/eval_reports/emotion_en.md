# Emotion model evaluation: English (`en`)

Date: 2026-12-15. Language: `en` only (no pooled number; Roman Urdu is reported separately).

No message text appears in this report.

## Setup

- Model: `SamLowe/roberta-base-go_emotions-onnx` revision `90ee0c1c4796d370e68968687b8ba51fc11224f4`, license MIT, int8 ONNX (`model_quantized.onnx`).
- Frozen test file: `emotion_en.test.FROZEN.jsonl`, sha256 `74ddacdd5a556da270772c65ac55b71a64efeed66f1a86c286f59978d04bd053` (verified against `stats.json` before evaluation).
- Validation split: rows with `split == val` in `emotion_en.jsonl` (n = 4426); used only to fit the temperature.
- Label maps version: `label-maps-0.1.0`.
- Core label order: joy, sadness, fear_anxiety, anger, neutral.

## Method

- Inference: batches of 32, dynamic padding (pad to the longest in the batch), truncation at 128 tokens, `CPUExecutionProvider`, `intra_op_num_threads` = 8 (CPU count).
- Core score: `s_c = max` over the fine labels in group c of `sigmoid(z_f)`. Groups come from `ekman_mapping.json` and `label_maps.yaml` (`goemotions.ekman_to_core`): anger->anger, fear->fear_anxiety, joy->joy, sadness->sadness; `neutral` is the single `neutral` fine label. Disgust and surprise groups map to null and contribute to no core score.
- Scores are clipped to [1e-6, 1-1e-6] and converted to log-odds `l_c = log(s_c/(1-s_c))`. The prediction is argmax of the 5 scores; calibrated `p = softmax(l / T)`. Uncalibrated baseline is `softmax(l)` (T = 1).
- Choice (documented): the model is multi-label (independent sigmoids), so the 5 core scores do not sum to 1. A single temperature is fit on the log-odds of the core scores through a 5-way softmax, because the downstream decision needs one distribution over the 5 core labels.
- Temperature: mean NLL on the English validation split only, grid T in [0.25, 5.0] step 0.05 (grid best 1.7), then golden-section refinement inside [best-0.05, best+0.05]. Fitted **T = 1.7060**.
- Accuracy CI: Wilson 95%. Macro-F1 CI: percentile bootstrap, 1000 resamples with replacement, numpy RNG seed 42.
- ECE: 15 equal-width bins on the max probability. NLL: mean negative log-likelihood of the true class. Brier: multi-class, sum over classes of squared error, averaged over rows.

## Results on the frozen test split

n = 4404

| Metric | Value | 95% CI |
|---|---|---|
| Accuracy | 0.7575 | 0.7446 to 0.7699 (Wilson) |
| Macro-F1 | 0.7104 | 0.6889 to 0.7308 (bootstrap) |

### Per class (after temperature; argmax is unchanged by T)

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| joy | 0.8532 | 0.8395 | 0.8463 | 1863 |
| sadness | 0.7037 | 0.6714 | 0.6872 | 283 |
| fear_anxiety | 0.7308 | 0.7125 | 0.7215 | 80 |
| anger | 0.6149 | 0.5192 | 0.5630 | 572 |
| neutral | 0.7057 | 0.7646 | 0.7340 | 1606 |

Per-class precision/recall/F1 have no confidence intervals in this run; for `fear_anxiety` (80 rows) they would be wide.

### Confusion matrix (rows true, columns predicted)

| true \ pred | joy | sadness | fear_anxiety | anger | neutral |
|---|---|---|---|---|---|
| joy | 1564 | 19 | 6 | 36 | 238 |
| sadness | 17 | 190 | 3 | 19 | 54 |
| fear_anxiety | 5 | 6 | 57 | 5 | 7 |
| anger | 39 | 17 | 6 | 297 | 213 |
| neutral | 208 | 38 | 6 | 126 | 1228 |

### Calibration (test)

| Metric | Before (T = 1) | After (T = 1.7060) |
|---|---|---|
| ECE (15 bins) | 0.1297 | 0.0234 |
| NLL | 0.7743 | 0.6528 |
| Brier | 0.3704 | 0.3433 |

### Confidence distribution (test, calibrated max p)

| Threshold | Predictions with max p >= threshold | Share of test | Accuracy in band |
|---|---|---|---|
| 0.55 | 3743 | 0.8499 | 0.8146 |
| 0.65 | 3301 | 0.7495 | 0.8437 |
| 0.75 | 2768 | 0.6285 | 0.8736 |
| 0.85 | 2051 | 0.4657 | 0.9069 |

No clarify threshold is chosen here (task 6).

## Results on the validation split (T was fit here)

n = 4426

| Metric | Value |
|---|---|
| Accuracy | 0.7675 |
| Macro-F1 | 0.7083 |
| ECE before / after | 0.1206 / 0.0282 |

These are not held-out numbers for calibration, since T was fit on this split.

## Latency

200 single-message inferences (batch size 1, sampled with seed 42 from the test set, tokenization included, 5 warm-up runs excluded): p50 = 18.6 ms, p95 = 44.2 ms.
Machine: `platform.processor()` = `Intel64 Family 6 Model 140 Stepping 1, GenuineIntel`, 8 logical CPUs, onnxruntime 1.32.0. This is one laptop only and does not generalise to other hardware.

## Limitations

- The processed English data keeps only comments whose labels all map to ONE core label; ambiguous and disgust/surprise comments were excluded during preparation. The test set is therefore easier than real chat text, and these numbers are optimistic for it.
- Domain: GoEmotions comes from Reddit, not from well-being chat.
- `fear_anxiety` has only 80 test rows, so any estimate for that class has a wide interval.
- Leakage: the model was fine-tuned on GoEmotions (per its model card). The frozen test set is built from the official GoEmotions test split. Whether the model saw that official test split is UNVERIFIED; this report claims neither that it did nor that it did not.
- Temperature is one scalar fit on the validation split; it does not fix per-class miscalibration.
- Latency was measured on one machine.

## Reproduce

From the `mindmate` directory:

```
backend\.venv\Scripts\python.exe ml\eval\emotion_eval.py --language en
```

Calibration artifacts: `ml/models/en_calibration.json` (tracked) and `ml/export/en/calibration.json` (gitignored).
