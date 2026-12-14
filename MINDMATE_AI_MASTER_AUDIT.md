# MindMate AI - Master Technical Audit

Scope: the existing repository at `d:\MindMate FYP Project\mindmate` (backend, frontend, ml, supabase, docs). `bazaarlink/` is an unrelated, untracked project and was not audited. This report supersedes the numbers in `MINDMATE_AI_CURRENT_STATE_TECHNICAL_AUDIT*.md` where they differ (test totals, `.env.example` drift); everything else in those files still holds.

## Method and what I actually ran
- Read source, config, SQL, notebooks, docs and tests. No source file, config or dependency was changed. The only file created is this report.
- Executed (read-only in effect): `pytest -q -p no:cacheprovider` (all 156 tests, including the 4 live-RLS tests; the RLS fixture starts an ephemeral Postgres and removes its own gitignored `backend/.pg_test` folder), `ruff check --no-cache`, `vitest run`, `eslint --no-cache`.
- Not executed: `tsc -b`/`vite build`, CI, `pip-audit`, `npm audit`, gitleaks, any live LLM call, any training. Anything depending on those is marked UNVERIFIED.
- Secret handling: I listed env var NAMES only. I did not read values of `backend/.env` or `frontend/.env.local`. A pattern scan of tracked files found no key-like strings; the one history hit (`67010f0`) is the test fixture `"sk-or-v1-test-key-not-real"`.
- Status labels: [IMPLEMENTED] [PARTIALLY IMPLEMENTED] [DOCUMENTED ONLY] [MISSING] [BROKEN] [UNVERIFIED]. "Verified" means I saw the code or a test result. All ML performance numbers are NOT MEASURED because no model, evaluation output or notebook output exists.

---

## 1. Executive summary

1. **The AI core is not running.** No emotion model exists (`ml/export/` holds only `.gitkeep`; `onnxruntime`/`transformers` are neither declared nor installed). Every chat message gets confidence 0.0, so the only strategy ever chosen is `clarify`. Nuances, pattern insights and the reflect/support strategies are dormant. [PARTIALLY IMPLEMENTED]
2. **The safety layer is inert.** `backend/lexicons/crisis_lexicon.json` does not exist, and `/v1/chat` never passes `crisis_resources`. The mechanism and its independence test are real; the content is missing. [PARTIALLY IMPLEMENTED]
3. **There is no auth and no persistence.** `get_current_user_id` raises `RuntimeError`; the repository is a process-global in-memory object; no Supabase client or JWT code exists. Five of six routers cannot work outside tests. The SQL schema with RLS is real and tested. [MISSING / IMPLEMENTED]
4. **The working tree is red.** Uncommitted edits to `emotion/classifier.py` and `chat/orchestrator.py` break 4 tests (`StubClassifier.predict()` has no `language` argument) and add 2 ruff errors in `classifier.py`. Committed HEAD was not tested. Current totals: backend 152 passed / 4 failed; frontend 14 passed; ESLint clean. [BROKEN]
5. **The strongest parts are the rule modules and the engineering discipline:** a versioned YAML decision table, a safety package that cannot import the LLM (AST test), frozen per-language test sets (hashes re-verified), PII masking, a model-fallback LLM gateway, RLS on all 9 tables with live isolation tests. [IMPLEMENTED]
6. **There is no real cross-turn or cross-session reasoning.** The only cross-turn logic is keyword co-occurrence over a `history` list the client may send; the UI never sends it. Memory, mood and stored analyses are never read by the chat path. [PARTIALLY IMPLEMENTED]
7. **A latent performance bug will appear the moment a model exists:** `respond()` builds a new `EmotionClassifier()` per request, and the ONNX session/tokenizer cache lives on the instance, so the model would be reloaded on every message. [BROKEN once a model exists]
8. As a **university deliverable** the project has a defensible, honest design but no results yet. As an **MVP** it is not deployable (no auth, no persistence, no model, no crisis content, no deployment files).

---

## 2. Actual repository structure

```
d:\MindMate FYP Project\
  README.md  .env.example  .gitignore  .github/workflows/ci.yml
  dsm5.pdf (gitignored)  proposal PDF (gitignored)
  .kiro/specs/{phase-0-foundation, emotion-model}  .kiro/steering (tooling)
  bazaarlink/            unrelated project, untracked
  mindmate/
    backend/  app/{api,chat,db,emotion,language,llm,longitudinal,reasoning,safety,validator}  config.py  main.py
              config/{reasoning_rules,thresholds,emotion_taxonomy,pattern_topics}.yaml
              lexicons/ (EMPTY)   tests/ (24 files + conftest)   tools/verify_migration_live.py
    frontend/ src/{api,chat,consent,dashboard,memory,mood,settings,i18n,mocks,test}
    ml/       data/{fetch,prepare,label_maps,raw,processed}   notebooks/   eval/ (EMPTY)   export/ (EMPTY)   .venv (empty, 11.5 MB)
    supabase/migrations/20250101000000_init_schema.sql
    docs/     data_manifest.md  annotation_guide.md  decisions/0001-llm-provider.md  proposal/  eval_reports/ (EMPTY)
```
Empty by design but required by the project: `lexicons/`, `ml/export/`, `ml/eval/`, `docs/eval_reports/`. Not present at all: any Dockerfile, deployment manifest, `infra/` for MindMate, thesis files.

