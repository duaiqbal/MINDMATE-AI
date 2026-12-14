# MindMate AI - Current-State Technical Audit (Part 2 of 2)

Continues `MINDMATE_AI_CURRENT_STATE_TECHNICAL_AUDIT.md` (sections 1-9, conventions, test-run note). Same evidence rules: function-level citations, labels, "NOT MEASURED" for any metric not recorded.

---

## 10. API documentation

App: `app/main.py: create_app()`; title "MindMate AI", version "0.0.0". CORS: origins from `CORS_ALLOW_ORIGINS` (default `http://localhost:5173`), methods GET/POST/PATCH/DELETE, headers Content-Type/Authorization, no credentials (`tests/test_cors.py`, 4 tests pass).

Auth: every route except `/health` and `/v1/chat` depends on `get_current_user_id`, which **raises `RuntimeError`** unless a test overrides it (`app/api/deps.py`). No JWT parsing exists. Result in a real run: HTTP 500 on those routes. `/v1/chat` has no auth dependency, no rate limit, no consent check.

| Method | Path | Request | Response | Notes |
|---|---|---|---|---|
| GET | `/health` | - | `{"status":"ok"}` | no secrets needed |
| POST | `/v1/chat` | `ChatRequest`: `message` (1-4000 chars), `history` (<=200 items of `{text 1-4000, emotion?, language="en"}`), `dismissed_insights` (<=100 strings) | `ChatResponse`: `reply, language, strategy, emotion?, confidence, is_crisis, used_fallback, nuances[], insights[{key,question,evidence[]}]` | `provenance` not returned; `emotion`/`language` in `history` not validated against allowed sets |
| POST | `/v1/mood` | `{mood:int 1..5, note?<=1000}` | `MoodEntry {id, mood, note, created_at}` 201 | needs user id |
| GET | `/v1/mood/trends?window_days=1..90 (default 7)` | - | `{window_days, points[{day, average_mood, count}]}` | per-day mean |
| GET | `/v1/memory` | - | `{items[{id, content, created_at, updated_at}]}` | |
| POST | `/v1/memory` | `{content 1..2000}` | `MemoryItem` 201 | |
| PATCH | `/v1/memory/{item_id}` | `{content}` | `MemoryItem` / 404 | |
| DELETE | `/v1/memory/{item_id}` | - | 204 / 404 | |
| POST | `/v1/consent` | `{consent_type 1..100}` | `ConsentRecord` 201 | no revoke endpoint although `revoked_at` exists |
| GET | `/v1/consent` | - | list of `ConsentRecord` | |
| GET | `/v1/export` | - | JSON `{user_id, moods, memory, consents}` | returns raw datetimes via FastAPI encoder |
| DELETE | `/v1/account` | - | 204 | deletes in-memory rows only |
| GET | `/v1/crisis-resources` | - | **NOT FOUND in backend** | exists only as an MSW mock in the frontend; the proposal lists it as implemented |

Error handling: Pydantic 422 for invalid bodies; 404 for memory items; no global exception handler; an uncaught exception in `respond` (for example the `TypeError` seen in tests) would surface as 500.

---

## 11. Feature inventory

