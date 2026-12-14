# Implementation Plan: Conversation Intelligence (Phase 0 + Phase A)

## Overview

Make MindMate converse like a thoughtful partner instead of looping on mood questions, using the existing pipeline. Source of truth: `mindmate/docs/MINDMATE_MASTER_PLAN.md` (sections 5 and 12) and `requirements.md` in this folder. One task per run; each task ends with raw `pytest -q -p no:cacheprovider` and `ruff check` output (run from `mindmate/backend`, using `.venv\Scripts\python.exe`), and frontend `vitest`/`eslint` when the frontend is touched. Do not commit or push. Do not install packages.

Verified facts the tasks depend on:
- `app/chat/persona.py: build_prompt` takes no history; `_SYSTEM` tells the model to ask one follow-up question every reply; `_STRATEGY_GUIDE["reflect"]` says to explore a pattern even when none exists; nuances are passed as "Evidence".
- `app/validator/output_validator.py` fallback templates ask about feelings.
- `app/api/schemas.py: HistoryTurn` is user-only (`text`, `emotion`, `language`); `ChatRequest.history` max 200.
- With no emotion model the strategy is always `clarify` (confidence 0.0); this must not produce mood questions.
- Working tree has uncommitted per-language edits in `app/emotion/classifier.py` and `app/chat/orchestrator.py`; keep them.

## Task Dependency Graph

Strictly sequential (tasks touch the same files).

```json
{
  "waves": [
    { "id": 1, "tasks": ["1"] },
    { "id": 2, "tasks": ["2"] },
    { "id": 3, "tasks": ["3"] },
    { "id": 4, "tasks": ["4"] },
    { "id": 5, "tasks": ["5"] },
    { "id": 6, "tasks": ["6"] },
    { "id": 7, "tasks": ["7"] },
    { "id": 8, "tasks": ["8"] }
  ]
}
```

## Tasks

- [x] 1. Phase 0: green baseline
  - In `backend/tests/test_chat_insights.py` give `StubClassifier.predict` a `language` keyword argument (default `"en"`), so the 4 failing tests pass with the per-language classifier edits kept.
  - In `backend/app/emotion/classifier.py` remove the unused `LANGUAGES` import and wrap the line longer than 100 characters, with no behaviour change.
  - `backend/tools/verify_migration_live.py` has a stray typo on about line 101 (`cfs     cc = c1.cursor()`). First run `git diff -- mindmate/backend/tools/verify_migration_live.py` and confirm that this one line is the only change; then restore that line to `cc = c1.cursor()` with its original indentation.
  - Verification: `pytest -q -p no:cacheprovider` from `mindmate/backend` shows all tests passing (the 4 live-RLS tests may be skipped if pgserver is unavailable; say so); `ruff check --no-cache .` is clean; `git status --short` is listed in the report.
  - Requirements: CI0

- [x] 2. Dialogue state module
  - Create `backend/app/chat/dialogue.py` with a frozen dataclass `DialogueState` and `build_state(turns, language)`. `turns` is a list of `(role, text)` pairs (roles `user`/`assistant`). Fields: `turn_count`, `topic_counts` and `current_topic` with `current_topic_turns` (reuse the topic markers in `config/pattern_topics.yaml`; load YAML once, cached), `assistant_questions` (last 5 assistant questions, normalized text), `last_assistant_asked_question`, `mood_question_asked_recently` (last 4 assistant turns).
  - Create `backend/config/dialogue_rules.yaml` with `version`, phrase lists for mood-question detection in `en` and `roman_ur` (mark "PENDING HUMAN REVIEW" at the top), `recent_window`, and other thresholds. Do not hard-code these values in Python.
  - Pure functions, no I/O besides the cached YAML load; missing config means a safe default state.
  - Tests in `backend/tests/test_dialogue_state.py`: empty turns, question detection, mood-question detection in both languages, topic consecutive counts, window limit, never mutates inputs.
  - Verification: `pytest -q backend/tests/test_dialogue_state.py`, then the full suite and `ruff check`.
  - Requirements: CI1

- [x] 3. Dialogue-act decision table
  - Create `backend/config/dialogue_acts.yaml` (first-match table, versioned) and `backend/app/chat/acts.py` with `load_act_engine()` and `choose_act(features) -> ActDecision(act, rule_id, version)`. Follow the structure of `app/reasoning/engine.py` (validated at load, unknown condition raises).
  - Inputs: message features (`is_direct_question`, `asks_for_advice`, `word_count`, `has_overgeneralisation_cue`), state fields from task 2, reasoning `strategy`, `insights_available`, `emotion_known`. Cue lists (direct-question and advice phrases, overgeneralisation cues such as "always/never/everyone" and Roman Urdu equivalents) live in `dialogue_rules.yaml`, marked PENDING HUMAN REVIEW.
  - Rule order (first match wins): direct question -> `discuss` (answer first, no question); asks for advice -> `offer_guidance`; long exploration of one topic (`current_topic_turns` at or above a configured threshold) -> `summarize`; overgeneralisation cue and no recent challenge -> `challenge_gently`; insights available and strategy in reflect/support -> `reflect`; last assistant turn asked a question -> `discuss`; very short message -> `ask_one_question`; default -> `discuss`. The strategy `clarify` caused by a missing emotion model (`emotion_known` false) must map to a topic-based act, never a mood question.
  - Tests in `backend/tests/test_dialogue_acts.py`, one per rule, plus: version recorded, unknown condition rejected, no mood-question act exists, `emotion_known=false` never yields a feelings question.
  - Verification: new tests, full suite, `ruff check`.
  - Requirements: CI2