Git: 5 commits. Modified and uncommitted: `.env.example`, `.kiro/specs/phase-0-foundation/tasks.md`, `backend/app/chat/orchestrator.py`, `backend/app/emotion/classifier.py`, `backend/tools/verify_migration_live.py`. Untracked: `ml/notebooks/train_emotion.{py,ipynb}`, `_build_notebook.py`, `.kiro/specs/emotion-model/`, both earlier audit reports, `.vscode/`, `bazaarlink/`. Leftover: `ml/.venv` (empty virtualenv from an aborted agent run; unused).

---

## 3. Technology stack and dependencies

| Layer | Declared (pinned) | Evidence | Gap |
|---|---|---|---|
| Backend | fastapi 0.162.0, uvicorn 0.34.0, pydantic 2.10.4, pydantic-settings 2.7.0, pyyaml 6.0.2, httpx 0.28.1; dev: pytest 9.0.3, ruff 0.8.4, sqlglot 26.0.1 (`backend/pyproject.toml`) | exact pins, matches installed `.venv` | **Missing from `pyproject.toml`:** onnxruntime, transformers/tokenizers, numpy (inference); psycopg, pgserver (used by tests); a JWT library; a Supabase client |
| Database | Supabase Postgres + RLS | `supabase/migrations/...sql` | not connected to any app code |
| Frontend | React 19.1.1, Vite 8.3.6, TS 5.9.3, Tailwind 4.3.4, TanStack Query 5.106.1, React Router 7.18.5, Recharts 3.10.1, i18next 26.7.2/react-i18next 17.1.13, MSW 3.0.3, Vitest 5.1.0 (`frontend/package.json`) | exact pins | **tech.md requires** shadcn/ui and supabase-js: neither is installed or used. `framer-motion 14.9.1` is installed but no import exists (grep) |
| ML | Colab-provided torch/transformers; `onnx==1.23.2 onnxruntime==1.31.1 onnxscript==0.7.2` only in the tracked pooled notebook | notebooks | the per-language drafts use unpinned `>=`/bare `pip install` |
| LLM | OpenRouter, defaults `google/gemma-4-31b-it:free`, fallbacks `google/gemma-4-26b-a4b-it:free`, `baidu/ernie-5.5-flash-preview:free` (`app/config.py: LlmSettings`) | ADR 0001 | model IDs and quotas UNVERIFIED (no recorded live run) |
| CI | ruff, pytest, pip-audit, eslint, vitest, build, npm audit, gitleaks (`ci.yml`) | file | never observed running |

Env var names: `APP_ENV, CORS_ALLOW_ORIGINS, SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_JWT_SECRET, OPENROUTER_API_KEY, LLM_MODEL_NAME, LLM_FALLBACK_MODELS, LLM_TIMEOUT_SECONDS, LLM_MAX_RETRIES, LLM_BASE_URL` (the last two were added to `.env.example` in the uncommitted diff), frontend `VITE_API_BASE_URL, VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY`.

---

## 4. Feature-by-feature implementation status

| Feature | Status | Evidence / note |
|---|---|---|
| Roman Urdu normalizer | [IMPLEMENTED] | `language/normalizer.py: normalize`; 9 tests pass |
| Language ID en / roman_ur | [IMPLEMENTED] heuristic | `language/identifier.py: identify`; marker list of 35 words; accuracy NOT MEASURED |
| Urdu script (`ur`) support | [MISSING] by decision | `identify` returns `("en", 0.1)` for Urdu script; confidence then ignored |
| Crisis detector / fixed reply | [PARTIALLY IMPLEMENTED] | `safety/detector.py`; lexicon file absent; no resources passed by API |
| Emotion classifier inference | [PARTIALLY IMPLEMENTED] | `emotion/classifier.py` (uncommitted rewrite); no model; real `predict()` path untested |
| Confidence calibration | [DOCUMENTED ONLY] in backend | notebook fits temperature; backend uses raw softmax |
| Emotion training | [PARTIALLY IMPLEMENTED] | notebooks exist, never run, no stored outputs |
| Nuance tagger (rules) | [IMPLEMENTED] | `emotion/nuance.py`; only reachable when a model exists |
| Reasoning table / uncertainty gate | [IMPLEMENTED] | `reasoning/engine.py`, `reasoning_rules.yaml`, `thresholds.yaml` (0.55) |
| Pattern detector | [IMPLEMENTED] unit level | `longitudinal/patterns.py`; not reachable from UI |
| Cognitive-distortion detector | [MISSING] | no code |
| Prompt/persona builder | [IMPLEMENTED] no direct test | `chat/persona.py` |
| LLM gateway, OpenRouter, PII mask | [IMPLEMENTED] mock-tested | `llm/*`; live behaviour UNVERIFIED |
| Output validator | [IMPLEMENTED] English-only | `validator/output_validator.py` |
| Chat orchestrator / `/v1/chat` | [BROKEN] in working tree | 4 failing tests; committed HEAD UNVERIFIED |
| Mood log + trend, memory CRUD, consent, export/delete APIs | [PARTIALLY IMPLEMENTED] | work against in-memory repo only; no auth |
| JWT auth / Supabase repository | [MISSING] | comments only (`api/deps.py`, `db/repository.py`) |
| DB schema + RLS | [IMPLEMENTED] | migration + static test + live RLS tests pass |
| Conversation / message / analysis persistence | [MISSING] | tables exist, no code writes them |
| RAG, embeddings, vector store | [MISSING] | no code; pgvector not used; `dsm5.pdf` not read by any code |
| Cross-session memory in replies | [MISSING] | `build_prompt` takes no history or memory |
| Frontend screens | [PARTIALLY IMPLEMENTED] | 6 screens; only chat hits the real API |
| Frontend i18n (en, roman_ur) | [IMPLEMENTED] | `i18n/locales/*.json` |
| Voice, journaling, insights UI | [MISSING] | no code |
| Provenance logging | [PARTIALLY IMPLEMENTED] | dict built in `respond`, dropped by `api/chat.py`, never logged or stored |
| Deployment (Docker, hosting) | [MISSING] | none found |
| Eval reports, crisis recall eval | [MISSING] | folders empty |

