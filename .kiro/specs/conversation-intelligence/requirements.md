# Conversation Intelligence (Phase 0 and Phase A) - Requirements

Source of truth: `mindmate/docs/MINDMATE_MASTER_PLAN.md` (sections 5, 12). This spec covers only Phase 0 (green baseline) and Phase A (Conversational Intelligence v1). Later phases get their own spec when they start.

## Hard rules (inherited, non-negotiable)
- Never diagnose; never give medication or treatment advice; never state an unstated cause; insights are hedged questions with evidence the user can reject.
- `backend/app/safety` never imports `backend/app/llm` (AST test stays green). The crisis path never calls the LLM.
- Do not author crisis phrases or helplines. Do not invent datasets, metrics or results.
- No new dependency without a one-line reason in `docs/decisions/`. Pin versions.
- Never log message text. Do not commit or push; the owner verifies each phase first.
- Human-authored content (opener seeds, cue lists, Roman Urdu wording) is marked "PENDING HUMAN REVIEW" in the file; code provides loaders, schemas and tests.

## Requirements
- **CI0 Green baseline.** `pytest` and `ruff check` pass on the working tree. The existing per-language classifier and orchestrator edits are kept, not reverted.
- **CI1 Dialogue state.** A typed, deterministic state is derived from recent turns (user and assistant): turn count, topics discussed with consecutive-turn counts, questions the assistant already asked, whether the last assistant turn asked a question, whether a mood question was asked recently.
- **CI2 Dialogue acts.** A YAML first-match decision table selects one act per turn from: `discuss`, `reflect`, `summarize`, `ask_one_question`, `offer_guidance`, `challenge_gently`, `clarify`. Missing emotion model must NOT cause mood questions: with no emotion, the act comes from the conversation, not from emotion.
- **CI3 Prompt and persona.** The prompt includes recent turns as delimited untrusted data, the chosen act, and no mandatory follow-up question. At most one question per reply. Pattern wording appears only when an insight exists; nuances are labelled "possible feelings (unconfirmed)", not evidence. Hard rules unchanged.
- **CI4 Anti-repetition.** A draft that repeats an earlier assistant question or overlaps strongly with an earlier assistant turn is regenerated once, then replaced by a neutral non-mood fallback.
- **CI5 API contract.** `/v1/chat` accepts recent turns with a role (`user` or `assistant`), keeps backward compatibility with existing requests, validates sizes, treats history as untrusted, and returns the chosen `dialogue_act`.
- **CI6 Opener.** An endpoint returns an assistant-initiated opening drawn from human-authored seeds per language; never a mood question; no seeds for a language means no opener; never switches the user's language.
- **CI7 Frontend.** The chat sends recent turns, shows the opener on an empty chat, no longer prompts "How are you feeling?", and its types match the backend response.
- **CI8 Quality checks.** Pure functions measure question count, mood-question rate, repetition overlap and language match for a reply; a scenario harness runs them against a stub LLM (and a real gateway only if a key is configured). No invented scores.