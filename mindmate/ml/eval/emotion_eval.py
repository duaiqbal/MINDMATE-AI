"""Evaluate the English int8 ONNX emotion model on the frozen test split.

CPU only (onnxruntime + tokenizers + numpy). Never writes message text anywhere.

Usage (from the ``mindmate`` directory):
    python ml/eval/emotion_eval.py --language en [--limit N]
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
import yaml
from tokenizers import Tokenizer

ML_DIR = Path(__file__).resolve().parent.parent
MINDMATE_DIR = ML_DIR.parent
EXPORT_DIR = ML_DIR / "export" / "en"
PROCESSED_DIR = ML_DIR / "data" / "processed"
RAW_GOEMO = ML_DIR / "data" / "raw" / "goemotions"
LABEL_MAPS = ML_DIR / "data" / "label_maps.yaml"
MODELS_DIR = ML_DIR / "models"
REPORT_PATH = MINDMATE_DIR / "docs" / "eval_reports" / "emotion_en.md"
REPORT_REL = "docs/eval_reports/emotion_en.md"

CORE = ("joy", "sadness", "fear_anxiety", "anger", "neutral")  # backend LABELS order
MAX_LEN = 128
BATCH = 32
N_BINS = 15
N_BOOT = 1000
SEED = 42
N_LATENCY = 200
BANDS = (0.55, 0.65, 0.75, 0.85)
AGG_TEXT = (
    "sigmoid over 28 logits; core score = max sigmoid over the fine labels in the "
    "core group (Ekman grouping from ekman_mapping.json + label_maps.yaml "
    "goemotions.ekman_to_core; neutral from the 'neutral' label; disgust/surprise "
    "groups excluded); scores clipped to [1e-6, 1-1e-6], converted to log-odds, "
    "calibrated p = softmax(log-odds / T)"
)


# ---------------------------------------------------------------- loading
def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_jsonl(p: Path, split: str | None = None):
    texts, labels = [], []
    with p.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if split is not None and r.get("split") != split:
                continue
            texts.append(r["text"])
            labels.append(CORE.index(r["label"]))
    return texts, np.array(labels, dtype=np.int64)


def build_maps():
    cfg = json.loads((EXPORT_DIR / "config.json").read_text(encoding="utf-8"))
    fine = [cfg["id2label"][str(i)] for i in range(len(cfg["id2label"]))]
    ekman = json.loads((RAW_GOEMO / "ekman_mapping.json").read_text(encoding="utf-8"))
    lm = yaml.safe_load(LABEL_MAPS.read_text(encoding="utf-8"))
    e2c = lm["goemotions"]["ekman_to_core"]
    fine_to_core: dict[str, str | None] = {}
    for group, members in ekman.items():
        for f in members:
            fine_to_core[f] = e2c.get(group)
    fine_to_core["neutral"] = e2c.get("neutral", "neutral")
    for f in fine:
        if f not in fine_to_core:
            raise SystemExit(f"fine label {f!r} missing from grouping")
    groups = [[i for i, f in enumerate(fine) if fine_to_core[f] == c] for c in CORE]
    if any(not g for g in groups):
        raise SystemExit("a core group has no fine labels")
    return fine, fine_to_core, groups, lm.get("version")


# -------------------------------------------------------------- inference
def make_tokenizer() -> Tokenizer:
    tok = Tokenizer.from_file(str(EXPORT_DIR / "tokenizer.json"))
    pad = "<pad>"
    for fname in ("tokenizer_config.json", "special_tokens_map.json"):
        p = EXPORT_DIR / fname
        if p.exists():
            t = json.loads(p.read_text(encoding="utf-8")).get("pad_token")
            if isinstance(t, dict):
                t = t.get("content")
            if t:
                pad = t
                break
    pad_id = tok.token_to_id(pad)
    if pad_id is None:
        raise SystemExit(f"pad token {pad!r} not in vocab")
    tok.enable_truncation(max_length=MAX_LEN)
    tok.enable_padding(pad_id=pad_id, pad_token=pad)  # pads to longest in batch
    return tok


def make_session(threads: int) -> ort.InferenceSession:
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    return ort.InferenceSession(
        str(EXPORT_DIR / "model_quantized.onnx"),
        sess_options=so,
        providers=["CPUExecutionProvider"],
    )


def run_batch(sess, tok, texts):
    encs = tok.encode_batch(texts)
    feed = {
        "input_ids": np.array([e.ids for e in encs], dtype=np.int64),
        "attention_mask": np.array([e.attention_mask for e in encs], dtype=np.int64),
    }
    names = {i.name for i in sess.get_inputs()}
    feed = {k: v for k, v in feed.items() if k in names}
    return sess.run(None, feed)[0]


def logits_for(sess, tok, texts):
    # sort by length so dynamic padding wastes little; restore order after
    order = np.argsort([len(t) for t in texts], kind="stable")
    out = np.zeros((len(texts), 28), dtype=np.float64)
    for i in range(0, len(texts), BATCH):
        idx = order[i : i + BATCH]
        out[idx] = run_batch(sess, tok, [texts[j] for j in idx])
    return out


def core_logodds(logits, groups):
    s = 1.0 / (1.0 + np.exp(-logits))
    core = np.stack([s[:, g].max(axis=1) for g in groups], axis=1)
    core = np.clip(core, 1e-6, 1 - 1e-6)
    return np.log(core / (1 - core))


def softmax(z):
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


# ---------------------------------------------------------------- metrics
def nll(p, y):
    return float(-np.mean(np.log(np.clip(p[np.arange(len(y)), y], 1e-12, 1.0))))


def brier(p, y):
    oh = np.eye(p.shape[1])[y]
    return float(np.mean(np.sum((p - oh) ** 2, axis=1)))


def ece(p, y):
    conf = p.max(axis=1)
    pred = p.argmax(axis=1)
    edges = np.linspace(0, 1, N_BINS + 1)
    total = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi) if lo > 0 else (conf >= lo) & (conf <= hi)
        if m.any():
            total += m.mean() * abs((pred[m] == y[m]).mean() - conf[m].mean())
    return float(total)


def wilson(k, n, z=1.959963984540054):
    ph = k / n
    d = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / d
    h = z * np.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / d
    return float(c - h), float(c + h)


def confusion(y, pred, k=5):
    cm = np.zeros((k, k), dtype=np.int64)
    np.add.at(cm, (y, pred), 1)
    return cm


def prf(cm):
    tp = np.diag(cm).astype(float)
    pp = cm.sum(axis=0).astype(float)
    sup = cm.sum(axis=1).astype(float)
    prec = np.divide(tp, pp, out=np.zeros_like(tp), where=pp > 0)
    rec = np.divide(tp, sup, out=np.zeros_like(tp), where=sup > 0)
    den = prec + rec
    f1 = np.divide(2 * prec * rec, den, out=np.zeros_like(tp), where=den > 0)
    return prec, rec, f1, sup.astype(int)


def macro_f1(y, pred):
    return float(prf(confusion(y, pred))[2].mean())


def bootstrap_macro_f1(y, pred):
    rng = np.random.default_rng(SEED)
    n = len(y)
    vals = np.empty(N_BOOT)
    for b in range(N_BOOT):
        idx = rng.integers(0, n, n)
        vals[b] = macro_f1(y[idx], pred[idx])
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


# ------------------------------------------------------------ temperature
def fit_temperature(l_val, y_val):
    def f(t):
        return nll(softmax(l_val / t), y_val)

    grid = np.round(np.arange(0.25, 5.0 + 1e-9, 0.05), 2)
    best = float(grid[int(np.argmin([f(t) for t in grid]))])
    lo, hi = max(0.25, best - 0.05), min(5.0, best + 0.05)
    gr = (np.sqrt(5) - 1) / 2
    a, b = lo, hi
    c, d = b - gr * (b - a), a + gr * (b - a)
    for _ in range(60):
        if f(c) < f(d):
            b = d
        else:
            a = c
        c, d = b - gr * (b - a), a + gr * (b - a)
    return float((a + b) / 2), best


# ---------------------------------------------------------------- latency
def latency(sess, tok, texts):
    rng = np.random.default_rng(SEED)
    idx = rng.choice(len(texts), size=min(N_LATENCY, len(texts)), replace=False)
    for j in idx[:5]:  # warm-up, not counted
        run_batch(sess, tok, [texts[j]])
    ms = []
    for j in idx:
        t0 = time.perf_counter()
        run_batch(sess, tok, [texts[j]])
        ms.append((time.perf_counter() - t0) * 1000)
    return float(np.percentile(ms, 50)), float(np.percentile(ms, 95)), len(idx)


# ------------------------------------------------------------------ main
def evaluate(l, y, T):
    p = softmax(l / T)
    pred = p.argmax(axis=1)
    return p, pred


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--language", required=True, choices=["en"])
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    stats = json.loads((PROCESSED_DIR / "stats.json").read_text(encoding="utf-8"))
    frozen = PROCESSED_DIR / "emotion_en.test.FROZEN.jsonl"
    want = stats["en"]["sha256_test_frozen"]
    got = sha256_file(frozen)
    if got != want:
        print(f"ERROR: frozen test hash mismatch\n  expected {want}\n  actual   {got}", file=sys.stderr)
        return 2
    print(f"frozen test sha256 verified: {got}")

    fine, fine_to_core, groups, lm_version = build_maps()
    manifest = json.loads((MODELS_DIR / "en_manifest.json").read_text(encoding="utf-8"))
    threads = os.cpu_count() or 1
    sess = make_session(threads)
    tok = make_tokenizer()

    tx_val, y_val = read_jsonl(PROCESSED_DIR / "emotion_en.jsonl", split="val")
    tx_te, y_te = read_jsonl(frozen)
    if args.limit:
        tx_val, y_val = tx_val[: args.limit], y_val[: args.limit]
        tx_te, y_te = tx_te[: args.limit], y_te[: args.limit]
    print(f"val n={len(y_val)}  test n={len(y_te)}  threads={threads}")

    t0 = time.perf_counter()
    l_val = core_logodds(logits_for(sess, tok, tx_val), groups)
    l_te = core_logodds(logits_for(sess, tok, tx_te), groups)
    print(f"batch inference done in {time.perf_counter() - t0:.1f}s")

    T, grid_best = fit_temperature(l_val, y_val)
    print(f"temperature T={T:.4f} (grid best {grid_best})")

    res = {}
    for name, l, y in (("val", l_val, y_val), ("test", l_te, y_te)):
        p0, pr0 = evaluate(l, y, 1.0)
        p1, pr1 = evaluate(l, y, T)
        res[name] = dict(
            y=y, p0=p0, p1=p1, pred=pr1,
            acc=float((pr1 == y).mean()), f1=macro_f1(y, pr1),
            ece0=ece(p0, y), ece1=ece(p1, y),
            nll0=nll(p0, y), nll1=nll(p1, y),
            brier0=brier(p0, y), brier1=brier(p1, y),
        )

    te = res["test"]
    n = len(y_te)
    k = int((te["pred"] == y_te).sum())
    acc_lo, acc_hi = wilson(k, n)
    f1_lo, f1_hi = bootstrap_macro_f1(y_te, te["pred"])
    cm = confusion(y_te, te["pred"])
    prec, rec, f1c, sup = prf(cm)
    conf = te["p1"].max(axis=1)
    correct = te["pred"] == y_te
    bands = []
    for th in BANDS:
        m = conf >= th
        c = int(m.sum())
        a = float(correct[m].mean()) if c else float("nan")
        bands.append((th, c, c / n, a))
    p50, p95, nlat = latency(sess, tok, tx_te)
    cpu = platform.processor() or "unknown"
    today = dt.date.today().isoformat()

    summary = [
        f"n={n}",
        f"accuracy={te['acc']:.4f} (Wilson 95% CI {acc_lo:.4f}-{acc_hi:.4f})",
        f"macro-F1={te['f1']:.4f} (bootstrap 95% CI {f1_lo:.4f}-{f1_hi:.4f})",
        f"ECE before={te['ece0']:.4f} after={te['ece1']:.4f}",
        f"NLL before={te['nll0']:.4f} after={te['nll1']:.4f}",
        f"Brier before={te['brier0']:.4f} after={te['brier1']:.4f}",
        f"latency p50={p50:.1f} ms p95={p95:.1f} ms (n={nlat}, batch 1)",
    ]
    for ln in summary:
        print(ln)
    for c, a, b, d, s in zip(CORE, prec, rec, f1c, sup):
        print(f"  {c:13s} P={a:.4f} R={b:.4f} F1={d:.4f} support={s}")
    print("confusion (rows true, cols pred, order", CORE, ")")
    print(cm)

    # ------------------------------------------------------- calibration json
    cal = {
        "model_repo": manifest["repo_id"],
        "model_revision": manifest["revision"],
        "model_license": manifest["license"],
        "aggregation": AGG_TEXT,
        "fine_labels": fine,
        "core_labels": list(CORE),
        "fine_to_core": fine_to_core,
        "temperature": T,
        "truncation_length": MAX_LEN,
        "label_maps_version": lm_version,
        "date": today,
        "eval_report": REPORT_REL,
        "limit": args.limit,
    }
    blob = json.dumps(cal, indent=2) + "\n"
    (EXPORT_DIR / "calibration.json").write_text(blob, encoding="utf-8")
    (MODELS_DIR / "en_calibration.json").write_text(blob, encoding="utf-8")

    # ----------------------------------------------------------------- report
    v = res["val"]
    L = []
    a = L.append
    a("# Emotion model evaluation: English (`en`)")
    a("")
    a(f"Date: {today}. Language: `en` only (no pooled number; Roman Urdu is reported separately).")
    if args.limit:
        a("")
        a(f"**SMOKE RUN: first {args.limit} rows per split only. Not a valid evaluation.**")
    a("")
    a("No message text appears in this report.")
    a("")
    a("## Setup")
    a("")
    a(f"- Model: `{manifest['repo_id']}` revision `{manifest['revision']}`, license {manifest['license']}, int8 ONNX (`model_quantized.onnx`).")
    a(f"- Frozen test file: `emotion_en.test.FROZEN.jsonl`, sha256 `{got}` (verified against `stats.json` before evaluation).")
    a(f"- Validation split: rows with `split == val` in `emotion_en.jsonl` (n = {len(y_val)}); used only to fit the temperature.")
    a(f"- Label maps version: `{lm_version}`.")
    a(f"- Core label order: {', '.join(CORE)}.")
    a("")
    a("## Method")
    a("")
    a(f"- Inference: batches of {BATCH}, dynamic padding (pad to the longest in the batch), truncation at {MAX_LEN} tokens, `CPUExecutionProvider`, `intra_op_num_threads` = {threads} (CPU count).")
    a("- Core score: `s_c = max` over the fine labels in group c of `sigmoid(z_f)`. Groups come from `ekman_mapping.json` and `label_maps.yaml` (`goemotions.ekman_to_core`): anger->anger, fear->fear_anxiety, joy->joy, sadness->sadness; `neutral` is the single `neutral` fine label. Disgust and surprise groups map to null and contribute to no core score.")
    a("- Scores are clipped to [1e-6, 1-1e-6] and converted to log-odds `l_c = log(s_c/(1-s_c))`. The prediction is argmax of the 5 scores; calibrated `p = softmax(l / T)`. Uncalibrated baseline is `softmax(l)` (T = 1).")
    a("- Choice (documented): the model is multi-label (independent sigmoids), so the 5 core scores do not sum to 1. A single temperature is fit on the log-odds of the core scores through a 5-way softmax, because the downstream decision needs one distribution over the 5 core labels.")
    a(f"- Temperature: mean NLL on the English validation split only, grid T in [0.25, 5.0] step 0.05 (grid best {grid_best}), then golden-section refinement inside [best-0.05, best+0.05]. Fitted **T = {T:.4f}**.")
    a(f"- Accuracy CI: Wilson 95%. Macro-F1 CI: percentile bootstrap, {N_BOOT} resamples with replacement, numpy RNG seed {SEED}.")
    a(f"- ECE: {N_BINS} equal-width bins on the max probability. NLL: mean negative log-likelihood of the true class. Brier: multi-class, sum over classes of squared error, averaged over rows.")
    a("")
    a("## Results on the frozen test split")
    a("")
    a(f"n = {n}")
    a("")
    a("| Metric | Value | 95% CI |")
    a("|---|---|---|")
    a(f"| Accuracy | {te['acc']:.4f} | {acc_lo:.4f} to {acc_hi:.4f} (Wilson) |")
    a(f"| Macro-F1 | {te['f1']:.4f} | {f1_lo:.4f} to {f1_hi:.4f} (bootstrap) |")
    a("")
    a("### Per class (after temperature; argmax is unchanged by T)")
    a("")
    a("| Class | Precision | Recall | F1 | Support |")
    a("|---|---|---|---|---|")
    for c, pa, ra, fa, sa in zip(CORE, prec, rec, f1c, sup):
        a(f"| {c} | {pa:.4f} | {ra:.4f} | {fa:.4f} | {sa} |")
    a("")
    a("Per-class precision/recall/F1 have no confidence intervals in this run; for `fear_anxiety` (80 rows) they would be wide.")
    a("")
    a("### Confusion matrix (rows true, columns predicted)")
    a("")
    a("| true \\ pred | " + " | ".join(CORE) + " |")
    a("|---|" + "---|" * len(CORE))
    for c, row in zip(CORE, cm):
        a(f"| {c} | " + " | ".join(str(int(x)) for x in row) + " |")
    a("")
    a("### Calibration (test)")
    a("")
    a("| Metric | Before (T = 1) | After (T = " + f"{T:.4f}" + ") |")
    a("|---|---|---|")
    a(f"| ECE (15 bins) | {te['ece0']:.4f} | {te['ece1']:.4f} |")
    a(f"| NLL | {te['nll0']:.4f} | {te['nll1']:.4f} |")
    a(f"| Brier | {te['brier0']:.4f} | {te['brier1']:.4f} |")
    a("")
    a("### Confidence distribution (test, calibrated max p)")
    a("")
    a("| Threshold | Predictions with max p >= threshold | Share of test | Accuracy in band |")
    a("|---|---|---|---|")
    for th, c, sh, ac in bands:
        acs = f"{ac:.4f}" if c else "n/a"
        a(f"| {th:.2f} | {c} | {sh:.4f} | {acs} |")
    a("")
    a("No clarify threshold is chosen here (task 6).")
    a("")
    a("## Results on the validation split (T was fit here)")
    a("")
    a(f"n = {len(y_val)}")
    a("")
    a("| Metric | Value |")
    a("|---|---|")
    a(f"| Accuracy | {v['acc']:.4f} |")
    a(f"| Macro-F1 | {v['f1']:.4f} |")
    a(f"| ECE before / after | {v['ece0']:.4f} / {v['ece1']:.4f} |")
    a("")
    a("These are not held-out numbers for calibration, since T was fit on this split.")
    a("")
    a("## Latency")
    a("")
    a(f"{nlat} single-message inferences (batch size 1, sampled with seed {SEED} from the test set, tokenization included, 5 warm-up runs excluded): p50 = {p50:.1f} ms, p95 = {p95:.1f} ms.")
    a(f"Machine: `platform.processor()` = `{cpu}`, {threads} logical CPUs, onnxruntime {ort.__version__}. This is one laptop only and does not generalise to other hardware.")
    a("")
    a("## Limitations")
    a("")
    a("- The processed English data keeps only comments whose labels all map to ONE core label; ambiguous and disgust/surprise comments were excluded during preparation. The test set is therefore easier than real chat text, and these numbers are optimistic for it.")
    a("- Domain: GoEmotions comes from Reddit, not from well-being chat.")
    a("- `fear_anxiety` has only 80 test rows, so any estimate for that class has a wide interval.")
    a("- Leakage: the model was fine-tuned on GoEmotions (per its model card). The frozen test set is built from the official GoEmotions test split. Whether the model saw that official test split is UNVERIFIED; this report claims neither that it did nor that it did not.")
    a("- Temperature is one scalar fit on the validation split; it does not fix per-class miscalibration.")
    a("- Latency was measured on one machine.")
    a("")
    a("## Reproduce")
    a("")
    a("From the `mindmate` directory:")
    a("")
    a("```")
    a("backend\\.venv\\Scripts\\python.exe ml\\eval\\emotion_eval.py --language en")
    a("```")
    a("")
    a("Calibration artifacts: `ml/models/en_calibration.json` (tracked) and `ml/export/en/calibration.json` (gitignored).")
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"wrote {REPORT_PATH.relative_to(MINDMATE_DIR)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