| # | Feature | Purpose | Status | Files | Algorithm / logic | Dependencies | Test status (my run) | Known limitations |
|---|---|---|---|---|---|---|---|---|
| 1 | Text normalizer | clean Roman Urdu spelling | [TESTED] | `language/normalizer.py` | regex + 16-word variant map | stdlib | 9 pass | applied to English too; train/serve skew |
| 2 | Language ID | choose en vs roman_ur | [TESTED] | `language/identifier.py` | marker-word density | stdlib | 8 pass | heuristic; confidence ignored downstream; accuracy NOT MEASURED |
| 3 | Crisis detector | detect crisis text | [PARTIAL] | `safety/detector.py`, `lexicon.py`, `models.py` | substring match against JSON lexicon | stdlib | 6 pass (mechanism only) | lexicon file NOT FOUND; never fires |
| 4 | Crisis fixed response | no-LLM crisis reply | [PARTIAL] | `safety/detector.py: build_fixed_response`, `chat/orchestrator.py` | static prefix + DB rows | - | 6 pass | API passes no resources; DB never read |
| 5 | Emotion dataset loader | validate JSONL/CSV | [TESTED] | `emotion/dataset.py` | schema checks | stdlib | 4 + 3 pass | used only by tests, not by training or serving |
| 6 | Dataset preparation | build processed data + frozen test | [TESTED] | `ml/data/*.py`, `label_maps.yaml` | label mapping, hash split | PyYAML | `test_processed_datasets` 3 pass (data present); hashes re-verified by me | near-duplicate leakage UNVERIFIED |
| 7 | Emotion classifier inference | label + confidence | [PARTIAL] | `emotion/classifier.py` | ONNX int8 + softmax | onnxruntime, transformers (undeclared, not installed) | 3 pass (no real-model test) | model absent; uncommitted edits |
| 8 | Confidence calibration | calibrated confidence | [PARTIAL] | notebook cell 8; none in backend | temperature scaling (notebook only) | - | none | backend applies none |
| 9 | Training notebooks | train + export + evaluate | [PARTIAL] | `emotion_training/train_emotion_xlmr.ipynb`; `train_emotion.py/.ipynb`, `_build_notebook.py` | see 7.5 | torch, transformers (Colab) | not executed anywhere (no outputs) | two incompatible paths; `NameError` risk in `train_emotion.py` |
| 10 | Nuance tagger | finer feelings | [TESTED] | `emotion/nuance.py`, `emotion_taxonomy.yaml` | whole-word marker match | PyYAML | 6 pass | needs model output to run; apostrophe mismatch |
| 11 | Reasoning engine | pick strategy | [TESTED] | `reasoning/engine.py`, YAML | first-match decision table | PyYAML | 8 pass | crisis rule unreachable; 0.55 untuned |
| 12 | Pattern detector | recurring topic+feeling | [TESTED] | `longitudinal/patterns.py`, `pattern_topics.yaml` | keyword co-occurrence, min 2 turns | PyYAML | 10 pass | client-supplied history; UI never sends it |
| 13 | Persona/prompt builder | constrain LLM | [IMPLEMENTED-UNTESTED] | `chat/persona.py` | string template | - | no direct test (indirect tests failing) | instructions and user text share one string |
| 14 | LLM gateway | timeout/retry/model name | [TESTED] | `llm/gateway.py` | retry with backoff | stdlib | 5 + 8 pass | timeout enforced only via provider |
| 15 | OpenRouter provider | call LLM | [TESTED] | `llm/openrouter.py` | HTTPS, model chain | httpx | 9 pass (mock transport) | no live-call record; model IDs UNVERIFIED |
| 16 | PII masking | strip identifiers | [TESTED] | `llm/pii.py` | 3 regexes | stdlib | 1 pass | no names/addresses |
| 17 | Output validator | block diagnosis/meds/cause | [TESTED] | `validator/output_validator.py` | 10 regexes, EN only | stdlib | 7 pass | no Roman Urdu patterns; newline gap |
| 18 | Chat orchestrator | glue pipeline | [PARTIAL] | `chat/orchestrator.py` | see section 5 | all | 5 pass; 4 related tests FAIL | uncommitted edit broke stub contract |
| 19 | `/v1/chat` endpoint | chat API | [TESTED] | `api/chat.py` | per-request settings read | FastAPI | 3 (`test_chat_endpoint`) + 3 endpoint tests in `test_chat_insights` pass | no auth/rate limit; provenance dropped |
| 20 | Mood log + trend | track mood | [TESTED] | `api/mood.py`, `longitudinal/trend.py` | per-day mean | in-memory repo | pass | not persistent; auth missing |
| 21 | Memory CRUD | user-visible memory | [TESTED] | `api/memory.py` | CRUD | in-memory repo | pass | manual only; chat never reads it |
| 22 | Consent API | record consent | [TESTED] | `api/consent.py` | append record | in-memory repo | pass | no revoke; not enforced anywhere |
| 23 | Export / delete | data rights | [TESTED] | `api/data_rights.py` | dump / pop dicts | in-memory repo | 4 pass | does not touch DB or auth user |
| 24 | JWT auth | identify user | [PLANNED] | `api/deps.py` (stub raises) | - | - | n/a | `SUPABASE_JWT_SECRET` required by `Settings` but unused |
| 25 | Supabase repository | persistence with RLS | [PLANNED] | none | - | - | n/a | comments only |
| 26 | DB schema + RLS | storage + isolation | [TESTED] | `supabase/migrations/...sql` | RLS `auth.uid()` policies | Postgres | static test pass; live RLS tests not executed | `ur` still allowed |
| 27 | Conversation/message/analysis persistence | history, audit | [PLANNED] | tables exist, no code | - | - | n/a | |
| 28 | Frontend screens | UI | [PARTIAL] | `frontend/src/*` | React + TanStack Query | see package.json | vitest not executed | mock API; no auth; memory add/edit missing; no insight UI |
| 29 | Frontend i18n | en + roman_ur UI | [IMPLEMENTED-UNTESTED] | `i18n/*` | react-i18next | - | test files exist, not executed | |
| 30 | MSW mock API | develop UI offline | [IMPLEMENTED-UNTESTED] | `mocks/*` | handlers | msw | not executed | shapes drift from backend (see 17) |
| 31 | CI pipeline | automation | [IMPLEMENTED-UNTESTED] | `.github/workflows/ci.yml` | ruff, pytest, audits, gitleaks | GitHub | no run results in repo | |
| 32 | Cross-session personalization | use history/memory in replies | [PLANNED] | none | - | - | n/a | |
| 33 | Cognitive-distortion detector | rules tagger | [PLANNED] | none | - | - | n/a | |
| 34 | Voice messaging/call | STT input | [PLANNED] | none | - | - | n/a | |
| 35 | RAG / knowledge base | retrieval | [PLANNED] | none | - | - | n/a | DSM-5 PDF unused |
| 36 | Insights UI with "that's wrong" | correction loop | [PLANNED] | API accepts `dismissed_insights`; UI absent | - | - | n/a | |
| 37 | `/v1/crisis-resources` backend route | helpline display | [PLANNED] | frontend mock only | - | - | n/a | |
| 38 | Provenance/version logging | reproducibility | [PARTIAL] | `orchestrator` builds dict; `api/chat.py` drops it | dict only | - | 3 provenance asserts pass | no logging module used; nothing stored |
| 39 | Crisis lexicon + crisis test set | safety content | [PLANNED] | none | human-authored | - | n/a | safety recall NOT MEASURED |
| 40 | Per-language evaluation reports | metrics | [PLANNED] | `docs/eval_reports/` empty | - | - | n/a | all metrics NOT MEASURED |
| 41 | `Settings` / `get_settings` | required-secret settings | [DEAD] | `app/config.py` | pydantic-settings | - | `test_settings` 2 pass | never called by app code; requires 6 vars that the app does not use |

