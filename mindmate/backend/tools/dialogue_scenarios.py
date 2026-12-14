"""Scripted multi-turn scenarios run through ``respond`` (CI8).

Usage (from backend/):
    python tools/dialogue_scenarios.py [--real] [--scenario ID] [--json]

Default is STUB mode: offline, no network, even if an API key exists.
``--real`` calls ``app.api.chat.get_gateway()`` and sends scripted test input
to the configured LLM provider (needs an OpenRouter key).

Exit codes: 0 all passed, 1 a scenario failed, 2 no scenario matched
``--scenario``, 3 ``--real`` without a key.

Stub results test the pipeline's rules, not the LLM's conversation quality.
Language match uses a heuristic identifier (accuracy unmeasured).
Message text is printed to the console only in --real mode for failed
scenarios; it is never written to files, and --json holds metrics only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

_BACKEND = Path(__file__).resolve().parent.parent
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.chat import respond  # noqa: E402
from app.chat.quality import (  # noqa: E402
    is_mood_question,
    language_matches,
    question_count,
    repetition_overlap,
)
from app.emotion.classifier import ModelNotAvailable  # noqa: E402

SCENARIO_DIR = Path(__file__).resolve().parent / "scenarios"

_NO_KEY_MSG = (
    "--real needs an OpenRouter key (OPENROUTER_API_KEY in the environment or "
    "backend/.env); none found. Nothing was called."
)

# Fixed stub replies per act and language. Several variants per act so a
# multi-turn run does not trip the repetition check by itself. The roman_ur
# wording is PENDING HUMAN REVIEW (developer-written test input).
_ACT_TEMPLATES: dict[str, dict[str, list[str]]] = {
    "en": {
        "discuss": [
            "That is a fair point and there is more than one way to see it.",
            "Many people would add some context to that, so it is worth a closer look.",
            "There are good arguments on a couple of sides of that topic.",
            "It helps to separate the facts from the opinions around it.",
        ],
        "reflect": [
            "You described that clearly, in your own words.",
            "So the way you put it is the way it stands for you right now.",
            "Thanks for laying that out so plainly.",
            "Your wording there is easy to follow.",
        ],
        "summarize": [
            "So far you have kept coming back to one theme across several messages.",
            "Putting it together, the same subject has come up a few times now.",
            "Looking back over our chat, one topic keeps returning.",
            "In short, this subject has taken up much of the conversation.",
        ],
        "ask_one_question": [
            "Which part of that would you like to look at first?",
            "Is there a detail you would like to go into?",
            "Can you give one example of that?",
            "Where would you like to take this next?",
        ],
        "offer_guidance": [
            "One practical option is to write down the three most important items first.",
            "You could set aside a fixed block of time for the biggest task.",
            "A short list with one small step per day often makes things manageable.",
            "Trying one change at a time makes it easier to see what helps.",
        ],
        "challenge_gently": [
            "Maybe there are a few exceptions to that, even if they are easy to miss.",
            "It could be that the picture is a little more mixed than it first looks.",
            "Perhaps some cases point the other way, though I may be wrong.",
            "Possibly the truth sits somewhere between those two extremes.",
        ],
        "clarify": [
            "Can you say a little more about what you mean by that?",
            "Which words there matter most to you?",
            "Could you explain that in a different way?",
            "Is that about the topic itself or something near it?",
        ],
    },
    "roman_ur": {
        "discuss": [
            "Yeh ek acha nukta hai aur ise kai tarah se dekha ja sakta hai.",
            "Is baat ke kuch aur pehlu bhi ho sakte hain jin par ghaur karna theek rahega.",
            "Is mauzu par dono taraf ki dalilein mojood hain.",
            "Haqeeqat aur raaye ko alag karna madadgaar hota hai.",
        ],
        "reflect": [
            "Aap ne apni baat saaf alfaaz mein kahi.",
            "Yani aap ke nazdeek abhi yehi soorat hai.",
            "Shukriya ke aap ne itni wazahat se bataya.",
            "Aap ke alfaaz samajhne mein aasaan hain.",
        ],
        "summarize": [
            "Ab tak aap ek hi mauzu par baar baar wapas aaye hain.",
            "Sab ko jorein to yehi baat kayi dafa saamne aayi hai.",
            "Humari guftagu mein ek mauzu bar bar lauta hai.",
            "Mukhtasar yeh ke yeh mauzu zyada tar baat cheet par chhaya raha.",
        ],
        "ask_one_question": [
            "Is mein se aap pehle kis hisse par baat karna chahenge?",
            "Kya koi tafseel hai jis par aap baat karna chahte hain?",
            "Kya aap is ki ek misaal de sakte hain?",
            "Aap baat ko aage kahan le jana chahenge?",
        ],
        "offer_guidance": [
            "Ek amali tareeqa yeh hai ke sab se zaroori teen cheezein pehle likh lein.",
            "Aap sab se bare kaam ke liye waqt ka ek hissa muqarrar kar sakte hain.",
            "Ek chhoti fehrist jis mein rozana ek chhota qadam ho, kaam aasaan kar deti hai.",
            "Ek waqt mein ek tabdeeli aazmane se pata chalta hai ke kya madad karta hai.",
        ],
        "challenge_gently": [
            "Shayad is ke kuch istesnaat bhi hon, chahe woh nazar na aayein.",
            "Ho sakta hai tasveer pehli nazar se zyada mili juli ho.",
            "Mumkin hai kuch soorten ulti taraf bhi ishara karti hon, magar main ghalat bhi ho sakta hoon.",
            "Shayad sachai in dono intihaon ke beech kahin ho.",
        ],
        "clarify": [
            "Kya aap thora wazahat se bata sakte hain ke is se kya muraad hai?",
            "In mein se kaun se alfaaz aap ke liye ahem hain?",
            "Kya aap isse kisi aur tareeqe se samjha sakte hain?",
            "Kya yeh mauzu ke baare mein hai ya us ke qareeb kisi cheez ke?",
        ],
    },
}

_MOOD_DRAFT = {"en": "How are you feeling today?", "roman_ur": "Aap kaise hain?"}
_REPEAT_DRAFT = {
    "en": "That sounds like a lot to think about.",
    "roman_ur": "Yeh to kaafi sochne wali baat lagti hai.",
}


class StubGateway:
    """Offline stand-in for LlmGateway. Records every draft it returns."""

    model_name = "stub"
    last_model_used = "stub"

    def __init__(self, mode: str, language: str) -> None:
        if mode not in {"act_echo", "mood_question", "repeat"}:
            raise ValueError(f"unknown stub mode: {mode}")
        self.mode = mode
        self.language = language if language in _MOOD_DRAFT else "en"
        self.drafts: list[str] = []
        self._calls: dict[str, int] = {}

    def complete(self, prompt: str) -> str:
        lang = self.language
        if self.mode == "mood_question":
            out = _MOOD_DRAFT[lang]
        elif self.mode == "repeat":
            out = _REPEAT_DRAFT[lang]
        else:
            m = re.search(r"Dialogue act: (\w+)", prompt)
            act = m.group(1) if m else "discuss"
            variants = _ACT_TEMPLATES[lang].get(act) or _ACT_TEMPLATES[lang]["discuss"]
            n = self._calls.get(act, 0)
            self._calls[act] = n + 1
            out = variants[n % len(variants)]
        self.drafts.append(out)
        return out


class _NoModelClassifier:
    """Keeps runs deterministic: behaves like a missing emotion model."""

    def predict(self, text: str, language: str = "en"):
        raise ModelNotAvailable("scenario harness runs without an emotion model")


def load_scenarios(directory: Path | None = None) -> list[dict]:
    scenarios: list[dict] = []
    for path in sorted((directory or SCENARIO_DIR).glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        scenarios.extend(doc)
    return scenarios


def _check(metrics: dict, expect: dict, real: bool) -> list[str]:
    fails: list[str] = []
    if metrics["max_questions"] > expect.get("max_questions_per_reply", 10**6):
        fails.append(
            f"max_questions {metrics['max_questions']} > "
            f"{expect['max_questions_per_reply']}"
        )
    if "mood_questions" in expect and metrics["mood_questions_final"] > expect["mood_questions"]:
        fails.append(
            f"mood_questions_final {metrics['mood_questions_final']} > {expect['mood_questions']}"
        )
    for act in expect.get("acts_include", []):
        if act not in metrics["acts"]:
            fails.append(f"act {act} never chosen")
    if "min_regenerations" in expect and metrics["regenerations"] < expect["min_regenerations"]:
        fails.append(f"regenerations {metrics['regenerations']} < {expect['min_regenerations']}")
    if "min_fallbacks" in expect and metrics["fallbacks"] < expect["min_fallbacks"]:
        fails.append(f"fallbacks {metrics['fallbacks']} < {expect['min_fallbacks']}")
    if (
        not real
        and "min_stub_mood_drafts" in expect
        and metrics["stub_drafts_with_mood_questions"] < expect["min_stub_mood_drafts"]
    ):
        fails.append(
            f"stub_drafts_with_mood_questions {metrics['stub_drafts_with_mood_questions']} "
            f"< {expect['min_stub_mood_drafts']}"
        )
    return fails


def run_scenario(scenario: dict, *, real_gateway=None) -> dict:
    """Run one scenario; ``real_gateway`` set means real mode."""
    lang = scenario["language"]
    real = real_gateway is not None
    stub = None if real else StubGateway(scenario.get("stub", {}).get("mode", "act_echo"), lang)
    gateway = real_gateway if real else stub

    recent_turns: list[tuple[str, str]] = []
    recent_acts: list[str] = []
    acts: list[str] = []
    replies: list[str] = []
    qcounts: list[int] = []
    overlaps: list[float] = []
    matches: list[bool] = []
    fallbacks = regens = 0

    for text in scenario["turns"]:
        res = respond(
            text,
            gateway=gateway,
            classifier=_NoModelClassifier(),
            recent_turns=list(recent_turns),
            recent_acts=list(recent_acts),
        )
        previous = [r for r in replies]
        overlaps.append(repetition_overlap(res.reply, previous))
        replies.append(res.reply)
        qcounts.append(question_count(res.reply, lang))
        matches.append(language_matches(res.reply, lang))
        fallbacks += int(res.used_fallback)
        regens += int(bool(res.provenance.get("regenerated")))
        acts.append(res.dialogue_act or "none")
        recent_turns += [("user", text), ("assistant", res.reply)]
        if res.dialogue_act:
            recent_acts.append(res.dialogue_act)

    metrics = {
        "id": scenario["id"],
        "language": lang,
        "turns": len(scenario["turns"]),
        "acts": acts,
        "questions_per_reply": qcounts,
        "max_questions": max(qcounts, default=0),
        "stub_drafts_with_mood_questions": (
            None if real else sum(is_mood_question(d, lang) for d in stub.drafts)
        ),
        "mood_questions_final": sum(is_mood_question(r, lang) for r in replies),
        "max_repetition_overlap": round(max(overlaps, default=0.0), 3),
        "language_match_rate": round(sum(matches) / len(matches), 3) if matches else 0.0,
        "fallbacks": fallbacks,
        "regenerations": regens,
        "mode": "real" if real else "stub",
    }
    metrics["failures"] = _check(metrics, scenario.get("expect", {}), real)
    metrics["passed"] = not metrics["failures"]
    if real:  # console-only transcript, stripped from --json
        metrics["_transcript"] = list(zip(scenario["turns"], replies, strict=True))
    return metrics


def run_scenarios(scenarios: list[dict], *, real_gateway=None) -> list[dict]:
    """Run scenarios in stub mode (default) or with ``real_gateway``."""
    return [run_scenario(s, real_gateway=real_gateway) for s in scenarios]


def _print_report(results: list[dict], real: bool) -> None:
    print("Stub results test the pipeline's rules, not the LLM's conversation quality.")
    print("Language match uses a heuristic identifier (accuracy unmeasured).")
    print(f"Mode: {'REAL (LLM calls made)' if real else 'STUB (offline)'}\n")
    for m in results:
        print(f"== {m['id']}  [{m['language']}]  turns={m['turns']}  {'PASS' if m['passed'] else 'FAIL'}")
        print(f"   acts: {', '.join(m['acts'])}")
        print(f"   questions per reply: {m['questions_per_reply']} (max {m['max_questions']})")
        drafts = "n/a" if m["stub_drafts_with_mood_questions"] is None else m["stub_drafts_with_mood_questions"]
        print(f"   stub drafts with mood questions: {drafts}")
        print(f"   final replies with mood questions: {m['mood_questions_final']}")
        print(f"   max repetition overlap: {m['max_repetition_overlap']}")
        print(f"   language match rate: {m['language_match_rate']}")
        print(f"   fallbacks: {m['fallbacks']}  regenerations: {m['regenerations']}")
        for reason in m["failures"]:
            print(f"   FAILED: {reason}")
        if real and not m["passed"]:
            for i, (user, reply) in enumerate(m["_transcript"], 1):
                print(f"   turn {i} user:  {user}")
                print(f"   turn {i} reply: {reply}")
    print("\nSummary")
    print(f"{'id':<28}{'lang':<10}{'maxQ':>5}{'mood':>6}{'overlap':>9}{'fb':>4}{'regen':>6}  result")
    for m in results:
        print(
            f"{m['id']:<28}{m['language']:<10}{m['max_questions']:>5}{m['mood_questions_final']:>6}"
            f"{m['max_repetition_overlap']:>9}{m['fallbacks']:>4}{m['regenerations']:>6}  "
            f"{'PASS' if m['passed'] else 'FAIL'}"
        )
    passed = sum(m["passed"] for m in results)
    print(f"\n{passed}/{len(results)} scenarios passed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run scripted dialogue scenarios.")
    parser.add_argument("--real", action="store_true", help="use the real LLM gateway")
    parser.add_argument("--scenario", help="run only this scenario id")
    parser.add_argument("--json", action="store_true", help="print metrics as JSON")
    args = parser.parse_args(argv)

    scenarios = load_scenarios()
    if args.scenario:
        scenarios = [s for s in scenarios if s["id"] == args.scenario]
        if not scenarios:
            print(f"no scenario with id {args.scenario!r}", file=sys.stderr)
            return 2

    gateway = None
    if args.real:
        import app.api.chat as api_chat

        gateway = api_chat.get_gateway()
        if gateway is None:
            print(_NO_KEY_MSG, file=sys.stderr)
            return 3

    results = run_scenarios(scenarios, real_gateway=gateway)
    if args.json:
        clean = [{k: v for k, v in m.items() if not k.startswith("_")} for m in results]
        print(json.dumps(clean, indent=2))
    else:
        _print_report(results, args.real)
    return 0 if all(m["passed"] for m in results) else 1


if __name__ == "__main__":
    sys.exit(main())
