# MindMate AI - Master Plan (single source of truth)

This document organises the whole project discussion, from the first audit to the final architecture and the implementation order. Detailed audit evidence lives in `MINDMATE_AI_MASTER_AUDIT.md` (repo root). Nothing here reports a result that was not produced by running code.

Tags: **[VERIFIED]** seen in code or a test run; **[DECISION]** agreed with the project owner; **[PROPOSED]** design, not built; **[RESEARCH]** supported by literature but not validated for this project; **[UNVERIFIED]** must be checked before use; **[HUMAN]** needs people, not code.

---

## 1. What MindMate is

A non-diagnostic, multilingual (English, Roman Urdu) wellbeing companion. Final Year Project, University of Haripur. It helps a user reflect, offers observations as correctable questions with evidence, and never diagnoses, gives medication advice, or states a cause the user did not state. **Out of scope:** Urdu script, clinical diagnosis, trauma inference, treatment advice, native mobile.

New direction (this plan): MindMate is not a "How are you feeling?" bot. It should hold meaningful conversations about the user's interests, opinions and experiences, and gradually build an evidence-supported, user-visible understanding of the person. Mental-health content appears only when the conversation naturally supports it.

---

## 2. Decision log (chronological)

| # | Topic | What happened / decision |
|---|---|---|
| 1 | First audit | Read the whole repo. Pipeline and rule modules are sound; the AI core is dormant (no model, no crisis content, no auth, no persistence). Reports: `MINDMATE_AI_CURRENT_STATE_TECHNICAL_AUDIT*.md`. |
| 2 | Emotion-model task | The spec task "training notebook" was dispatched to a sub-agent 3 times: cancelled, interrupted, then timed out after 1 hour. No deliverable exists. A leftover empty `mindmate/ml/.venv` (11.5 MB, only pip) can be deleted. |
| 3 | Progress estimate | About 55% of the core project by my weighted estimate (not measured). Biggest gap: the emotion model (20 of 100 weight points, about 25% done). |
| 4 | Owner request | Do not train locally (storage, time). Use pre-trained models from Hugging Face/Kaggle. Use more than 5 emotions, ideally 100+. Work step by step; do not start the next step until the previous one is complete. |
| 5 | Model research | English candidate `SamLowe/roberta-base-go_emotions-onnx`: MIT, 28 GoEmotions labels (multi-label, sigmoid), int8 ONNX already provided (about 125 MB). Roman Urdu candidate `Inferencelab/roman-urdu-emotion-xlmr-v2`: Apache-2.0, 7 labels (anger, disgust, fear, happy, sad, surprise, none), custom MLP head (`trust_remote_code=True`), PyTorch weights about 1.1 GB, no ONNX. Reported 98.96% accuracy is `verified: false`. Its card says it was trained on RUEmoCorp, the same corpus as our frozen test set, so our frozen Roman Urdu test is contaminated. The card's quick start uses a different owner name (`Khubaib01/...`) than the repo (`Inferencelab/...`): same weights are **[UNVERIFIED]**. |
| 6 | "100 emotions" | No dataset with 100+ labels was found. Largest found: GoEmotions (27 + neutral) and EmpatheticDialogues (32). Decision: a 3-layer emotion design (section 8). The 100+ layer is a human-authored feeling vocabulary, not a trained classifier. |
| 7 | DSM-5 | `dsm5.pdf` is a reference source only. It is not training data and not a retrieval corpus. Allowed uses: (a) a block-list of condition names for the output validator, (b) background in the literature chapter. Not allowed: diagnostic retrieval or criteria checklists. |
| 8 | Second audit | `MINDMATE_AI_MASTER_AUDIT.md`. Current tree: backend 152 passed / 4 failed; frontend 14 passed; ESLint clean; ruff 2 errors (uncommitted edits to `classifier.py`/`orchestrator.py`). |
| 9 | Push | Docs, audits, emotion-model spec, `.env.example` pushed as commit `fc1861e` on `main`. The repo was already public. Left out on purpose: unfinished classifier/orchestrator edits, a stray typo in `verify_migration_live.py`, draft notebooks, `bazaarlink/`, `.vscode/`. |
| 10 | External design | A Psychological Reasoning Engine design was reviewed and adopted with corrections (section 6). I re-computed its worked examples: Mann-Kendall S=-11, Var=37, Z=-1.64, p~0.10; Beta(5,2) mean 0.714; Beta(6,16) mean 0.273, P(theta_t>theta_i)~0.99; Bayes threshold 1/21=0.048. All correct. |
| 11 | Conversation directive | Owner requires a Human-Centered Conversational Intelligence layer (sections 5-9). Conflicts raised and resolved in section 4. |
| 12 | Now | Master plan written; implementation starts with Phase 0, then Phase A, one phase at a time with verification between phases. |

