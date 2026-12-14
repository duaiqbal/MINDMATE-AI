import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useOpener, useSendChat } from "../api/hooks";
import type { HistoryTurnOut, UiLanguage } from "../api/types";
import { Composer, MAX_CHARS } from "./Composer";
import { MessageBubble } from "./MessageBubble";

const HISTORY_TURNS = 10;

interface Turn {
  id: number;
  role: "user" | "assistant";
  text: string;
  act: string | null;
}

interface Failed {
  message: string;
  history: HistoryTurnOut[];
}

function toHistory(turns: Turn[]): HistoryTurnOut[] {
  return turns.slice(-HISTORY_TURNS).map((t) => {
    const text = t.text.slice(0, MAX_CHARS);
    return t.role === "assistant"
      ? { text, role: "assistant", act: t.act }
      : { text, role: "user" };
  });
}

function prefersReducedMotion(): boolean {
  return (
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

export function ChatScreen() {
  const { t, i18n } = useTranslation();
  const language: UiLanguage = i18n.language === "roman_ur" ? "roman_ur" : "en";

  const [turns, setTurns] = useState<Turn[]>([]);
  // Opener text kept once the conversation starts, so a later language switch
  // does not change the first message.
  const [frozenOpener, setFrozenOpener] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [failed, setFailed] = useState<Failed | null>(null);
  const nextId = useRef(1);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const logRef = useRef<HTMLDivElement | null>(null);

  const send = useSendChat();
  const started = turns.length > 0;
  const opener = useOpener(language, !started);
  const openerText = started ? frozenOpener : (opener.data?.opener ?? null);
  const showEmptyState = !started && (opener.isError || (opener.isSuccess && !openerText));

  // The opener is an assistant turn (no act) at the head of the history.
  const openerTurn: Turn[] = openerText
    ? [{ id: 0, role: "assistant", text: openerText, act: null }]
    : [];

  const submit = (message: string, history: HistoryTurnOut[]) => {
    setFailed(null);
    send.mutate(
      { message, history },
      {
        onSuccess: (reply) =>
          setTurns((l) => [
            ...l,
            {
              id: nextId.current++,
              role: "assistant",
              text: reply.reply,
              act: reply.dialogue_act ?? null,
            },
          ]),
        onError: () => setFailed({ message, history }),
      },
    );
  };

  const onSend = () => {
    const message = text.trim().slice(0, MAX_CHARS);
    if (!message || send.isPending) return;
    const history = toHistory([...openerTurn, ...turns]);
    if (!started) setFrozenOpener(openerText);
    setTurns((l) => [
      ...l,
      { id: nextId.current++, role: "user", text: message, act: null },
    ]);
    setText("");
    submit(message, history);
  };

  const onRetry = () => {
    if (failed && !send.isPending) submit(failed.message, failed.history);
  };

  // Follow the newest message.
  useEffect(() => {
    const el = logRef.current;
    if (!el) return;
    if (!prefersReducedMotion() && typeof el.scrollTo === "function") {
      el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    } else {
      el.scrollTop = el.scrollHeight;
    }
  }, [turns, openerText, send.isPending, failed]);

  // Return focus to the composer once a reply (or error) arrives.
  const wasPending = useRef(false);
  useEffect(() => {
    if (wasPending.current && !send.isPending) inputRef.current?.focus();
    wasPending.current = send.isPending;
  }, [send.isPending]);

  return (
    <section className="mx-auto flex h-[calc(100dvh-9rem)] min-h-96 max-w-2xl flex-col">
      <h2 className="text-xl font-semibold text-ink">{t("chat.title")}</h2>
      <p className="mb-3 text-sm text-ink-muted">{t("chat.disclaimer")}</p>

      <div
        ref={logRef}
        role="log"
        aria-live="polite"
        aria-label={t("chat.log")}
        className="min-h-0 flex-1 overflow-y-auto pb-3"
      >
        <ul className="space-y-3">
          {showEmptyState && (
            <li className="px-2 py-6 text-center text-ink-muted">{t("chat.empty")}</li>
          )}
          {openerText && <MessageBubble role="assistant">{openerText}</MessageBubble>}
          {turns.map((m) => (
            <MessageBubble key={m.id} role={m.role}>
              {m.text}
            </MessageBubble>
          ))}
          {send.isPending && (
            <li className="flex justify-start">
              <div
                role="status"
                className="rounded-2xl rounded-bl-sm border border-sand bg-surface px-4 py-2 text-ink-muted"
              >
                {t("chat.thinking")}
              </div>
            </li>
          )}
          {failed && !send.isPending && (
            <li className="flex justify-start">
              <div
                role="alert"
                className="max-w-[85%] rounded-2xl rounded-bl-sm border border-accent bg-surface px-4 py-2 text-accent"
              >
                <p>
                  <span aria-hidden="true" className="font-bold">
                    ! 
                  </span>
                  {t("chat.error")}
                </p>
                <button
                  type="button"
                  onClick={onRetry}
                  className="mt-2 rounded-lg border border-accent px-3 py-1 text-sm font-medium text-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2"
                >
                  {t("chat.retry")}
                </button>
              </div>
            </li>
          )}
        </ul>
      </div>

      <Composer
        value={text}
        onChange={setText}
        onSend={onSend}
        disabled={send.isPending}
        inputRef={inputRef}
      />
    </section>
  );
}