---

## 5. AI/ML and dataset audit

**Datasets** (`docs/data_manifest.md`, `ml/data/*`): GoEmotions (en, Apache-2.0) and the human-annotated RUEmoCorp file (roman_ur, CC-BY-4.0 per manifest) mapped to 5 labels `joy, sadness, fear_anxiety, anger, neutral`. I recounted lines: en 44,029 (test 4,404), roman_ur 19,575 (test 1,953); both frozen-test SHA-256 values match `stats.json` and the manifest. [IMPLEMENTED]. DSM-5 is classified as a **reference source, unused**: no code reads it.

**Verified data risks.**
- English `fear_anxiety` has 541 train / 72 val / 80 test rows, so per-class CIs will be wide.
- RUEmoCorp has no source split; the hash split removes exact duplicates only. The raw CSV shows many near-duplicate spelling variants (seen in the dropped `disgust` class). Whether they exist in kept classes: UNVERIFIED. Leakage risk is plausible.
- The roman_ur `neutral` class is the source label `none` and includes English and off-topic text (first rows of `emotion_roman_ur.jsonl`).
- Language is separated; domain (Reddit and social media) differs from wellbeing chat.

**Training code.** Three artifacts that do not agree:
- `ml/notebooks/emotion_training/train_emotion_xlmr.ipynb` (tracked): one pooled XLM-R, class-weighted CE, lr 2e-5, 3 epochs, batch 32, seed 42, temperature scaling on validation, int8 ONNX export, per-language test evaluation with Wilson and bootstrap CIs and ECE. Exports `emotion_int8.onnx`, which the backend loader cannot use.
- `ml/notebooks/train_emotion.py` / `.ipynb` / `_build_notebook.py` (untracked): per-language (distilbert for en, XLM-R for roman_ur), no temperature scaling. The `.py` uses `transformers.__version__` without `import transformers`, a `NameError` risk. The builder's setup cell is an unpinned `pip install`. I did not diff the `.ipynb` against the builder (the builder was modified after the `.ipynb` was written, so it may be stale; UNVERIFIED).
- Neither notebook has stored outputs. **Accuracy, macro-F1, ECE, latency: NOT MEASURED.**

**Inference** (`emotion/classifier.py`): per-language ONNX + tokenizer, `max_length=128`, `padding="max_length"`, softmax over 5 logits. Problems: (a) confidence is raw softmax, not calibrated (docstrings say "calibrated"); (b) the classifier is re-instantiated per request (finding F7); (c) the normalizer's lowercased, punctuation-stripped text is fed to models that were trained on raw text (train/serve skew); (d) `LANGUAGES` import unused (ruff F401).

**Language ID feeds model choice.** A single Roman Urdu marker word in an English sentence routes it to the roman_ur model, and Roman Urdu with no marker routes to the English model. `LangResult.confidence` is never consumed by the orchestrator or gate.

**Forward-looking, UNVERIFIED by me against code:** if you adopt pre-trained models (discussed separately), the Roman Urdu candidate is reported on its Hugging Face card as trained on RUEmoCorp, the same corpus as your frozen test set. A score on that test set would then not measure generalisation; an independent hand-written test set would be needed.

---

## 6. Psychological reasoning engine audit

What exists, mechanism by mechanism:

| Capability | Mechanism | Status | Limit |
|---|---|---|---|
| Emotion label | ML classifier | dormant (no model) | 5 coarse labels |
| Finer feelings | keyword taxonomy `emotion_taxonomy.yaml` | [IMPLEMENTED] | needs a model label first; apostrophe mismatch (`cant breathe` never matches `can't`) |
| Strategy choice | first-match YAML table | [IMPLEMENTED] | effective outputs: clarify / reflect / support; crisis rule unreachable via pipeline because `respond` returns earlier |
| Uncertainty | `confidence < 0.55 -> clarify` | [IMPLEMENTED] | 0.55 is a placeholder; `design.md` says 0.65 |
| Recurring pattern | topic keyword + client-supplied emotion, min 2 turns, max 2 insights, dismissal keys | [IMPLEMENTED] | co-occurrence only; UI never sends history; labels come from the client |
| Evidence mapping | 80-char snippets of the user's own text returned in `insights[].evidence` | [IMPLEMENTED] | the prompt gets only the question text, not the evidence |
| Cognitive distortion | none | [MISSING] | |
| Emotional change over time | only per-day mood average | [MISSING] for emotion | `trend.py` ignores chat emotions |
| Personalization / memory | CRUD exists | [MISSING] in chat | `build_prompt` has no memory or history input |