---

## 12. File-by-file implementation analysis

Backend (`mindmate/backend/`)
| Path | Responsibility | Quality / issues |
|---|---|---|
| `app/main.py` | app factory, CORS, router mounting | clean; module-level `app = create_app()` reads env at import |
| `app/config.py` | `Settings` (6 required vars), `CorsSettings`, `LlmSettings` | `Settings` dead; `LlmSettings` re-instantiated per request; `.env` read relative to CWD (`env_file=".env"`) |
| `app/api/chat.py` | `/v1/chat`, `get_gateway` | builds a new `LlmGateway` + provider per request; no auth; drops provenance |
| `app/api/deps.py` | user + repo dependencies | stub raises; global in-memory repo |
| `app/api/{mood,memory,consent,data_rights,health}.py` | CRUD routes | thin, consistent; depend on `Repository` protocol |
| `app/api/schemas.py` | Pydantic models | sound limits; `history.emotion` free string; `nuances: list[str] = []` mutable default (Pydantic copies it) |
| `app/chat/orchestrator.py` | pipeline | late in-function import of `VALIDATOR_VERSION`/`fallback_template` from `output_validator` (the package import is already at top); reloads YAML every call; `identify` on raw vs `normalize` on text |
| `app/chat/persona.py` | prompt | see 7.12 |
| `app/db/repository.py` | protocol + in-memory impl | not thread-safe; defaultdict lookups create keys on read |
| `app/emotion/classifier.py` | ONNX inference | uncommitted rewrite; `LANGUAGES` imported unused; `model_version()` read once per instance; padding to 128 always |
| `app/emotion/dataset.py` | loader | used only in tests |
| `app/emotion/nuance.py` | nuance tagger | reads YAML per call |
| `app/language/*` | normalizer, ID | see 7.1/7.2 |
| `app/llm/{gateway,openrouter,pii}.py` | LLM path | see 7.10; `LlmGateway` retries on any exception incl. programming errors |
| `app/longitudinal/{patterns,trend}.py` | patterns, trend | see 7.8/7.13 |
| `app/reasoning/engine.py` | decision table | clean, validated at load |
| `app/safety/*` | crisis path | independent of `app.llm` (AST test passes); content missing |
| `app/validator/output_validator.py` | reply guard | EN-only regexes |
| `config/*.yaml` | rules, thresholds, taxonomy, topics | human-readable, versioned |
| `tests/` | 24 files, 131 `def test_` | gaps in section 14 |
| `tools/verify_migration_live.py` | live RLS verification script | excluded from ruff; not executed by me |
| `pyproject.toml` | pins fastapi 0.162.0, uvicorn 0.34.0, pydantic 2.10.4, pydantic-settings 2.7.0, pyyaml 6.0.2, httpx 0.28.1; dev: pytest 9.0.3, ruff 0.8.4, sqlglot 26.0.1 | missing: onnxruntime, transformers, numpy (inference); psycopg, pgserver (tests); JWT library; Supabase client. Package versions were not verified against PyPI by me |

