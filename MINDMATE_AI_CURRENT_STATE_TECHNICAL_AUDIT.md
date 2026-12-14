# MindMate AI - Current-State Technical Audit (Part 1 of 2)

Audit date: from the working tree at audit time (includes uncommitted edits). Read-only audit. Part 2 is `MINDMATE_AI_CURRENT_STATE_TECHNICAL_AUDIT_PART2.md` (sections 10-20).

## Index
Part 1: 1 Executive summary, 2 Status counts, 3 Repo structure, 4 Architecture diagram, 5 Workflow diagram, 6 AI/ML pipeline, 7 Algorithm-by-algorithm, 8 Datasets and models, 9 Database.
Part 2: 10 API, 11 Feature inventory, 12 File-by-file, 13 Security/privacy, 14 Testing, 15 Code quality, 16 Limitations, 17 Unresolved/mismatches, 18 Research observations, Appendix A (NOT FOUND/UNVERIFIED), Appendix B (checklist).

Conventions
- Evidence is cited as `path` + function/class name. Line ranges are omitted because the file viewer used did not show line numbers; function names are exact.
- Status labels: [TESTED], [IMPLEMENTED-UNTESTED], [PARTIAL], [PLANNED], [DEAD].
- "Tests run by me": I ran `pytest -q -p no:cacheprovider --ignore=tests/test_rls_isolation.py` in `mindmate/backend` with `PYTHONDONTWRITEBYTECODE=1` and an empty `OPENROUTER_API_KEY`. Result: **148 passed, 4 failed** (152 collected). `tests/test_rls_isolation.py` (4 tests, starts a local Postgres and writes a data dir) and all frontend tests (vitest) were **not executed**.
- Paths are relative to `d:\MindMate FYP Project\` unless they start with `mindmate/`.
- Every ML metric (accuracy, F1, ECE, latency) is **NOT MEASURED**: no trained model, evaluation output, or eval report exists in the repo.

---

## 1. Executive summary

1. **The emotion model does not exist in the repo.** `mindmate/ml/export/` holds only `.gitkeep`; `onnxruntime` and `transformers` are not installed in `backend/.venv` and are not in `backend/pyproject.toml`. Every chat message therefore gets `confidence = 0.0` and the `clarify` strategy (`app/chat/orchestrator.py: respond`, `ModelNotAvailable` branch). No emotion, nuance, reflect/support strategy, or pattern insight can occur in the running system today.
2. **The crisis safety layer is inert.** `backend/lexicons/` holds only `.gitkeep` (no `crisis_lexicon.json`), so `check_crisis` always returns `is_crisis=False` (`app/safety/lexicon.py: load_crisis_lexicon`). Even if it fired, `/v1/chat` never passes `crisis_resources`, so the crisis reply would contain no helpline (`app/api/chat.py: chat`). The architecture (safety first, no LLM on crisis path, AST test that safety never imports llm) is sound and tested.
3. **No authentication or database persistence exists.** `get_current_user_id` raises `RuntimeError` unless overridden (`app/api/deps.py`); the repository is a process-global in-memory object (`_default_repo`). All `/v1/mood|memory|consent|export|account` routes return 500 in a real deployment; `/v1/chat` is unauthenticated. No SupabaseRepository, JWT verification, or supabase-js usage was found. The SQL schema with RLS is real and has tests.
4. **Training and serving contracts disagree.** The Colab notebook `ml/notebooks/emotion_training/train_emotion_xlmr.ipynb` trains one pooled XLM-R model on en+roman_ur and exports `emotion_int8.onnx` + `calibration.json` (temperature). The backend loader expects per-language files (`emotion_en_int8.onnx`, `en_tokenizer/`, `emotion_roman_ur_int8.onnx`, `roman_ur_tokenizer/`) and ignores the temperature (raw softmax). A second, untracked per-language notebook (`train_emotion.ipynb` / `train_emotion.py`) matches the loader's file names but has a `NameError` risk (`transformers.__version__` used without `import transformers`).
5. **Good engineering parts:** deterministic, versioned rule modules (normalizer, language ID, reasoning YAML table, nuance tagger, pattern detector, output validator), a gateway with PII masking/retry/model fallback, frozen test sets whose SHA-256 I re-verified, and 148 passing backend tests. **Regression found:** uncommitted edit to `orchestrator.respond` now calls `classifier.predict(..., language=...)`; the test stub in `tests/test_chat_insights.py` has no `language` parameter, so 4 tests fail with `TypeError`.

---

## 2. Actual project status (feature counts by label)

41 features inventoried (table in section 11 of Part 2).

| Label | Count |
|---|---|
| [TESTED] | 17 |
| [PARTIAL] | 8 |
| [IMPLEMENTED-UNTESTED] | 4 |
| [PLANNED] | 11 |
| [DEAD] | 1 |

MVP status (evidence-based): the pipeline code path runs end to end only in its degraded mode (no emotion model, optionally no LLM key -> fixed template). A live OpenRouter call is described in `docs/decisions/0001-llm-provider.md` ("Live probe" notes) but no recorded transcript or test result of a live call is in the repo (UNVERIFIED).

---

## 3. Repository and folder structure

Git: 5 commits (`git log`), branch has uncommitted modifications to `backend/app/chat/orchestrator.py`, `backend/app/emotion/classifier.py`, `backend/tools/verify_migration_live.py`, and untracked `ml/notebooks/train_emotion.{ipynb,py}`, `ml/notebooks/_build_notebook.py`, `.kiro/specs/emotion-model/`, `bazaarlink/`, `.vscode/`.

```
d:\MindMate FYP Project\
  README.md  .env.example  .gitignore  dsm5.pdf (ignored by .gitignore)  MindMate_AI_FYP_Proposal_Updated (1).pdf
  .github/workflows/ci.yml        ruff, pytest, pip-audit, eslint, vitest, build, npm audit, gitleaks
  .kiro/                          specs + steering (tooling, not product code)
  bazaarlink/                     UNRELATED project (referral platform for Haripur market); untracked; not audited
  mindmate/
    backend/
      app/  api/ chat/ db/ emotion/ language/ llm/ longitudinal/ reasoning/ safety/ validator/  config.py main.py
      config/ reasoning_rules.yaml thresholds.yaml emotion_taxonomy.yaml pattern_topics.yaml
      lexicons/  (EMPTY: .gitkeep only)
      tests/     24 test files + conftest.py
      tools/verify_migration_live.py
      pyproject.toml   .env (untracked, gitignored)   .venv (local)
    frontend/ src/{api,chat,consent,dashboard,memory,mood,settings,i18n,mocks,test} + Vite/TS/ESLint configs
    ml/
      data/ fetch_datasets.py prepare_datasets.py label_maps.yaml raw/ processed/
      notebooks/ emotion_training/train_emotion_xlmr.ipynb (tracked), train_emotion.ipynb, train_emotion.py, _build_notebook.py (untracked)
      eval/ (EMPTY)   export/ (EMPTY)
    supabase/migrations/20250101000000_init_schema.sql
    docs/ data_manifest.md annotation_guide.md decisions/0001-llm-provider.md proposal/MindMate_AI_Final_Proposal.md eval_reports/ (EMPTY)