**Verdict (verified from code):** the system generates a per-message reply. It does not reason across turns or sessions.

**Concrete reasoning defects:**
- `persona._STRATEGY_GUIDE["reflect"]` tells the LLM to "explore a possible pattern", but the evidence list can be `(none)`. The model is then invited to invent a pattern, which conflicts with the product rule against stating unstated causes. The validator catches only a few English phrasings.
- Nuances are passed to the LLM under the heading "Evidence to optionally reference". They are lexicon guesses, not the user's statements.
- No check that a `reflect` reply is phrased as a question or contains the supplied evidence.
- Strategy differences are one sentence in a free-text prompt; the LLM can ignore them.

---

## 7. Backend and system architecture audit

Real request path (`api/chat.py: chat` -> `chat/orchestrator.py: respond`): normalize -> `identify` (raw text) -> `check_crisis(normalized)` -> `EmotionClassifier().predict` -> `tag_nuances` -> `load_engine().decide` -> `detect_patterns` (only if history and strategy in reflect/support) -> `build_prompt` -> `LlmGateway.complete` (PII mask, retry/backoff, OpenRouter model chain) -> `validate_or_fallback`. Degradation works: no model -> clarify, no key -> template, LLM error -> template, rule violation -> template.

Findings on the architecture:
- **Per-request construction** of the classifier (`classifier or EmotionClassifier()`), gateway/provider (`get_gateway`), settings (`LlmSettings()`), and YAML reads (`load_engine`, `_load` in `nuance.py` and `patterns.py`). Correct but wasteful; the classifier case is a real bug once a model exists.
- `provenance` (versions of normalizer, language ID, persona, lexicon, model, taxonomy, rule table, thresholds, patterns, validator, LLM models) is built but not returned or logged; `tech.md` requires logging it per analysis. The `analyses` table exists but nothing writes it.
- `Settings`/`get_settings` (six required secrets) is never called by the app. `[DEAD]`.
- `LlmGateway.complete` retries on any `Exception`, including programming errors; timeouts are enforced only inside the provider.
- RAG, embeddings, vector storage and conversation memory do not exist; the proposal marks RAG optional.
- API contract is Pydantic-validated (`api/schemas.py`); `history[].emotion` and `.language` are unvalidated free strings.

---

## 8. Safety, security and privacy audit

| Area | Status | Evidence |
|---|---|---|
| Safety independent of LLM | [IMPLEMENTED] | `safety/` has no `app.llm` import; `test_safety_no_llm_import.py` passes |
| Crisis content | [MISSING] | no `crisis_lexicon.json`; `check_crisis` always False |
| Crisis matching quality | [PARTIALLY IMPLEMENTED] | substring match on normalized text. The normalizer strips punctuation and rewrites spellings, but lexicon phrases are used as authored, so phrases with punctuation or non-canonical spellings can never match. Entry `language` is not used |
| Crisis reply | [PARTIALLY IMPLEMENTED] | fixed prefix only; `/v1/chat` passes no resources; `/v1/crisis-resources` does not exist in the backend (frontend mock only) |
| Output validation | [PARTIALLY IMPLEMENTED] | 10 English regexes; none for Roman Urdu; `.` does not cross newlines |
| Input validation | [IMPLEMENTED] basic | message 1-4000, history <=200, dismissals <=100; whitespace-only message passes |
| Authentication / authorization | [MISSING] | `deps.py` raises; `/v1/chat` open to anyone, which also burns the free LLM quota; no rate limit |
| RLS | [IMPLEMENTED] in SQL, unused by app | 9 tables enabled; live isolation tests pass |
| Consent | [PARTIALLY IMPLEMENTED] | frontend `useState` only (not persisted, never calls `/v1/consent`); server never checks it |
| PII handling | [PARTIALLY IMPLEMENTED] | `llm/pii.py` masks emails, `http(s)` URLs, long digit runs; names, addresses, handles are sent to the provider; `data_collection: deny` is set per request |
| Prompt injection | [PARTIALLY IMPLEMENTED] | instructions and user text share one `user` message; the validator is the only guard |
| Secrets | [IMPLEMENTED] | `.env*` and `*.local` gitignored; only `.env.example` tracked; `SecretStr` for the API key; pattern scan found none |
| Logging of sensitive text | none | no logging module is used at all (which also means no audit trail) |
| Data deletion | [PARTIALLY IMPLEMENTED] | `DELETE /v1/account` clears in-memory dicts only; no auth user or DB deletion; no retention policy |
| Encryption at rest | [UNVERIFIED] | plaintext columns; depends on Supabase |

---