Frontend (`mindmate/frontend/`)
- `src/main.tsx` starts MSW in `import.meta.env.DEV` before rendering. `src/AppShell.tsx` holds consent in `useState` (not persisted, never calls `/v1/consent`) and routes to 5 screens.
- `chat/ChatScreen.tsx` posts `{message}` only; displays `reply`; ignores strategy, nuances, insights, `is_crisis`; stores log in component state.
- `mood/MoodScreen.tsx` posts `{mood}` (no note). `memory/MemoryScreen.tsx` lists/deletes only (no add/edit). `dashboard/DashboardScreen.tsx` renders a Recharts line of `average_mood`. `settings/SettingsScreen.tsx` fires `GET /v1/export` and `DELETE /v1/account` with no confirmation and no file download.
- `api/client.ts`: fetch wrapper, no auth header, no timeout. `api/types.ts: ChatReply` declares `evidence: string[]` which the backend does not return (backend returns `nuances`, `insights`).
- Dependencies in `package.json` vs stack rules: **absent** `@supabase/supabase-js`, shadcn/ui components, Tailwind is present (`tailwindcss 4.3.4`), `framer-motion` present but no use seen in the files I read. Versions are exact-pinned.
- Frontend files not read in full: `i18n/*`, `LanguageSwitcher.tsx`, `index.css`, test files (`direction.test.tsx`, `handlers.test.ts`, `screens.test.tsx`), `mockServiceWorker.js` (generated).

ML/data (`mindmate/ml/`): covered in sections 7.5 and 8. `ml/eval/` and `ml/export/` are empty.

---

## 13. Security and privacy review

| Area | Finding | Evidence | Severity |
|---|---|---|---|
| Authentication | none; protected routes 500, `/v1/chat` open | `api/deps.py`, `api/chat.py` | High |
| Authorization/RLS | RLS policies exist in SQL and are tested on ephemeral Postgres, but no app path uses them | migration; no Supabase client | High (for production) |
| Consent | UI-only state; server does not require or check consent before processing text or calling the LLM | `AppShell.tsx`, `api/chat.py` | High (privacy promise) |
| Crisis handling | inert (no lexicon); no helplines in reply | 7.3 | High (safety) |
| Third-party disclosure | user text (plus persona) goes to OpenRouter and then to a model host; `data_collection: deny` reduces but does not eliminate this; PII masking is regex-only | `llm/openrouter.py`, `llm/pii.py` | Medium |
| Prompt injection | user text appended to the same single user message as the system rules; no delimiter or role separation; validator is the only guard and EN-only | `chat/persona.py`, `llm/openrouter.py` | Medium |
| Secrets | `.env` and `.env.local` gitignored; only `.env.example` tracked; `OPENROUTER_API_KEY` held as `SecretStr`, never logged; gitleaks in CI. I did not read secret values | `.gitignore`, `config.py` | Low |
| Env var names | backend: `APP_ENV, CORS_ALLOW_ORIGINS, SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_JWT_SECRET, OPENROUTER_API_KEY, LLM_MODEL_NAME, LLM_FALLBACK_MODELS, LLM_TIMEOUT_SECONDS`, plus code-level `LLM_MAX_RETRIES`, `LLM_BASE_URL` (not in `.env.example`); frontend: `VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY, VITE_API_BASE_URL` | `.env.example`, `config.py` | - |
| Logging of sensitive text | no logging module is used at all; no user text is logged. Also no audit/provenance logging | grep `logging` in `app/` | Low risk / reproducibility gap |
| Input validation | length limits on message/history; no check that `history.language/emotion` are in allowed sets; history is user-controlled and shapes insights | `api/schemas.py` | Low |
| Abuse/DoS | no rate limit; each request can trigger up to (max_retries+1) x 3 model calls on the free quota | `llm/openrouter.py`, `config.py` | Medium |
| Data retention/deletion | no retention policy; delete only affects in-memory data | `repository.py` | Medium |
| Encryption | transport TLS to OpenRouter by URL scheme; at-rest handled by Supabase if used (UNVERIFIED); no app-level encryption | - | Info |
| Dependency audit | pip-audit/npm audit/gitleaks configured in CI; results not in repo | `ci.yml` | Info |