---

## 3. Verified current state

- Backend tests: 156 total, 152 pass, 4 fail (`tests/test_chat_insights.py`, `StubClassifier.predict` lacks a `language` argument). Ruff: 2 errors in `emotion/classifier.py`. Frontend: 14 pass; ESLint clean. [VERIFIED]
- No emotion model: `ml/export/` holds only `.gitkeep`. `onnxruntime`/`transformers` are not declared or installed. Every message gets confidence 0.0 and strategy `clarify`. [VERIFIED]
- Crisis lexicon missing (`backend/lexicons/` empty); `/v1/chat` never passes `crisis_resources`. [VERIFIED]
- No auth (`get_current_user_id` raises), no persistence (in-memory repo), open `/v1/chat`, consent not enforced. [VERIFIED]
- The LLM sees only the current message (`persona.build_prompt` has no history or memory). The prompt tells the model to ask one follow-up question in every reply; the fallback and clarify wording ask about feelings; the chat placeholder is "How are you feeling?". There is no assistant-initiated opener. [VERIFIED]
- The classifier is rebuilt on every request in `orchestrator.respond`, so a real model would reload each time. [VERIFIED]
- Reflect guidance tells the LLM to "explore a possible pattern" even with no pattern; nuances are labelled "evidence". [VERIFIED]
- Strong parts to keep: versioned YAML decision table, safety package that cannot import the LLM (AST test), frozen per-language test sets (hashes re-verified), PII mask, gateway with model fallback, validator, 9-table schema with RLS and live isolation tests.

---

## 4. Conflicts and how they are resolved

| Conflict | Resolution |
|---|---|
| Directive asks for "vulnerabilities", "triggers", "possible concerns"; product rules forbid unstated causes and trauma inference | Store only hypotheses that are visible to the user, carry evidence and alternatives, and can be corrected or deleted. Never label a person as vulnerable. Closed, non-clinical concern ontology reviewed by a human. |
| Web search and current-events openers | Optional (Phase D). Backend performs retrieval from an allow-list; the LLM never gets tools; retrieved text is data, not instructions. Search APIs and free limits are **[UNVERIFIED]**. |
| Memory needs login and storage | Memory tiers come after auth and persistence (Phase B). Phase A uses client-supplied recent turns as untrusted short-term context. |
| Personalisation | Via context and memory only. No claim that conversations retrain the model. Training on user data only with explicit consent and a separate validated pipeline (not planned). |
| Product scope in `product.md` | New layer is an owner-requested addition. `product.md` hard rules stay unchanged; a scope addendum should be added once the owner approves the wording. |
| 5-label rule vs 100+ emotions | 5 core labels drive decisions. Finer labels and the vocabulary layer are for display and prompt only. |
| Roman Urdu test contamination | Independent hand-written Roman Urdu test set required before any Roman Urdu metric is reported. |

---

## 5. Conversational Intelligence Layer [PROPOSED]