## 9. Frontend and UX audit

Framework: React + Vite + TS + Tailwind. Routes in `AppShell.tsx`: `/chat /mood /dashboard /memory /settings` behind a consent gate. [IMPLEMENTED]; 14 vitest tests pass; ESLint clean.

| Item | Status | Evidence |
|---|---|---|
| Chat | [PARTIALLY IMPLEMENTED] | `ChatScreen.tsx` sends `{message}` only; shows `reply` only; ignores `strategy`, `nuances`, `insights`, `is_crisis`; no history, no loading state, log kept in component state and lost on reload |
| Insight "that's wrong" action | [MISSING] | backend supports `dismissed_insights`; no UI |
| Mood | [IMPLEMENTED] mock | posts `{mood}` only (no note) |
| Dashboard | [PARTIALLY IMPLEMENTED] | Recharts line; no loading or error state |
| Memory | [PARTIALLY IMPLEMENTED] | list and delete; no add or edit; delete has no confirmation |
| Settings | [PARTIALLY IMPLEMENTED] | export fires a GET and discards the result (no download); account delete has no confirmation |
| Consent | [PARTIALLY IMPLEMENTED] | the `error` state in `ConsentScreen.tsx` is never set to true |
| API integration | [PARTIALLY IMPLEMENTED] | MSW passes `/v1/chat` through to the real backend; everything else is mocked in dev; no auth header; no fetch timeout |
| Contract drift | [BROKEN] | `api/types.ts: ChatReply.evidence` does not exist in the backend response (`nuances`, `insights`); mock `MoodTrends {window}` vs backend `{window_days}`; mock memory PATCH/DELETE lack `{id}` |
| i18n | [IMPLEMENTED] | en + roman_ur JSON; UI language does not influence the chat reply language (the backend detects it) |
| Accessibility | [PARTIALLY IMPLEMENTED] | present: `nav aria-label`, `aria-live` on chat log, `sr-only` label, `role=alert/status/group`, `aria-pressed`. Not found: focus management, breakpoint classes (no `sm:/md:/lg:` in any `.tsx`), automated a11y test. Contrast check is claimed in the proposal; UNVERIFIED |
| Crisis UI | [MISSING] | no display of `is_crisis` or helplines |

---

## 10. Testing, performance and deployment audit

| Suite | Result I observed |
|---|---|
| Backend pytest (24 files, 156 tests incl. 4 live RLS) | **152 passed, 4 failed** (all in `tests/test_chat_insights.py`: `TypeError: StubClassifier.predict() got an unexpected keyword argument 'language'`, raised at `orchestrator.py:92`) |
| Ruff | **2 errors**, both in uncommitted `emotion/classifier.py`: F401 unused `LANGUAGES`, E501 line > 100 |
| Vitest | 3 files, 14 tests passed |
| ESLint | clean |
| CI / audits / build | not run (UNVERIFIED). With the current tree, the CI backend job would be red on ruff and pytest (inference) |

Test blind spots (verified by reading):
- The real `predict()` path (tokenizer + ONNX) has no test; only `predict_from_logits` and the model-missing path do.
- CI installs only `.[dev]`, which lacks `pgserver`/`psycopg`, so the live RLS tests silently skip in CI. `test_processed_datasets.py` also skips in CI because the JSONL files are gitignored, so the frozen-hash check does not run there either.
- No test of crisis matching with real entries, auth, consent enforcement, Roman Urdu validator cases, newline cases, or the frontend-backend contract.
- `persona.build_prompt` has no direct test.

Performance (hypotheses, NOT MEASURED): XLM-R int8 on CPU with padding to 128 on every call; model reload per request (F7); YAML re-read per request; new `httpx.Client` per provider attempt; up to `(max_retries+1) x 3` upstream calls per chat. `design.md` assumes 25-50 MB models and <200 ms; both are unmeasured, and the XLM-R size figure looks optimistic (its embedding table alone is large) [UNVERIFIED].

Deployment: [MISSING]. No Dockerfile, process manager config, hosting target, or production settings. Reproducibility is partial: pinned app dependencies, hashed datasets and seeded notebooks, but unpinned Colab libraries and no stored run outputs.

---
## 11. Critical bugs, technical debt and research gaps

Each finding: **Evidence** / **Status** / **Problem** / **Why it matters** / **Fix** / **Priority**.

**F1. No emotion model**
- Evidence: `ml/export/` has only `.gitkeep`; `emotion/classifier.py: _ensure_loaded`; `pyproject.toml` lacks onnxruntime/transformers.
- Status: [PARTIALLY IMPLEMENTED].
- Problem: `ModelNotAvailable` on every call, so confidence 0.0 and strategy `clarify` always.
- Why: nuances, reflect/support, patterns and the whole "emotion-aware" claim are dormant; no accuracy number can be reported.
- Fix: obtain a model (train, or adopt and convert a pre-trained one), export int8 ONNX to `ml/export/`, declare inference dependencies, then measure per language on the frozen test sets.
- Priority: Critical.