---

## 14. Testing and evaluation status

Backend: 24 test files, 131 `def test_` functions (more with parametrization). My run (without RLS test): **148 passed, 4 failed**.
Failing tests (all in `tests/test_chat_insights.py`): `test_insight_reaches_prompt_when_confident`, `test_no_insight_when_unsure_what_user_feels`, `test_dismissed_insight_is_not_offered_again`, `test_no_history_means_no_insights`. Cause: `StubClassifier.predict(self, text)` in the test lacks the new `language` keyword that `orchestrator.respond` now passes (`TypeError: StubClassifier.predict() got an unexpected keyword argument 'language'`). This is a working-tree regression relative to the last commit (classifier and orchestrator are modified, not committed).
Not executed: `tests/test_rls_isolation.py` (4 tests), `tools/verify_migration_live.py`, all vitest tests (14 `it/test` blocks found by regex in 3 files), CI.
The proposal states "backend 126 tests, frontend 14 tests"; those are claims, not recorded results.

Model evaluation scripts: only inside notebooks (never run). `ml/eval/` empty; `docs/eval_reports/` empty. Therefore accuracy, macro-F1, ECE, per-language CIs, language-ID accuracy, safety recall, validator rejection rate, uncertainty-gate behaviour: all **NOT MEASURED**.

Edge cases:
| Case | Behaviour found | Tested? |
|---|---|---|
| empty message | 422 (`min_length=1`); whitespace-only string passes, `normalize` -> "", `identify` -> (`en`, 0.0) | no |
| >4000 chars | 422 | partially (history size only) |
| unsupported language/Urdu script | treated as `en`, confidence ignored | no |
| model not loaded | `ModelNotAvailable` -> clarify | yes |
| LLM key missing | gateway None -> template | yes |
| LLM timeout/429 | provider chain, then `LlmError` -> template | yes (mock) |
| LLM returns diagnosis | replaced | yes |
| LLM returns Roman Urdu diagnosis | not detected | no |
| real `predict()` path | untested | no |
| language not en/roman_ur passed to classifier | `ModelNotAvailable` | no |

Untested critical paths: real ONNX inference + tokenizer contract; crisis lexicon loading with real entries and the crisis API response including DB resources; auth; Supabase repository; `/v1/chat` with `history` from a client; frontend-to-backend contract; consent enforcement.

Minimal testing strategy (no new architecture): (1) fix the stub signature so the 4 failures disappear, and add a contract test that every classifier stub/real class accepts `language`; (2) a smoke test that loads real exported files when present and asserts logits shape (5) and label order; (3) a schema test comparing `ChatResponse` JSON keys with `frontend/src/api/types.ts`; (4) tests with a tiny human-authored fixture lexicon file to exercise `check_crisis` end-to-end through `/v1/chat`; (5) Roman Urdu and newline cases for the validator; (6) once auth exists, one test per route proving 401 without a token.

---

## 15. Code quality findings (ranked)

High
1. `app/api/deps.py: get_current_user_id` raises `RuntimeError`; five route groups unusable outside tests. In-memory global repo. (Sections 3, 10.)
2. Safety lexicon file missing; crisis path never triggers; `/v1/chat` passes no `crisis_resources`. (7.3)
3. Uncommitted edit broke 4 tests (`StubClassifier` signature). (14)
4. Training/serving mismatch: pooled single ONNX + temperature vs per-language loader; confidence not calibrated in backend; inference dependencies undeclared (`pyproject.toml`). (7.4, 8.4)
5. No server-side consent enforcement; frontend consent not persisted.