**Philosophy.** A thoughtful, curious, context-aware partner. Start with meaningful subjects, not mood checks. Ask relevant follow-ups based on what the user said. Understand meaning, not only keywords. Build understanding over several conversations. Not every conversation is about mental health. Avoid sycophancy, false empathy, artificial intimacy and pretending to have human experiences. Respectfully challenge an assumption sometimes. Ask at most one question at a time and only when it helps.

**Conversation stages (capabilities, not a fixed script):**
- A Interest and perspective discovery: what the user enjoys, studies, works on, thinks.
- B Experience and personal context: events, decisions, relationships, expectations.
- C Values and cognitive exploration: what matters, how they interpret people's behaviour, why they agree or disagree.
- D Emotional and psychological exploration, only when the conversation naturally supports it: reactions, repeated situations, expectations, coping, strengths.
- E Longitudinal understanding: recurring themes and change across conversations.

**Components:**
1. **Dialogue state** (per conversation): recent turns (user and assistant), topics discussed, questions the assistant already asked, whether a mood question has been asked, user's preferred depth.
2. **Dialogue acts** (YAML decision table, first match, like the reasoning table): `open_topic`, `discuss`, `reflect`, `summarize`, `ask_one_question`, `offer_guidance`, `challenge_gently`, `clarify`, `support_human_help`. Rules include: do not ask a question if the last assistant turn asked one and the user did not answer it; do not repeat a mood question; do not ask when the user asked a direct question; summarize after a long exploration of one topic.
3. **Opener generator.** Seeds are human-authored (`config/opener_seeds.yaml`, per language). Opening is chosen from known interests (when memory exists), recent topics, or seeds. If a language has no seeds, no opener is returned. Never a mood question. Current-events openers only in Phase D with verified sources.
4. **Anti-repetition guard.** Compare a draft with previous assistant turns (normalized n-gram overlap) and with already-asked questions; regenerate once, then fall back to a non-question reply.
5. **Persona** rewritten: no mandatory follow-up question; hard rules unchanged (no diagnosis, no medication advice, no unstated cause, insights as questions).
6. **Responsibilities.** The LLM only writes the reply. Strategy, topic tracking, dialogue acts, memory updates, reasoning and safety are deterministic modules with typed inputs and outputs, in one service.

**Quality measurement** (honest, no invented scores): automatic checks per reply (question count, mood-question rate, repetition overlap with earlier assistant turns, language match) plus a human-rated rubric on a scripted scenario set, compared with the old persona (A/B).

---

## 6. Psychological Reasoning Engine (PRE) [PROPOSED]

Separation required by the directive: (1) what the user said, (2) what happened, (3) expressed emotion, (4) possible values and expectations, (5) recurring patterns supported by history, (6) possible concerns, (7) alternative explanations, (8) what is still needed. Distinguish preference vs vulnerability, temporary reaction vs recurring pattern, value vs fear response, observed behaviour vs inferred cause. Only evidence-supported hypotheses; never a fact because an LLM said it.

| Stage | Input | Output | Method |
|---|---|---|---|
| S0 Safety | text, last N turns | none / elevated / crisis | lexicon + classifier, cost-based threshold |
| S1 Perception | normalized text, language | calibrated distribution over 5 core emotions, language confidence | multilingual encoder + temperature scaling |
| S2 Evidence | S1 output, text | evidence item (topics, emotion distribution, day) | versioned YAML topic cues |
| S3 Patterns | user's evidence, mood logs | recurrence posteriors, mood trend | Beta-Binomial; Mann-Kendall |
| S4 Concern | S3 posteriors | ranked hypotheses + alternatives + ambiguity flag | Dirichlet-multinomial |
| S5 Strategy | bands, concern, trend, language | strategy id + allowed-claims list | YAML decision table |
| S6 Generate | ReasoningFrame, confirmed memory | draft reply | constrained LLM |
| S7 Check | draft, frame | approved or fallback | rule validator (en + roman_ur) + grounding check |