**F2. Safety content missing and crisis reply incomplete**
- Evidence: `backend/lexicons/` empty; `safety/lexicon.py: load_crisis_lexicon`; `api/chat.py: chat` calls `respond` without `crisis_resources`.
- Status: [PARTIALLY IMPLEMENTED].
- Problem: `check_crisis` never fires; if it did, the reply would contain no helpline. `crisis_resources` is never queried.
- Why: this is the project's main safety claim and a viva risk.
- Fix: the team and supervisor author the lexicon and `crisis_resources` rows (project rule: code must not invent them); load resources from the DB (or a reviewed file until the DB is connected) and pass them to `respond`; add an end-to-end test with a fixture lexicon; measure recall on a human-written crisis set.
- Priority: Critical.

**F3. No authentication, no persistence, open chat endpoint**
- Evidence: `api/deps.py` (`get_current_user_id` raises; global `_default_repo`); no JWT or Supabase code anywhere.
- Status: [MISSING].
- Problem: mood, memory, consent, export and delete return 500 in a real run; data is lost on restart; `/v1/chat` has no auth or rate limit and spends the free LLM quota.
- Why: data rights and RLS, which the project promotes, are not exercised by the app; not deployable.
- Fix: verify the Supabase JWT in `get_current_user_id`; add a repository that queries with the user's token so RLS applies (the `Repository` protocol already isolates this); persist messages and `analyses`; add a simple per-user rate limit.
- Priority: Critical (MVP) / High (thesis demo, if the thesis does not claim a deployed system).

**F4. Red working tree**
- Evidence: `tests/test_chat_insights.py: StubClassifier.predict`; `orchestrator.py:92`; ruff output on `classifier.py`.
- Status: [BROKEN].
- Problem: 4 failing tests and 2 lint errors from uncommitted edits.
- Why: CI would fail; masks real regressions.
- Fix: give the test stub a `language` keyword, remove the unused import, wrap the long line, then commit.
- Priority: High (smallest effort, do first).

**F5. Training/serving contract mismatch and missing calibration**
- Evidence: `train_emotion_xlmr.ipynb` exports one `emotion_int8.onnx` + `calibration.json`; `classifier.py` expects `emotion_{lang}_int8.onnx` and `{lang}_tokenizer/` and never reads a temperature; `docs/proposal` says pooled XLM-R, `design.md` says per-language.
- Status: [PARTIALLY IMPLEMENTED].
- Problem: whichever notebook is run, one side must change; product rule demands calibrated confidence but the backend uses raw softmax.
- Why: the clarify threshold depends on confidence meaning something.
- Fix: choose one model strategy, make the exporter and loader agree, apply temperature (or equivalent) in the loader, tune the threshold on validation only, record ECE per language.
- Priority: High.

**F6. No real contextual reasoning across turns or sessions**
- Evidence: `build_prompt` has no history or memory argument; `patterns.py` depends on client-sent `history`; `ChatScreen.tsx`/`hooks.ts` send only `{message}`; nothing reads `memory_items` or `analyses`.
- Status: [PARTIALLY IMPLEMENTED].
- Problem: replies are per-message; "longitudinal" is a daily mood average plus an unreachable keyword counter.
- Why: this is the project's stated differentiator and the research gap.
- Fix: persist each message's emotion/confidence, read recent turns server-side (not from the client) into `detect_patterns`, pass confirmed memory items into the prompt as stated user facts, and add an emotion trend alongside the mood trend.
- Priority: High.

**F7. Classifier rebuilt on every request**
- Evidence: `orchestrator.py: respond` (`classifier = classifier or EmotionClassifier()`); caches `_sessions`/`_tokenizers` are per instance; `api/chat.py` passes none.
- Status: [BROKEN] once a model exists.
- Problem: ONNX session and tokenizer reload per message.
- Why: seconds of latency and high memory churn for XLM-R.
- Fix: create one module-level or app-state classifier and inject it (the existing `classifier` parameter already supports this).
- Priority: High.

**F8. Prompt invites invented patterns; nuances posed as evidence**
- Evidence: `persona._STRATEGY_GUIDE["reflect"]`; `orchestrator` builds `evidence = [*nuances] + insight questions`; `build_prompt` prints "Evidence to optionally reference".
- Status: [IMPLEMENTED] with a design flaw.
- Problem: when no insight exists the model is still told to "explore a possible pattern"; lexicon-guessed nuances are labelled evidence.
- Why: conflicts with the rule never to state an unstated cause; the validator catches only a few English phrasings.
- Fix: make the pattern instruction conditional on a non-empty insight list; label nuances "possible feelings (unconfirmed)"; add a check that reflect replies end with a question.
- Priority: High.

**F9. Consent not enforced**
- Evidence: `AppShell.tsx` (`useState(false)`), `api/chat.py` has no consent check; `/v1/consent` unused by the UI.
- Status: [PARTIALLY IMPLEMENTED].
- Problem: refreshing the page re-asks, and the server processes text and calls a third-party LLM without a stored consent.
- Why: privacy promise and ethics section of the thesis.
- Fix: persist consent (needs F3) and require it server-side before `/v1/chat`.
- Priority: High.