Medium
6. Normalizer applied before the emotion model but models trained on raw text (distribution shift).
7. `identify()` confidence unused; Roman Urdu detection is a 35-word marker list; mis-routing sends text to the wrong per-language model.
8. Output validator EN-only, `.` without DOTALL, regex-only.
9. Provenance computed then discarded; no logging, contrary to the "log versions per analysis" rule in `tech.md`.
10. `Settings`/`get_settings` dead and requires secrets the app never uses.
11. YAML (`reasoning_rules.yaml`, `emotion_taxonomy.yaml`, `pattern_topics.yaml`) re-read from disk on every request in three modules.
12. `LlmGateway` retries on any `Exception`, including coding errors; provider builds a new `httpx.Client` per attempt.
13. Frontend/backend contract drift (`ChatReply.evidence`, mock `window` vs `window_days`, mock PATCH/DELETE `/memory` without `{id}`, mock export shape).
14. Near-duplicate handling absent in RUEmoCorp split; `neutral` class in roman_ur includes off-topic/English text.
15. Two competing training notebooks; `train_emotion.py` uses `transformers.__version__` with no `import transformers` (only `from transformers import ...`), which raises `NameError` when the cell runs.
16. Nuance markers `cant breathe`/`cant cope` cannot match "can't".

Low
17. `compute_trend(window_days)` parameter unused; self-mapping entries in normalizer `_VARIANTS`; `LANGUAGES` unused import in `classifier.py`; `emotion.dataset` only used by tests.
18. `nuances: list[str] = []` default in `ChatResponse`.
19. SQL check constraints still allow `ur` while Urdu is out of scope; README still lists "Urdu script".
20. `emotion_training/*.jsonl` duplicate copies of processed data.

Suggested fixes that preserve behaviour (not applied): add `language` kwarg to the test stub; pass DB-loaded resources to `respond`; cache YAML with `lru_cache`; return/log `provenance`; apply temperature from `calibration.json` inside `EmotionClassifier`; add `import transformers` to the notebook; declare inference dependencies.

---

## 16. Existing technical limitations

- No trained model; all emotion-dependent behaviour is dormant; chat is effectively "LLM reply conditioned on a clarify instruction".
- Per-message processing: the only cross-turn memory is the `history` list a client chooses to send; nothing is stored server-side.
- Roman Urdu handling depends on a small word list and a tiny spelling map; accuracy unmeasured; the dataset for Roman Urdu is social-media text, not support conversations.
- LLM is a free-tier remote model through OpenRouter; availability, quota (UNVERIFIED), and quality in Roman Urdu are unevaluated (ADR "Not verified / risks").
- Safety depends entirely on a not-yet-written lexicon and not-yet-populated `crisis_resources` table.
- Frontend runs against mocks except chat; no login.

### Psychological reasoning and personalization (section E of the brief)
| Topic | Verdict | Mechanism | Evidence |
|---|---|---|---|
| Emotion handling | CONCEPTUAL in practice (model absent); code IMPLEMENTED | ML classifier (absent) + deterministic rules + LLM prompt | 7.4, 7.7 |
| Fear/anxiety content | label `fear_anxiety` + nuances `worry/panic/overwhelm/social_anxiety` | ML label + keyword rules | `emotion_taxonomy.yaml` |
| Trauma-related content | NOT FOUND (by design: no trauma inference) | - | product rules; no code |
| Recurring patterns | IMPLEMENTED (unit-level), unreachable from UI | deterministic keyword co-occurrence on client-supplied history | 7.8 |
| Cross-conversation emotional change | NOT FOUND (only a per-day mood-log average) | - | `trend.py` |
| User history / memory / personalization | memory CRUD exists; **not used in chat**; no profile lookup in the prompt | stored lookup not wired | `orchestrator.py` has no repo access |
| Sensitive data | stored plaintext (schema), in-memory today | - | 9 |
| High-risk / crisis | mechanism IMPLEMENTED, content absent -> inactive; hopelessness nuance is not a crisis trigger | deterministic substring lexicon | 7.3, 7.6 |

**Verdict:** the system does not perform real contextual reasoning across turns or sessions. It generates an emotion-conditioned (when a model exists) reply per message; the only cross-turn element is a keyword co-occurrence counter over a client-provided history, which currently receives no input from the UI. The LLM receives one message and its prompt contains no conversation history, no stored memory, and no user profile (`build_prompt` signature).