- [x] 4. Prompt and persona rewrite, anti-repetition, neutral fallback
  - In `backend/app/chat/persona.py` extend `build_prompt` with optional keyword arguments `recent_turns`, `act`, and `state` while keeping existing calls working. Replace the mandatory "ask ONE caring follow-up question" with act-specific guidance (one `_ACT_GUIDE` entry per act; at most one question; no question for `summarize`, `offer_guidance`, or `discuss` when the user asked a question). Keep the hard rules block. Bump `PERSONA_VERSION`.
  - Put recent turns in a delimited data block, labelled as untrusted conversation text, never as instructions. Cap the number and length of turns included.
  - Fix reflect guidance: pattern wording only when an insight exists. Label nuances "possible feelings (unconfirmed)", not "evidence".
  - Add `backend/app/chat/repetition.py`: normalized word 3-gram overlap against earlier assistant turns, repeated-question detection, threshold from `dialogue_rules.yaml`.
  - In `backend/app/validator/output_validator.py` add `neutral_fallback_template(language)` (not about feelings; en and roman_ur; mark the roman_ur wording PENDING HUMAN REVIEW). Do not change existing templates or `validate_reply`.
  - Orchestrator wiring (`backend/app/chat/orchestrator.py`): build state and act after the reasoning decision; pass them to `build_prompt`; after validation, if the draft repeats, regenerate once with an added instruction; if it still repeats (or a mood question is forbidden and the draft asks one), use the neutral fallback. Record `dialogue_act`, `dialogue_rules_version` and `acts_version` in provenance; add `dialogue_act` to `ChatResult`.
  - Tests: `backend/tests/test_persona_prompt.py` (history block delimited; no mandatory question text; pattern text only with insights; nuance label), `backend/tests/test_repetition.py`, orchestrator tests with a capturing stub gateway (no mood question when the emotion model is missing; regenerate once; neutral fallback).
  - Verification: new tests, full suite (existing tests must still pass), `ruff check`.
  - Requirements: CI3, CI4

- [x] 5. API contract: assistant turns and dialogue act
  - In `backend/app/api/schemas.py` add `role: Literal["user","assistant"] = "user"` to `HistoryTurn` (backward compatible), keep size limits, and add `dialogue_act: str | None` to `ChatResponse`. History is untrusted: validate `language` and `emotion` against the allowed sets (or default them) without rejecting existing valid requests.
  - In `backend/app/api/chat.py` pass the turns to `respond`; pattern detection must use only user turns.
  - Tests: old-style request still works; assistant turns reach the state builder; invalid role returns 422; response contains `dialogue_act`; oversized history returns 422.
  - Verification: new tests, full suite, `ruff check`.
  - Requirements: CI5

- [x] 6. Opener endpoint
  - Create `backend/config/opener_seeds.yaml` (versioned; per-language lists; mark PENDING HUMAN REVIEW). English seeds: use exactly these four, supplied by the owner: "What is something happening around you lately that has made you think differently about people or society?"; "Which subject have you found yourself thinking about more than usual recently?"; "Do you think people's actions are influenced more by their experiences or by their personal values?"; "What is one idea or issue you would genuinely enjoy discussing today?". `roman_ur` seeds stay empty (humans write them).
  - Add `backend/app/chat/opener.py` and `POST /v1/chat/opener` (body: `language`, optional `recent_topics`, optional `seed_index` for deterministic tests). Choose a seed at random when `seed_index` is absent; never a mood question; if the language has no seeds return a response with `opener: null`; never fall back to another language.
  - Tests: English returns a seed; `roman_ur` returns null; the response never matches the mood-question detector; unknown language returns 422.
  - Verification: new tests, full suite, `ruff check`.
  - Requirements: CI6

- [x] 7. Frontend wiring
  - `frontend/src/chat/ChatScreen.tsx`: keep the last 10 turns (role + text), send them with each request, fetch and show the opener on an empty chat (when `opener` is null show nothing), add loading and error states, keep the accessibility attributes.
  - Update `frontend/src/api/types.ts` and `hooks.ts` to match the backend response (`dialogue_act`, `nuances`, `insights`; remove the nonexistent `evidence`); update the MSW handlers and `i18n` strings: replace "How are you feeling?" with a neutral placeholder in `en.json` and `roman_ur.json` (report the roman_ur wording as PENDING HUMAN REVIEW).
  - Tests with Vitest/MSW: opener shown, turns sent in the request body, error state, placeholder text.
  - Verification: `npx vitest run`, `npx eslint --no-cache .`, and `npx tsc -b --noEmit` if available without installs; report raw output.
  - Requirements: CI7

- [ ] 8. Quality checks and scenario harness
  - Create `backend/app/chat/quality.py` with pure functions: `question_count`, `is_mood_question` (uses `dialogue_rules.yaml`), `repetition_overlap`, `language_matches` (use existing `identify`). Create `backend/tools/dialogue_scenarios.py` plus `backend/tools/scenarios/*.yaml` (10 to 20 scripted multi-turn scenarios written as test input, covering: greeting only, a factual question, an opinion with a generalisation, repeated short answers, Roman Urdu input, a topic that repeats). The harness runs each scenario through `respond` with a stub gateway (and with the real gateway only if `OPENROUTER_API_KEY` is set) and prints per-scenario metrics. It must not call the network by default.
  - Tests for the metric functions with hand-checkable inputs; a test that the harness runs offline and reports zero mood questions on the stub run.
  - Verification: new tests, full suite, `ruff check`, and the harness command with its raw output. Do not report any number as a quality result unless it came from this run.
  - Requirements: CI8

## Notes

- If a task needs human content that does not exist (Roman Urdu wording, cue lists), create the file with clearly marked starter entries and report them as PENDING HUMAN REVIEW. Never present them as reviewed.
- Report format per task: files changed, what was implemented, raw check output, anything UNVERIFIED, and the human input needed next.