**F10. Output validator is English-only and regex-only**
- Evidence: `validator/output_validator.py` patterns; no Roman Urdu patterns; `.` does not match newlines.
- Status: [PARTIALLY IMPLEMENTED].
- Problem: a Roman Urdu diagnosis or medication reply, or a multi-line English one, can pass.
- Why: half the target users write Roman Urdu.
- Fix: add Roman Urdu patterns authored by a native speaker, compile with `re.DOTALL`, and add tests for both.
- Priority: Medium.

**F11. Crisis matching design**
- Evidence: `safety/detector.py: check_crisis` (`e.phrase in normalized_text`), `normalizer._PUNCT_RE`.
- Status: [PARTIALLY IMPLEMENTED].
- Problem: substring (no word boundary), phrases not normalized the same way as the text, entry `language` ignored.
- Why: both false negatives (punctuation, spelling variants) and false positives (substring inside another word).
- Fix: normalize lexicon phrases with the same `normalize`, match on word boundaries per language, test with fixture entries.
- Priority: Medium.

**F12. Frontend does not use the backend's output and has contract drift**
- Evidence: `ChatScreen.tsx`, `api/types.ts`, `mocks/handlers.ts`.
- Status: [PARTIALLY IMPLEMENTED].
- Problem: strategy, nuances, insights and crisis flag are invisible; types and mocks disagree with the API.
- Why: the demo cannot show the reasoning features.
- Fix: align `ChatReply` with `ChatResponse`, render insights with the evidence and a "that's not right" action that posts `dismissed_insights`, send history, show crisis info.
- Priority: Medium.

**F13. CI skips key checks**
- Evidence: `ci.yml` installs `.[dev]`; `conftest.py: HAS_PG`; `test_processed_datasets.py` skipif.
- Status: [PARTIALLY IMPLEMENTED].
- Problem: RLS live tests and frozen-hash tests do not run in CI, and the skips are silent.
- Why: green CI overstates assurance.
- Fix: add pgserver/psycopg to a test extra; publish the frozen-set hash check as a lightweight test against the committed `stats.json` plus a fetched dataset step, or document the skip.
- Priority: Medium.

**F14. Provenance not logged or stored**
- Evidence: `respond` builds `provenance`; `api/chat.py` discards it; `analyses` table unused; `tech.md` requires logging.
- Status: [PARTIALLY IMPLEMENTED].
- Why: reproducibility claims cannot be demonstrated.
- Fix: return or store it with each analysis (no message text in logs).
- Priority: Medium.

**F15. Dataset risks**
- Evidence: `prepare_datasets.py` (exact-duplicate removal only), raw CSV near-duplicates, roman_ur `neutral` noise, en `fear_anxiety` n=80 in test.
- Status: [UNVERIFIED] for kept-class near-duplicates.
- Fix: near-duplicate check (for example normalized character n-gram similarity) across splits, review a sample of roman_ur `neutral`, and report CIs and per-class results.
- Priority: Medium.

**F16. Dependency declaration and pinning**
- Evidence: `pyproject.toml`, notebooks, `tech.md` (pin versions, shadcn/ui, supabase-js).
- Status: [PARTIALLY IMPLEMENTED].
- Fix: declare inference and test dependencies with a one-line reason each; pin notebook installs; remove or use `framer-motion`; decide on shadcn/ui and supabase-js.
- Priority: Medium.

**F17. Language ID is a heuristic with unused confidence; train/serve text skew**
- Evidence: `identifier.py`; `orchestrator.py` never reads `lang.confidence`; normalizer applied to English and used as model input while training used raw text.
- Status: [PARTIALLY IMPLEMENTED].
- Fix: use `lang.confidence` in the gate; either train on normalized text or feed raw text to the model; measure language-ID accuracy on labelled samples.
- Priority: Medium.

**F18. Smaller debt (Low)**
- `Settings`/`get_settings` unused [DEAD]; YAML re-read per call in `nuance.py`, `patterns.py`, `load_engine`; `compute_trend(window_days)` unused parameter; self-mapping entries in `normalizer._VARIANTS`; whitespace-only chat message accepted; `ur` still allowed in SQL checks and `README`; `ChatResponse` mutable list defaults; delete/export UI without confirmation or download; empty `ml/.venv`; `emotion_training/*.jsonl` duplicate the processed data.

**Research gaps (observations, hypotheses only; no literature check was done).**
- The code's distinctive choices are: auditable versioned YAML strategy table, uncertainty-gated clarify, independent safety package, per-language frozen test sets, question-form insights with the user's own words as evidence.
- Claims that currently lack evidence and would need experiments: emotion accuracy and calibration per language; whether the 0.55 threshold helps; language-ID accuracy on code-mixed text; crisis recall and false-positive rate; validator recall in both languages; whether insights are helpful and acceptable to users; Roman Urdu reply quality of the free LLM; effect of the normalizer on classifier accuracy.
- A defensible ablation (not yet built): bare LLM vs full pipeline, measured on forbidden-reply rate and clarify behaviour.

---

## 12. Documentation vs actual implementation