---

## 17. Unresolved issues, TODOs, FIXMEs, and doc/code mismatches

No `TODO`/`FIXME` markers found in `backend/app`, `ml/notebooks`, `ml/data`, `frontend/src` (grep). Unresolved items are expressed as "pending"/UNVERIFIED notes in docs.

| Doc/proposal says | Code shows |
|---|---|
| Proposal 6.2: emotion model "XLM-RoBERTa base fine-tuned on both languages together" | Backend loader requires per-language ONNX files; `design`/`tech` rules say per-language |
| Proposal 7.7: "Planned provider: Qwen or Llama via Groq" | Code uses OpenRouter + Gemma/ERNIE; ADR 0001 says Groq ruled out |
| Proposal 10: `GET /v1/crisis-resources` Implemented | Not in backend |
| Proposal 15/11: "Frontend screens Done (mock API)" | `/v1/chat` passes through to the real backend; others mocked; chat UI omits history, strategy, insights |
| Proposal 11 pending item: "showing nuances and insights with a 'that's not right' button" | confirmed absent |
| Proposal 13: "backend 126 tests, frontend 14 tests" | I counted 131 backend `def test_` (152 collected excluding RLS file; 148 passed, 4 failed); frontend 14 blocks, not executed |
| `thresholds.yaml`: "Tuned on the VALIDATION split only" | threshold 0.55 is a placeholder; no model to tune |
| `identifier.py` docstring: "calibrated confidence ... gate routes low confidence to clarify" | language confidence is not used by the gate; scores are heuristics |
| `classifier.py` docstring: "calibrated-confidence prediction" | raw softmax |
| `README.md`: supports "Urdu script" | out of scope per proposal/product; `identify` maps Urdu script to `en` @ 0.1 |
| `README.md` setup: `pip install -e .` then `pytest` | `pytest` is a dev extra (`.[dev]`) |
| `.kiro` spec `emotion-model` task 1 | status shows in progress in the task tool; a sub-agent run was cancelled before completing; no output files exist |
| Frontend `ChatReply` type vs backend | `evidence` vs `nuances/insights` |
| Frontend mock `MoodTrends {window:"7d"}` vs backend `{window_days}` | mismatch |
| Frontend mock `PATCH/DELETE /memory` vs backend `/memory/{id}` | mismatch |
| `docs/data_manifest.md`: DSM-5 "knowledge base" | no code uses it |

---

## 18. Research-related observations (no novelty claims, no citations)

- Domain: non-diagnostic, multilingual (en, Roman Urdu) conversational wellbeing support with an emotion classifier, rule-based strategy selection, and an LLM for wording.
- Technical approach in this code: rule-first pipeline; ML used only for a 5-class emotion label; a YAML decision table gates a free-text LLM; regex output guard; lexicon-based safety path independent from the LLM.
- Assumptions embedded: (a) 5 coarse labels derived from GoEmotions/Ekman and RUEmoCorp transfer to supportive chat text; (b) Reddit and social-media text approximate user self-disclosure; (c) softmax (or temperature-scaled softmax) probability is a usable uncertainty signal for routing to "clarify"; (d) keyword co-occurrence approximates a "pattern"; (e) regexes approximate policy compliance of LLM output; (f) a heuristic marker list distinguishes Roman Urdu from English.
- Looks common in this space (observation from the code only): fine-tuned transformer emotion classifier, quantized ONNX serving, prompt-constrained persona, keyword safety lists, PII masking.
- Looks distinctive in this codebase: auditable versioned YAML strategy table with a logged provenance dict; independence of the safety package enforced by an AST test; frozen, hash-verified per-language test sets; "insight must be a question with the user's own words as evidence" implemented as a template + dismissal key; refusal to fabricate crisis phrases or helplines in code.
- Claims that would need experimental validation: emotion accuracy/macro-F1 per language with CIs; calibration quality (ECE) before/after temperature scaling; whether the 0.55 threshold improves outcomes; language-ID accuracy on code-mixed text; safety recall/false positives on human-written crisis items; validator precision/recall on forbidden replies (both languages); whether nuance/pattern prompts improve user-rated helpfulness; Roman Urdu reply quality of the free LLM; effect of the normalizer on classifier accuracy.

---

## Appendix A - NOT FOUND / UNVERIFIED