```

Languages: Python (backend, ML), TypeScript/React (frontend), SQL (migration), YAML (rules/config), Markdown. Entry points: backend `app/main.py: app = create_app()`; frontend `src/main.tsx`; ML notebooks (Colab). `backend/.env` and `frontend/.env.local` exist locally and are gitignored (`.gitignore` patterns `.env`, `.env.*`, `*.local`); `git ls-files` shows only `.env.example` tracked.

Inspection note: `README.md` says the app supports "English, Urdu script, Roman Urdu"; code, `product` rules and proposal say Urdu script was removed (see section 17).

---

## 4. Existing architecture diagram (current implementation only)

```mermaid
flowchart LR
  subgraph Browser["Frontend (Vite/React/TS)"]
    UI["Screens: Consent, Chat, Mood, Dashboard, Memory, Settings"]
    MSW["MSW mocks (dev only) for all endpoints except /v1/chat"]
  end
  subgraph API["FastAPI app (app/main.py)"]
    R["Routers: health, chat, mood, memory, consent, data_rights"]
    ORCH["chat.orchestrator.respond"]
    DEPS["deps.py: get_current_user_id (raises), get_repository (in-memory)"]
  end
  subgraph Pipeline["In-process modules"]
    NORM["language.normalizer"]
    LID["language.identifier"]
    SAFE["safety.detector + lexicon (EMPTY lexicon)"]
    EMO["emotion.classifier (ONNX, model absent)"]
    NUA["emotion.nuance + emotion_taxonomy.yaml"]
    RSN["reasoning.engine + reasoning_rules.yaml + thresholds.yaml"]
    PAT["longitudinal.patterns + pattern_topics.yaml"]
    PER["chat.persona.build_prompt"]
    GW["llm.gateway (+ pii.mask_pii)"]
    VAL["validator.output_validator"]
  end
  OR["OpenRouter HTTPS API (external)"]
  MEM[("InMemoryRepository (process memory)")]
  PG[("Supabase Postgres + RLS (schema only; not connected)")]

  UI -->|POST /v1/chat| R
  UI -.->|other routes: mocked by MSW in dev| MSW
  R --> ORCH
  ORCH --> NORM --> LID --> SAFE --> EMO --> NUA --> RSN --> PAT --> PER --> GW --> VAL
  GW -->|HTTPS, key from env| OR
  R --> DEPS --> MEM
  PG -. no code connects .- API