| Document says | Reality (verified) |
|---|---|
| Proposal 6.2, 12: emotion model "XLM-R fine-tuned on both languages together" | `design.md`, `classifier.py` and the untracked notebooks are per-language; the tracked notebook is pooled |
| `design.md`: `thresholds.yaml` "Current" `clarify: 0.65` | actual file: `clarify: 0.55` |
| `design.md`: `predict(text)` calls `identify(text)` internally | `predict(text, *, language="en")`; the orchestrator passes the language |
| `design.md`: each int8 model about 25-50 MB | unmeasured; likely larger for XLM-R |
| `classifier.py` docstring: "calibrated-confidence prediction" | raw softmax |
| `identifier.py` docstring: "calibrated confidence ... gate routes low confidence to clarify" | heuristic score; never consumed |
| `thresholds.yaml`: "Tuned on the VALIDATION split only" | placeholder; no model to tune |
| Proposal 10: `GET /v1/crisis-resources` Implemented | not in the backend; frontend mock only |
| Proposal 7.7: provider "Qwen or Llama via Groq" | OpenRouter + Gemma/ERNIE (ADR 0001 rules Groq out) |
| Proposal 13: "backend 126 tests, frontend 14" | now 156 backend (152 pass, 4 fail), 14 frontend pass |
| Proposal 15: frontend "Done (mock API)" | chat hits the real backend; other screens mocked; chat ignores most response fields |
| Proposal 9: "pending: Supabase project and repository" | consistent: nothing connects to the DB |
| `README.md`: "English, Urdu script, Roman Urdu"; `pip install -e .` then `pytest` | Urdu script is out of scope; `pytest` needs `.[dev]` |
| `docs/data_manifest.md`: DSM-5 in "Knowledge sources" | no code uses it; classify as reference source |
| `.kiro/specs/emotion-model/tasks.md` task 1 "in progress" | two agent runs were cancelled or timed out; no deliverable exists |
| `tech.md`: shadcn/ui, supabase-js | not installed |

---

## 13. Prioritized findings

- **Critical:** F1 no emotion model; F2 safety content and crisis reply; F3 auth, persistence, open chat endpoint.
- **High:** F4 red working tree; F5 train/serve contract and calibration; F6 no cross-turn reasoning; F7 classifier per request; F8 prompt design for patterns; F9 consent enforcement.
- **Medium:** F10 validator coverage; F11 crisis matching; F12 frontend contract and UI; F13 CI skips; F14 provenance; F15 dataset risks; F16 dependencies; F17 language-ID and skew.
- **Low:** F18 smaller debt.

---

## 14. Recommended architecture improvements (corrections only, no redesign)

1. Keep the current pipeline order. Inject a single long-lived `EmotionClassifier`; cache YAML loads.
2. Make `respond` read recent turns, confirmed memory and prior `analyses` for the authenticated user from the existing `Repository`, instead of trusting client `history`.
3. Implement the production `Repository` against Supabase with the user's token (RLS applies); persist `messages` and `analyses` including `provenance`.
4. Load `crisis_resources` through the same repository and pass them to the crisis path.
5. Apply calibration inside the classifier; use `LangResult.confidence` in the gate.
6. Return a typed response to the frontend that it actually renders (strategy, insights with evidence and dismiss, crisis info).
7. Add the missing declared dependencies; keep everything else as is.

---

## 15. Phase-wise implementation roadmap

| Phase | Goal | Contents | Exit check |
|---|---|---|---|
| 0 | Green baseline | fix the 4 tests and 2 lint errors; commit; delete or ignore `ml/.venv` | `pytest` and `ruff` clean |
| 1 | Emotion model (cut-line phase) | decide train vs pre-trained; export int8 ONNX to `ml/export/`; declare inference deps; singleton classifier; calibration; threshold tuned on validation | per-language metrics with CIs and ECE written to `docs/eval_reports/`; real-inference test passes |
| 2 | Safety content | human-authored crisis lexicon and `crisis_resources`; normalized word-boundary matching; resources passed to reply | crisis recall on a human-written set; end-to-end test |
| 3 | Identity and persistence | JWT verification, Supabase repository, consent enforced, rate limit | route tests with and without token; RLS test through the app |
| 4 | Real reasoning | persist analyses; server-side history to patterns; memory in prompt; reflect-guidance fix; insight UI with dismiss; emotion trend | scripted multi-turn demo; tests for pattern and dismissal flow |
| 5 | Evaluation and write-up | validator Roman Urdu patterns; fresh hand-written Roman Urdu test set; LLM-only vs full pipeline ablation; thesis chapters | evaluation reports; ablation table |
| Optional (only after phase 5) | cognitive-distortion rules, RAG over openly licensed psychoeducation, voice | each only if time allows | per project cut line |

---

## 16. Exact next three actions

1. **Make the build green (about an hour):** add a `language` keyword to `StubClassifier.predict` in `tests/test_chat_insights.py`; remove the unused `LANGUAGES` import and wrap the long line in `emotion/classifier.py`; run `pytest` and `ruff`; commit.
2. **Unblock the emotion model:** answer the two open decisions (which pre-trained models to use, and whether extra labels feed only the display layer or the decision table), then run phase 1 one step at a time, starting with English, and record measured per-language metrics.
3. **Start the human work in parallel:** the team and supervisor author the crisis lexicon and `crisis_resources` entries, plus the hand-written Roman Urdu test set. Code cannot do this for you, and both are needed for honest safety and evaluation results.