NOT FOUND
- Trained model files, tokenizers, `model_version.txt`, `calibration.json`, `eval_report.*` (`ml/export/` empty).
- Any stored training/evaluation output (no notebook outputs).
- `backend/lexicons/crisis_lexicon.json`; any `crisis_resources` rows; any crisis test items.
- JWT verification, Supabase client code, `SupabaseRepository`, supabase-js usage in the frontend, shadcn/ui components.
- `/v1/crisis-resources` backend route; consent revoke endpoint.
- Server-side persistence of messages, analyses, patterns, audit events.
- RAG, embeddings, pgvector usage, DSM-5 reader, distortion tagger, voice code.
- Logging configuration.
- Eval reports, `ml/eval` scripts, safety recall evaluation.
- `docs/annotation_guide.md` content was not read (listed, 1,296 bytes).

UNVERIFIED (and why)
- Live OpenRouter behaviour, model-ID validity, free-tier quotas (no recorded run; ADR notes only).
- Dataset licenses and the DSM-5 permission (taken from `docs/data_manifest.md`, not re-checked online).
- Whether near-duplicates exist across RUEmoCorp splits in kept classes (not analysed).
- Whether `train_emotion.ipynb` differs from `train_emotion.py` beyond the cell split (not diffed); `_build_notebook.py` not read in full.
- Live Postgres RLS behaviour (test exists; I did not run it because it writes a local data dir).
- Frontend test results and CI results (not executed / not available).
- Package versions in `pyproject.toml` and `package.json` against registries (not checked; `fastapi 0.162.0`, `vite 8.3.6`, etc. are taken as written).
- Contents of `backend/.env` and `frontend/.env.local` beyond variable names (deliberately not read).
- `bazaarlink/` (unrelated project, untracked) and `.kiro/` were not audited as product code.
- Supabase encryption-at-rest and retention behaviour.

---

## Appendix B - Inspection checklist

| Module | Status |
|---|---|
| `backend/app/main.py`, `config.py` | inspected |
| `backend/app/api/*` (chat, deps, schemas, mood, memory, consent, data_rights, health) | inspected |
| `backend/app/chat/*` | inspected |
| `backend/app/db/repository.py` | inspected |
| `backend/app/emotion/*` (classifier, dataset, nuance, `__init__`) | inspected |
| `backend/app/language/*` | inspected |
| `backend/app/llm/*` (gateway, openrouter, pii) | inspected |
| `backend/app/longitudinal/*` | inspected |
| `backend/app/reasoning/engine.py` | inspected |
| `backend/app/safety/*` | inspected |
| `backend/app/validator/*` | inspected |
| `backend/config/*.yaml` (4) | inspected |
| `backend/lexicons/` | inspected (empty) |
| `backend/tests/` | partially inspected: read `conftest.py`, `test_chat_insights`, `test_chat_orchestrator`, `test_cors`, `test_emotion_classifier`, `test_processed_datasets`, `test_safety_layer`, `test_safety_no_llm_import`; others counted and executed but not read line by line |
| `backend/tools/verify_migration_live.py` | partially inspected (head + grep) |
| `backend/pyproject.toml`, `.env.example` | inspected |
| `supabase/migrations/*.sql` | inspected |
| `ml/data/*.py`, `label_maps.yaml`, `processed/stats.json` | inspected; hashes and line counts re-verified |
| `ml/data/raw/*` | sampled via grep only |
| `ml/notebooks/emotion_training/train_emotion_xlmr.ipynb` | inspected (all code cells) |
| `ml/notebooks/train_emotion.py` | inspected; `.ipynb` summarized; `_build_notebook.py` grep only |
| `ml/eval`, `ml/export` | inspected (empty) |
| `frontend/src` api, chat, consent, dashboard, memory, mood, settings, AppShell, main, mocks/handlers | inspected |
| `frontend/src` i18n, tests, CSS, `mockServiceWorker.js` | listed, not read |
| `frontend/package.json` | inspected |
| `docs/` data_manifest, decision 0001, proposal | inspected; `annotation_guide.md` not read; `eval_reports` empty |
| `.github/workflows/ci.yml` | inspected |
| `README.md`, `.gitignore`, `.env.example` | inspected |
| `dsm5.pdf`, `MindMate_AI_FYP_Proposal_Updated (1).pdf` | not opened (binary); the markdown proposal in `docs/proposal/` was used instead |
| `bazaarlink/`, `.kiro/`, `.vscode/` | out of scope / not audited |