```

---

## 5. Backend workflow (user input to response)

```mermaid
sequenceDiagram
  participant C as Client
  participant A as api/chat.py chat()
  participant O as orchestrator.respond
  participant S as safety.check_crisis
  participant E as EmotionClassifier
  participant R as reasoning engine (YAML)
  participant P as patterns / nuance
  participant G as LlmGateway -> OpenRouter
  participant V as validate_or_fallback
  C->>A: POST /v1/chat {message, history[], dismissed_insights[]}
  A->>A: get_gateway(): LlmSettings() read per request; key None -> gateway None
  A->>O: respond(message, gateway, history, dismissed)
  O->>O: normalize(text); identify(raw text) -> language
  O->>S: check_crisis(normalized)
  alt lexicon match (lexicon file absent today -> never)
    S-->>O: is_crisis
    O-->>C: fixed prefix text (+ resources if passed; API passes none), LLM not called
  else no match
    O->>E: predict(normalized, language)
    alt model/tokenizer/onnxruntime/transformers missing
      E-->>O: ModelNotAvailable -> emotion=None, confidence=0.0
    else model present
      E-->>O: label, softmax confidence
      O->>P: tag_nuances(emotion, normalized, language)
    end
    O->>R: decide(emotion or "neutral", confidence)  (clarify if conf < 0.55)
    opt history present and strategy in {reflect, support}
      O->>P: detect_patterns(history + current turn)
    end
    O->>O: build_prompt(...) single user-role string
    alt gateway is None
      O-->>C: fallback_template(language)
    else
      O->>G: complete(prompt): mask_pii, up to max_retries+1 attempts
      G-->>O: reply or LlmError
      O->>V: regex check (diagnosis / medication / unstated cause)
      V-->>O: reply or fallback_template
    end
  end
  O-->>A: ChatResult (incl. provenance dict)
  A-->>C: ChatResponse (provenance NOT included)