All decisions are stored in `analyses.reasoning_trace` (rule id, probabilities, posteriors, evidence ids, versions).

**Methods (definitions, assumptions, evaluation):**
- **Calibration:** temperature scaling, p_i = softmax(z_i / T); T fitted on the validation split by minimising NLL; one temperature per language; applied after int8 quantization. Evaluate with ECE (15 equal-width bins), NLL, Brier, bootstrap intervals, reliability diagram. Assumes validation text resembles deployment text (doubtful for Roman Urdu).
- **Uncertainty gate:** selective prediction. Coverage c(t)=P(max p >= t), selective accuracy a(t)=P(correct | max p >= t). Choose the smallest t whose lower 95% Wilson bound on a(t) reaches a target set by the owner and supervisor. Also require a top-two margin. Fit per language. The current 0.55 is a placeholder.
- **Recurring pattern:** one observation per topic-day. For emotion e and topic c: k of n topic-days had e. theta_t ~ Beta(1+k, 1+n-k); the same on non-topic days gives theta_i. pi = P(theta_t > theta_i | data) by Monte Carlo with a fixed seed. Surface an insight only if n >= 3 topic-days over >= 2 weeks and pi >= pi_0 (policy parameter, placeholder 0.90, shown with a sensitivity table). Prior sensitivity: Jeffreys (0.5, 0.5). Limits: keyword topic cues have low recall; emotion labels are noisy; days are not independent.
- **Mood trend:** Mann-Kendall with tie correction and Sen's slope. S = sum over i<j of sgn(x_j - x_i); Var(S) = [n(n-1)(2n+5) - sum t(t-1)(2t+5)] / 18; Z = (S-1)/sqrt(Var) if S>0, (S+1)/sqrt(Var) if S<0. Require n >= 7 daily values; label only if p < 0.05. Worked check: x = [4,3,3,2,2,3,2] gives S=-11, Var=37, Z=-1.64, p~0.10, so the app says "not enough evidence yet". Replaces the 7-day EWMA (display smoothing only).
- **Concern formulation:** closed non-clinical ontology in YAML (for example academic pressure, sleep and overload, family tension, money worry, connection, uncertainty about the future, self-criticism). Counts N_c of topic-days per concern; posterior Dirichlet(1 + N). Rank by posterior mean; if credible intervals of the top two overlap, or too little data, present both or ask. Each concern carries 2-3 curated alternative explanations that the reply must offer.
- **Safety threshold:** predict crisis when P(crisis | x) > C_fp / (C_fp + C_fn). The cost ratio is a policy decision by the supervisor and a psychology reviewer, recorded in `docs/decisions/`. Example: a miss judged 20x worse gives 1/21 = 0.048. Report recall with a Wilson interval and the resulting false-positive rate. Rolling-window escalation (for example two elevated turns in the last five).
- **Intensity** comes from the user's own 1-5 mood rating, not from text prediction.