```

---

## 6. AI/ML processing pipeline

Order (`orchestrator.respond`): normalize -> language ID -> crisis check -> emotion classifier -> nuance tagger -> reasoning gate -> pattern detector -> prompt builder -> LLM gateway -> output validator.

What actually feeds what:
- `normalize()` output goes to crisis check, emotion classifier, nuance tagger. `identify()` runs on the **raw** text (not normalized).
- Emotion label + confidence go to the YAML engine (`ReasoningInput(emotion or "neutral", confidence)`). When the model is absent: emotion `None`, confidence 0.0 -> rule `low_confidence_clarifies` -> `clarify`.
- `lang.confidence` (from language ID) is **never consumed** by the orchestrator or the engine, contradicting the module docstring ("so the uncertainty gate can route low-confidence input to clarify").
- Nuances and pattern questions are concatenated into an `evidence` list inserted into the LLM prompt text; the LLM receives them as plain text, and the strategy as a short instruction string (`persona._STRATEGY_GUIDE`).
- The LLM is the only component that produces the user-visible reply (unless fallback). Validator regexes are the only post-filter.
- There is no retrieval, no embedding model, no cognitive-distortion detector, no speech component in the code.

Hybrid classification: **rules (normalizer, language ID, nuance, reasoning table, patterns, validator, safety) + one ML classifier (transformer, ONNX int8; absent) + one generative LLM (remote, prompted)**.

---

## 7. Algorithm-by-algorithm explanation

### 7.1 Roman Urdu normalizer - [TESTED]
- File/func: `app/language/normalizer.py: normalize`, `NORMALIZER_VERSION = "roman_ur-normalizer-0.1.0"`.
- Method: NFKC + lowercase; replace every char not in `[\w\s']` with space; collapse whitespace; per token collapse runs of 3+ identical chars to 2 (`(.)\1{2,}` -> `\1\1`); dictionary replace from `_VARIANTS` (16 entries, e.g. `q->kyun`, `nhi->nahi`, `hy->hai`, `thk->theek`).
- Applied to **all** languages including English. Consequence: English text is lowercased and stripped of punctuation before the emotion model sees it. The training data was not normalized (see 8.4), a train/serve skew.
- Note: `_VARIANTS` has self-maps (`"hai":"hai"`, `"acha":"acha"`) that are no-ops.
- Metrics: NOT MEASURED (unit tests only, `tests/test_normalizer.py`, 9 tests, pass).

### 7.2 Language identifier - [TESTED]
- `app/language/identifier.py: identify`, `LANG_ID_VERSION = "language-id-rules-0.1.0"`.
- Rules: if Urdu-script letters >= 40% of non-space, non-digit chars -> `("en", 0.1)`. Else tokenise Latin words `[a-z']+`; count hits against `_ROMAN_UR_MARKERS` (35 words incl. `hai, nahi, kya, ke, ki, ka, aur, sab, hum, dil, ho`). 0 hits -> `("en", 0.55 if >=3 words else 0.4)`. >=1 hit -> `("roman_ur", min(0.5 + density*1.5, 0.95))`.
- Output: language in {en, roman_ur} + "confidence" (a heuristic score; not calibrated, despite docstring "calibrated confidence").
- Behaviour: one marker word in a long English sentence yields `roman_ur`; Roman Urdu with no marker word yields `en`. Urdu script is routed to `en` with confidence 0.1 and then ignored (confidence unused).
- Accuracy: NOT MEASURED (proposal plans a language-ID evaluation; none found).

### 7.3 Crisis detector - [PARTIAL]
- `app/safety/detector.py: check_crisis`, `app/safety/lexicon.py: load_crisis_lexicon`.
- Method: load `backend/lexicons/crisis_lexicon.json`; flag crisis if any entry `phrase` is a **substring** of the normalized text (`e.phrase in normalized_text`; no word boundaries, phrase itself not normalized, language field of the entry not used for matching).
- Lexicon file: **NOT FOUND**. Result: `is_crisis` always False, `lexicon_version = "crisis-lexicon-missing"`.
- Fixed response: `build_fixed_response` returns a hard-coded supportive prefix (en, roman_ur) + one line per `CrisisResource`. `/v1/chat` never provides resources, so the reply is the prefix only. Recall/false-positive rate: NOT MEASURED (no crisis test set; by project rule humans must author it).
- Independence test: `tests/test_safety_no_llm_import.py` (AST import check) passes.

### 7.4 Emotion classifier (inference) - [PARTIAL]
- `app/emotion/classifier.py: EmotionClassifier`. Labels `("joy","sadness","fear_anxiety","anger","neutral")` in `app/emotion/__init__.py`.
- Method: lazy-load per-language `onnxruntime.InferenceSession` (CPU provider) + `transformers.AutoTokenizer` from `ml/export/emotion_{lang}_int8.onnx` and `ml/export/{lang}_tokenizer/`; tokenise with `truncation=True, max_length=128, padding="max_length"`; feed `input_ids`, `attention_mask`, `token_type_ids` if present; `softmax(logits)`; argmax label; confidence = max probability.
- "Calibrated confidence": **not implemented in the backend**. No temperature or other calibration is applied; confidence is raw softmax. `calibration.json` (written by the xlmr notebook) is never read.
- Language routing: by `identify()` result. Anything other than `en`/`roman_ur` raises `ModelNotAvailable`.
- Availability: model files NOT FOUND; `onnxruntime`/`transformers` not in `pyproject.toml` and not installed in `.venv`. Tests: `predict_from_logits` and the model-missing path are tested; the real `predict()` path has **no test**.
- Compute: int8 XLM-R base on CPU; padding to 128 tokens each call; latency NOT MEASURED.

### 7.5 Emotion model training (Colab notebooks) - [PARTIAL]
Two non-equivalent paths exist (details in 8.4):
- `ml/notebooks/emotion_training/train_emotion_xlmr.ipynb` (tracked): one `xlm-roberta-base`, en+roman_ur train rows concatenated, class-weighted cross-entropy, AdamW lr 2e-5, 3 epochs, batch 32, warmup 6%, fp16 autocast, best epoch by mean of per-language val macro-F1, temperature scaling by grid search on val NLL (0.50..5.00 step 0.05), `torch.onnx.export` opset 17, `quantize_dynamic(QInt8)`, evaluates the **int8 ONNX** on frozen test with Wilson CI (accuracy), bootstrap CI (macro-F1, 1000 resamples), ECE (10 bins).
- `ml/notebooks/train_emotion.py` / `.ipynb` / `_build_notebook.py` (untracked): per-language: `distilbert-base-uncased` for en, `xlm-roberta-base` for roman_ur, HF `Trainer` with weighted loss, optimum ONNX export + dynamic quantization; no temperature scaling in `train_emotion.py` (the builder may differ; not diffed).
- Neither notebook has stored outputs (`outputs_present False` for both), so **no training or evaluation result exists**.

### 7.6 Nuance tagger - [TESTED]
- `app/emotion/nuance.py: tag_nuances`, data `config/emotion_taxonomy.yaml` (`emotion-taxonomy-0.1.0`).
- Method: for the predicted core emotion, test each nuance's marker list (per language) with a regex whole-word match on lowercase text. 5 core emotions x 3-4 nuances. Output: list of nuance names (e.g. `loneliness`, `hopelessness`, `panic`).
- Reads the YAML file on every call (no cache).
- Defect: `_contains_marker` uses `(?<!\w)marker(?!\w)`; markers `cant breathe`, `cant cope` never match "can't breathe" because the normalizer keeps apostrophes. Several markers are ambiguous or outside the stated emotion (`pareshan kun`, `finally` as relief, `alone` as loneliness).
- Role in output: only inserted into the LLM prompt as "evidence"; never returned as a standalone user-facing question except via the LLM and the `nuances` field.
- It is a feeling lexicon, not a risk detector: `hopelessness`/`no point` markers do **not** trigger the safety path.

### 7.7 Reasoning engine / uncertainty gate - [TESTED]
- `app/reasoning/engine.py: ReasoningEngine, load_engine`; rules `config/reasoning_rules.yaml` (`reasoning-rules-0.1.0`), threshold `config/thresholds.yaml` (`thresholds-0.1.0`, `clarify: 0.55`).
- Rules in order: (1) `crisis: true` -> `crisis_response`; (2) `confidence_below: threshold.clarify` -> `clarify`; (3) emotion in sadness/fear_anxiety/anger -> `reflect`; (4) emotion in joy/neutral -> `support`; default `clarify`.
- Orchestrator never sets `crisis=True` in `ReasoningInput` (crisis is handled earlier by early return), so rule 1 is unreachable via the pipeline.
- 0.55 is an untuned placeholder: `thresholds.yaml` comment says "Tuned on the VALIDATION split only", but no model exists to tune. The orchestrator loads YAML on every request (`load_engine()` in `respond`).

### 7.8 Pattern detector ("recurring patterns") - [TESTED] (unit), not reachable from UI
- `app/longitudinal/patterns.py: detect_patterns`, topics `config/pattern_topics.yaml` (6 topics: work, study, family, friends, sleep, money).
- Method: given a list of past turns `(text, emotion, language)` from the **client request body**, for each topic x difficult emotion (`sadness`, `fear_anxiety`, `anger`), collect turns whose stored emotion equals that emotion and whose text contains a topic marker; if >= 2 turns (`min_evidence=2`) produce a hedged question from `_TEMPLATE`, with evidence snippets (80 chars). Sort by evidence count; max 2 insights; `dismissed` keys suppressed.
- It is co-occurrence counting of keywords + client-supplied labels. It does not track emotional change over time, does not read DB history, and runs only when strategy is reflect/support (so never today).
- The frontend (`frontend/src/api/hooks.ts: useSendChat`) sends only `{message}`, never `history`, so insights cannot occur from the UI.

### 7.9 Persona / prompt builder - [IMPLEMENTED-UNTESTED]
- `app/chat/persona.py: build_prompt`, `PERSONA_VERSION = "persona-0.1.0"`. Full text is quoted in 7.12.

### 7.10 LLM gateway + OpenRouter provider + PII masker - [TESTED]
- `app/llm/gateway.py: LlmGateway.complete`: `mask_pii(prompt)`, then up to `max_retries+1` provider calls with exponential backoff (`0.2 * 2**attempt` s), any exception retried, then `LlmError`.
- `app/llm/openrouter.py: make_openrouter_provider`: POST `{base}/chat/completions`, single `user` message (the whole prompt incl. system text), `max_tokens=350`, `temperature=0.7`, `provider.data_collection="deny"`; fallback chain tried only on HTTP 404/429/502/503; other non-200 raises `ProviderError`; per-attempt `httpx.Client(timeout=...)`.
- Defaults (`app/config.py: LlmSettings`): model `google/gemma-4-31b-it:free`; fallbacks `google/gemma-4-26b-a4b-it:free`, `baidu/ernie-5.5-flash-preview:free`; timeout 30 s; `llm_max_retries=1`. Model-name validity on OpenRouter: UNVERIFIED by me (ADR states a live probe; no log saved).
- `app/llm/pii.py: mask_pii`: regex masks emails, `http(s)://` URLs, 8+ char phone-like digit runs. **Names, addresses, handles, schools, non-http URLs are not masked.** The masker runs over the full prompt (including persona text), not only user text.
- Output is generative text; it is not a clinical or validated assessment.

### 7.11 Output validator - [TESTED]
- `app/validator/output_validator.py: validate_reply, validate_or_fallback`, `VALIDATOR_VERSION="output-validator-0.1.0"`.
- 4 diagnosis regexes, 2 medication regexes, 4 unstated-cause regexes (English only; case-insensitive). Match -> reply replaced by a fixed template (en or roman_ur).
- Weaknesses (by code reading, not tested): `.` in patterns does not match newlines, so multi-line replies can slip past `.*` spans; no Roman Urdu patterns, so a Roman Urdu diagnosis/medication reply is not detected; no check for question-form insights or for cause claims phrased differently. False-reject examples are possible (e.g. "try ... dose" phrasing).

### 7.12 Prompts and templates (verbatim, no secrets present)

`app/chat/persona.py` system text `_SYSTEM`:
```
You are MindMate, a warm, caring companion — like a trusted best
friend who listens closely. You are NOT a clinician.

How you talk:
- Be natural, gentle, and human. Short, caring sentences. Not robotic, not
  formal, not repetitive.
- Listen actively: reflect back what you heard, then ask ONE caring follow-up
  question to understand more.
- Reply in the user's language: English or Roman Urdu. Match whichever they use.

Hard rules (never break):
- Never diagnose or name a condition (no "you have depression/anxiety", etc.).
- Never give medication or treatment advice.
- Never claim a cause the user did not state themselves.
- Offer any insight as a gentle QUESTION or a "maybe", never as a fact, and make
  it easy for the user to say "that's not right".
```
Strategy guides `_STRATEGY_GUIDE`:
- `clarify`: "You are unsure what they feel. Do not guess. Warmly ask a simple question to understand better."
- `reflect`: "Gently reflect the feeling you noticed and, as a soft question, explore a possible pattern (e.g. 'I wonder if ...?'). Keep it correctable."
- `support`: "Acknowledge warmly and encourage. Keep it light and caring; a small open question is welcome."

Assembled prompt (`build_prompt`): `{_SYSTEM}\nDetected language: {language}\nDetected emotion (may be uncertain): {emo}\nEvidence to optionally reference: {ev}\nChosen strategy: {strategy} — {guide}\n\nUser said: {user_text}\nYour reply:` (the user's raw text, not normalized, is inserted; no separation between instructions and user text beyond a label).

Pattern question templates (`patterns._TEMPLATE`): en "I've noticed {topic} came up more than once when you felt {feeling}. Does that match how it feels to you, or am I off?"; roman_ur "Maine notice kiya ke jab aap {feeling} the, to {topic} ka zikr ek se zyada baar aaya. Kya ye aap ko theek lagta hai, ya main ghalat samajh raha hoon?"

Fixed templates: `output_validator._FALLBACK_TEMPLATES` (en: "I might be misreading this. Can you tell me a little more about how you're feeling right now?"; roman_ur equivalent). Crisis prefix: `safety.detector._FIXED_RESPONSE_PREFIX` (en and roman_ur). These texts are human-reviewable content embedded in code.

### 7.13 Mood trend - [TESTED]
- `app/longitudinal/trend.py: compute_trend`: per-day mean of integer mood, rounded 2 decimals, sorted by day. Parameter `window_days` is accepted but unused; the window is applied upstream in `api/mood.py: mood_trends`. Days bucketed by `created_at.date()` in the stored timezone (UTC for the in-memory repo).

### 7.14 Not found (verified absent)
Cognitive-distortion tagger, RAG/retrieval, embeddings, pgvector use, speech-to-text, journaling, any "trauma" or "fear-related" specific logic beyond the `fear_anxiety` label and the `panic`/`worry`/`overwhelm` nuance markers.

---

## 8. Dataset and model documentation

### 8.1 Datasets (classification per requirement 7)
| Resource | Role in code | Evidence |
|---|---|---|
| GoEmotions (en) | **dataset + training data** | `ml/data/fetch_datasets.py` (GitHub raw URLs), `prepare_datasets.py: prepare_goemotions`, notebooks |
| RUEmoCorp (roman_ur), human-annotated CSV only | **dataset + training data** | same; pinned HF revision `8fc7f53e2571b4e0894041d25d197a2a9b6a8dfd` |
| `dsm5.pdf` (root) | **reference source / unused**: no code opens or indexes it (`grep` found no reader; `.gitignore` excludes `/*.pdf`). Not training data, not prompt content, not a retrieval corpus today | `docs/data_manifest.md` "Knowledge sources"; proposal 7.10 marks RAG Planned |
| `emotion_taxonomy.yaml`, `pattern_topics.yaml` | human-authored lexicons (rule data) | `config/` |
| Crisis lexicon | NOT FOUND (to be human-authored) | `backend/lexicons/` empty |

### 8.2 Data facts I verified
- Frozen test files exist; I recomputed SHA-256: en `74DDACDD...D053`, roman_ur `BA6E5FBA...EEB` - both **match** `ml/data/processed/stats.json` and `docs/data_manifest.md`.
- Line counts: `emotion_en.jsonl` 44,029; `emotion_roman_ur.jsonl` 19,575; frozen test 4,404 and 1,953. Match `stats.json`.
- Per-split label counts (`stats.json`): en train neutral 12,823 / anger 4,293 / fear_anxiety 541 / joy 15,216 / sadness 2,326; en val fear_anxiety 72; en test fear_anxiety 80. roman_ur is nearly balanced (~3,000-3,200 per class in train; 365-400 in test).
- Licenses (as stated in `docs/data_manifest.md`; I did not re-verify them online): GoEmotions Apache-2.0; RUEmoCorp CC-BY-4.0 (README badge says Apache-2.0, manifest follows stricter). DSM-5 permission is "owner-confirmed", independently UNVERIFIED.

### 8.3 Preparation (`ml/data/prepare_datasets.py`)
- GoEmotions: use official train/dev/test splits; map 27 fine labels -> Ekman -> 5 core via `label_maps.yaml`; drop comments with any `disgust`/`surprise` label (7,646) and with multiple differing core labels (2,588); keep 44,029.
- RUEmoCorp: no source split. Hash split: `sha1(normalized text) % 100` -> <80 train, <90 val, else test. Exact (whitespace/case-normalized) duplicates dropped (427) before splitting, so exact duplicates cannot cross splits. Near-duplicates are not handled: the raw CSV contains many spelling-variants of one message (e.g. repeated "lolxxxx had he nhi ho gye ... nanhay ... bachay" lines, seen in the `disgust` class which is dropped). Whether such near-duplicates exist in the kept classes: UNVERIFIED, plausible leakage risk across train/test.
- Quality observations from samples: the "roman_ur" file contains English and mixed text labelled `neutral` (e.g. a crypto-exchange sentence in the first rows of `emotion_roman_ur.jsonl`); the `none` source label is mapped to `neutral` wholesale. The `neutral` class in roman_ur therefore includes off-topic text.
- Tokenization/cleaning: none beyond label mapping and duplicate removal; training uses the raw text.
- Class mapping caveat (in `label_maps.yaml`): GoEmotions "joy" Ekman group includes approval, admiration, caring, desire, pride.

### 8.4 Model and training facts
| Item | Pooled notebook (tracked) | Per-language script (untracked) | Backend loader expects |
|---|---|---|---|
| Backbone | xlm-roberta-base | en: distilbert-base-uncased; roman_ur: xlm-roberta-base | per-language ONNX |
| Training data | en+roman_ur train concatenated | per-language | - |
| Seed | 42 (random, torch, cuda) | `set_seed(42)` | - |
| Hyperparameters | max_len 128, batch 32, lr 2e-5, 3 epochs, warmup 0.06, wd 0.01, grad-clip 1.0 | same except HF Trainer defaults for warmup/wd | max_len 128 |
| Class weights | from pooled train counts (imbalance differs by language) | per-language train counts | - |
| Calibration | temperature grid search on pooled val NLL, stored in `calibration.json` | none | none applied |
| Export | `emotion_int8.onnx`, root tokenizer files, `model_version.txt` (one string), `calibration.json`, `eval_report.*` | `emotion_{lang}_int8.onnx`, `{lang}_tokenizer/`, multi-line `model_version.txt` | per-language names |
| Library pins | `onnx==1.23.2 onnxruntime==1.31.1 onnxscript==0.7.2`; torch/transformers = Colab defaults (recorded at run) | `>=` ranges, marked UNVERIFIED | not in pyproject |
| Eval | frozen test, per language, with CIs, ECE | frozen test per language | - |
| Results | NONE stored | NONE stored | - |

Other points:
- Pooled training conflicts with `tech.md` "never pool languages" only if read as a training rule (the rule is stated for evaluation); it conflicts with `design`/loader (per-language). The proposal (7.2) says pooled XLM-R, so docs disagree with the loader and with the `docs`-level steering.
- Train/serve skew: both notebooks train on raw text; the backend feeds `normalize()` output (lowercase, punctuation removed, elongation collapsed, spelling variants mapped).
- Checkpoints: none in repo (`ml/export/` empty). Intermediate `best_model`/`runs_*` dirs would be created in Colab only.
- Reproducibility: seeds set; data hashes recorded; `ml/data/raw/SHA256SUMS.txt` exists; Colab torch/transformers versions are not pinned (recorded after the run only).
- `ml/notebooks/emotion_training/emotion_*.jsonl` are 1:1 copies of `processed` files (same byte sizes); gitignored. `stats.json` copy is tracked.
- Bias/generalization risks: Reddit (en) vs social-media/WhatsApp (roman_ur) domain mismatch with a wellbeing chat; en `fear_anxiety` has 80 test rows, so any per-class CI will be wide; `neutral` and `joy` dominate en (12,823 and 15,216 of 35,199 train rows); no evaluation on chat-style or self-disclosure text.
- Multilingual handling: two languages only (`en`, `roman_ur`); detection by marker heuristic (7.2); the app instructs the LLM to reply in the detected language; Urdu script is unsupported and silently handled as `en`.

---

## 9. Database design

Source: `supabase/migrations/20250101000000_init_schema.sql` (one migration). Technology: Supabase Postgres. **No application code connects to it** (no Supabase client, no psycopg usage in `app/`; psycopg/pgserver only appear in tests/tools).

| Table | Key columns / FKs | RLS policies | Written by app code today? |
|---|---|---|---|
| `profiles` | `id` -> `auth.users` (cascade), `display_name`, `locale` in (en, ur, roman_ur) | select/insert/update/delete `auth.uid() = id` | No |
| `consents` | `user_id` -> auth.users, `consent_type`, `granted_at`, `revoked_at` | 4 policies on `user_id` | No (API uses in-memory) |
| `conversations` | `user_id`, `title` | 4 policies | No |
| `messages` | `user_id`, `conversation_id` -> conversations, `role`, `content`, `language` | 4 policies | No |
| `analyses` | `user_id`, `message_id`, `emotion_label`, `confidence`, `strategy`, `lexicon_version`, `threshold_version`, `rule_table_version`, `model_version` | 4 policies | No |
| `mood_logs` | `user_id`, `mood` smallint 1..5, `note` | 4 policies | No |
| `memory_items` | `user_id`, `content`, timestamps | 4 policies | No |
| `crisis_resources` | name, phone, url, country_code, language, `is_active` (no user FK) | select for `authenticated` where active; no write policy | No (never read) |
| `audit_log` | `user_id`, `event_type`, `detail jsonb` | select own only | No |

Observations
- RLS enabled on all 9 tables; cascade deletes from `auth.users`; `ur` is still allowed in `locale`/`language` check constraints although Urdu script is out of scope.
- `messages.content` and `memory_items.content` store plaintext. No column-level encryption, no retention policy, no TTL. Encryption at rest = whatever Supabase provides (UNVERIFIED, not in repo).
- No `emotion`/pattern/profile tables: "patterns", "memory of prior emotions", and "stored profile" do not exist as data structures. `analyses` could hold per-message results but nothing writes to it.
- Unnecessary complexity: `conversations/messages/analyses/audit_log/profiles` (5 of 9 tables) have no code path. `analyses` duplicates information in `ChatResult.provenance`, which the API discards.
- Retrieval logic: only the in-memory repo (`app/db/repository.py: InMemoryRepository`) with `list_moods(since)` filter; data lost on process restart. `delete_all` deletes in-memory dicts only; the "delete account" API does not delete an auth user.
- RLS verification: `tests/test_migration_schema.py` (static, passed in my run) and `tests/test_rls_isolation.py` + `tools/verify_migration_live.py` (ephemeral Postgres; **not executed by me**; `pgserver 0.1.4` and `psycopg 3.3.8` are installed in `.venv`, but they are not declared in `pyproject.toml`).