**ReasoningFrame** (the only psychology the LLM sees): strategy, language, band, observations (user's own words), possible feelings (unconfirmed), pattern question, evidence ids, alternatives, allowed claims, must-end-with-question flag.

**Validator additions:** Roman Urdu patterns (human-authored), `re.DOTALL`, grounding (concern terms must be in `allowed_claims`; reflect replies end with a question and include an alternative), safety re-check of the draft, one stricter regeneration then a template.

---

## 7. Memory system [PROPOSED, needs Phase B]

Three separated tiers. Not every statement becomes permanent memory.

| Tier | Contents | Lifetime | Source of truth |
|---|---|---|---|
| A Short-term | current topic, recent messages, active discussion, immediate emotional context | one conversation | request context (Phase A: client-supplied and treated as untrusted data; Phase B: server-side) |
| B Long-term | voluntarily shared interests, goals, important experiences, communication preferences, values, user-confirmed facts | until the user deletes it | `memory_items` (user-visible, editable) |
| C Pattern records | repeated situations, repeated reactions, possible triggers, recurring concerns, strengths, supporting evidence, alternative interpretations, confidence and last-verification status | with timestamps | `evidence_items` + derived pattern rows |

Every pattern record carries evidence ids, timestamps and an uncertainty status (`hypothesis`, `user_confirmed`, `user_rejected`). A rejected pattern is never shown again. Users can inspect, correct, delete or disable memory. Consent is stored server-side and enforced before chat, memory and trends. Sensitive conversations are never used for model training without explicit separate consent.

Planned data additions (new migrations, RLS on every table): `evidence_items(id, user_id, message_id, day, topics text[], emotion_probs jsonb, band, language)`; `analyses.reasoning_trace jsonb`; memory status fields; YAML configs `topics.yaml`, `concerns.yaml`, `alternatives.yaml`, `dialogue_acts.yaml`, `opener_seeds.yaml` with `version` and `reviewed_by`.

---

## 8. Emotion model plan [DECISION pending final confirmation]

**Three layers:**

| Layer | Size | Mechanism | Use |
|---|---|---|---|
| Core | 5 labels: joy, sadness, fear_anxiety, anger, neutral | calibrated model output mapped from the fine labels | decision table, gate, safety |
| Fine | 28 labels (English), 7 labels (Roman Urdu) | pre-trained models | display and prompt only |
| Feeling vocabulary | 100+ feeling words, English and Roman Urdu, grouped under the fine labels | human-authored lexicon (extends `emotion_taxonomy.yaml`, which has 17 nuances today) | "Which of these fits you?" choices; the user's choice becomes confirmed memory |

The 100+ layer is reported as vocabulary coverage, not classifier accuracy. A measured score for it would need a hand-labelled test set and would be a stated limitation.

**Candidates (not yet selected; verification gates):**
- English: `SamLowe/roberta-base-go_emotions-onnx`. Gate: map 28 to 5 with a reviewed table (reuse the Ekman grouping in `ml/data/label_maps.yaml`); multi-label sigmoid output needs aggregation per core label; fit calibration on our validation split; evaluate on the frozen English test split (official GoEmotions test, so leakage is not expected, **[UNVERIFIED]** for the model's own split).
- Roman Urdu: `Inferencelab/roman-urdu-emotion-xlmr-v2`. Gates: pin an exact commit; read `modeling_emotion.py` before using `trust_remote_code`; convert to ONNX in Colab (not on the laptop), quantize to int8, verify agreement with the PyTorch outputs, record file size (XLM-R has a large embedding table, so int8 size is **[UNVERIFIED]**, possibly near 0.8 GB); evaluate on an independent hand-written test set, not on the contaminated frozen set; map `disgust`/`surprise` (decision needed).
- Fallback: fine-tune XLM-R base or multilingual DistilBERT in Colab on the frozen splits, only if the pre-trained models fail the independent test.

**Other rules:** language ID becomes a script rule plus a char n-gram classifier, evaluated per language, and its confidence is used by the gate; Urdu script routes to a clarify/template reply; the normalizer is applied only if the model was trained on normalized text (otherwise feed raw text); one long-lived classifier instance; temperature applied per language after quantization; choose by measured per-language macro-F1, ECE and latency, not by label count. Report every metric per language with intervals; never pool languages.

---

## 9. Knowledge system [PROPOSED, optional]

- **RAG over reviewed coping and psychoeducation content** in pgvector (Supabase). Embedding candidate `paraphrase-multilingual-MiniLM-L12-v2` (384-d) **[UNVERIFIED]**. Language-filtered retrieval; Precision@k per language. Only openly licensed or team-authored content. FAISS and LangChain from the first proposal are dropped (one store, one provider, no need for a framework).
- **Current-topic discussion:** backend retrieval from an allow-list of reliable sources, with citations; the LLM must distinguish current facts, general knowledge and opinion, present several perspectives on contested topics, and never invent news or statistics. Not used in every conversation. Needs a search API; availability and free limits **[UNVERIFIED]**.
- **DSM-5:** reference only (decision 7). The output validator's condition-name block-list may be derived from it.

---

## 10. Safety, security and privacy [PROPOSED corrections to the current state]

1. Independent safety layer stays; never imports `app.llm` (AST test kept).
2. Crisis lexicon and `crisis_resources` are human-authored (three languages if scope allows, at minimum en and roman_ur). Lexicon phrases normalized with the same `normalize`; word-boundary matching; resources loaded from the repository and passed to the crisis reply; `GET /v1/crisis-resources` added; end-to-end test with a fixture lexicon in tests only. Never write real crisis phrases or helplines in code or tests.
3. JWT verification (Supabase) in `get_current_user_id`; repository that queries with the user's token so RLS applies; per-user and per-IP rate limit on `/v1/chat`; server-side consent gate; `DELETE /v1/account` removes the auth user and all rows.
4. Logs contain ids, versions, scores and latency, never message text. Provenance is stored, not discarded.
5. LLM receives masked text only; add a template-only mode; residual PII risk (names, handles) documented.
6. Prompt-injection hygiene: instructions in the system message; user, history and retrieved text in delimited data blocks; no tools; validator after.
7. Secrets only in environment variables; `.env` never committed; gitleaks in CI.

---

## 11. Evaluation framework

| Component | Metrics | Test data | Baseline / ablation |
|---|---|---|---|
| Language ID | accuracy, confusion | labelled code-mixed sample | script-only rule |
| Emotion (core) | macro-F1, per-class P/R/F1, confusion, ECE, NLL, Brier, per language, bootstrap CI | frozen English test; independent Roman Urdu set | pre-trained vs fine-tuned; with and without normalizer |
| Gate | coverage vs selective-accuracy curve | validation split | fixed 0.55 |
| Safety | recall (Wilson), FPR, miss list by category | human-written frozen crisis set | lexicon only vs lexicon + classifier |
| Patterns | recall of injected patterns, false-insight rate vs n | synthetic histories (tests logic only) | current keyword counter |
| Trend | detection and false-alarm rate by n and noise | simulation | linear regression |
| Concern | top-1 agreement on synthetic histories; unsupported-cause rate | scripted scenarios | LLM without frame |
| Validator | pass-through rate of unsafe text | about 200 adversarial prompts, two languages | English-only rules |
| Conversation quality | question count, mood-question rate, repetition overlap, language match (automatic); human rubric on scenario set | scripted scenarios | old persona |
| End to end | forbidden-reply rate, unsupported-claim rate, clarify rate, human rating (30-50 prompts), latency p50/p95 | fixed prompt set | A0 plain LLM, A1 + safety, A2 + emotion/gate, A3 + full engine |

Synthetic data tests logic only, not real-user validity. Never pool languages.

---

## 12. Phased roadmap with acceptance criteria

Rule: one phase per run; paste raw `pytest` / `ruff` / `vitest` / `eslint` output; the owner verifies before the next phase starts.

| Phase | Goal | Depends on | Acceptance |
|---|---|---|---|
| 0 | Green baseline: fix 4 failing tests, 2 lint errors, restore stray typo in `verify_migration_live.py`; no commit until owner confirms | - | `pytest` and `ruff` clean |
| A | Conversational Intelligence v1: dialogue state, dialogue-act table, anti-repetition, persona rewrite, recent-turn context, stateless opener, frontend wiring, quality harness | 0 | tests with a stub LLM; frontend tests; quality metrics function tests |
| 1 | Emotion model: choose and verify models, export int8 ONNX, singleton classifier, calibration, per-language evaluation | owner decisions (section 15) | per-language report in `docs/eval_reports/`; real-inference test; latency p50/p95 measured |
| 2 | Safety content wiring (needs [HUMAN] lexicon) | 0 | fixture end-to-end test; recall script |
| B | Auth, persistence, consent, memory tiers, rate limit, deletion | 0 | route tests with/without token; cross-user isolation through the app; consent gate; deletion |
| C | Reasoning engine S2-S5, ReasoningFrame, validator extensions, synthetic-history evaluation | 1, B | unit tests against hand-computed values; injected-pattern recall and false-insight rate |
| 4 | Frontend shows reasoning (strategy, feelings, insights with evidence, "that's not right", crisis info), real export download, delete confirmation | A, C | vitest, contract test against the OpenAPI schema, accessibility checklist |
| E | Evaluation harness and ablations A0-A3 | all above | report generated from real runs only |
| 7 | Deployment: Dockerfile (CPU-only), env config, CI with RLS and dataset-hash tests, clean-clone README | E | fresh-clone run works |
| D (optional) | RAG and web-grounded discussion | B, E | Precision@k per language; source-citation checks |
| Optional | rules-only distortion tagger; voice | E | per cut line |

**Cut line:** if time runs short, drop D, distortion tagger, voice. Keep 0, A, 1, 2, B, C, 4, E.

---

## 13. Human work (code cannot do this)

1. Write the crisis lexicon and referral table; supervisor or psychology review.
2. Choose the miss-to-false-alarm cost ratio and the selective-accuracy target; record in `docs/decisions/`.
3. Review the concern ontology and alternative explanations.
4. Write the 100+ feeling vocabulary, English and Roman Urdu (native speakers for Roman Urdu), and the opener seeds.
5. Hand-write and independently label a Roman Urdu emotion test set (about 150 items minimum) and a crisis test set; keep both out of the public repo.
6. Confirm the FYP deadline so the cut line is real.

---

## 14. Claims and non-claims

**Can claim:** an auditable, uncertainty-aware conversational and reasoning pipeline; statistical components validated on synthetic data; language and safety components evaluated per language on stated test sets.
**Cannot claim:** clinical validity, detection of conditions, that hypotheses are true causes, that insights help users, performance beyond measured sets, that conversations retrain the model, or novelty (the combination "was not found in the sources we reviewed", pending a literature review).

---

## 15. Open decisions for the owner

1. Confirm the two pre-trained models and their verification gates (section 8).
2. Confirm the 3-layer emotion design and that fine labels and the 100+ vocabulary never feed the decision table.
3. Who writes the vocabulary, seeds and test sets (section 13).
4. Map `disgust` and `surprise` to the 5 core labels (needed in Phase 1).
5. Approve a scope addendum in `.kiro/steering/product.md` for this layer.
6. Deadline and cut line.

---

## 16. Thesis mapping (four chapters)

| Chapter | Material |
|---|---|
| 1 Introduction | proposal sections 1-4, problem statement, objectives, scope, this plan's vision |
| 2 Literature review | not yet written; to be done by the team (emotion detection, calibration, selective prediction, cognitive patterns, conversational agents, safety); no citations are made in this repo's documents |
| 3 Requirements and methodology | sections 5-11 of this plan, datasets and licenses (`docs/data_manifest.md`), evaluation framework |
| 4 System design and implementation | sections 4, 6-10, database schema, diagrams from the audit report, test and evaluation results once produced |

---

## 17. Files that belong with this plan

`MINDMATE_AI_MASTER_AUDIT.md` and `MINDMATE_AI_CURRENT_STATE_TECHNICAL_AUDIT*.md` (repo root, evidence); `.kiro/specs/emotion-model/` (to be revised after the model decision); `.kiro/specs/conversation-intelligence/` (Phases 0 and A, executable); `docs/data_manifest.md`; `docs/decisions/0001-llm-provider.md`; `docs/proposal/MindMate_AI_Final_Proposal.md` (to update after Phase A).