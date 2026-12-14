import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { ChatRole } from "../api/types";

interface Props {
  role: ChatRole;
  children: ReactNode;
}

/** One chat message. The sender is announced to screen readers only. */
export function MessageBubble({ role, children }: Props) {
  const { t } = useTranslation();
  const mine = role === "user";
  return (
    <li className={`flex ${mine ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[85%] whitespace-pre-wrap break-words rounded-2xl px-4 py-2 leading-relaxed ${
          mine
            ? "rounded-br-sm bg-primary text-surface"
            : "rounded-bl-sm border border-sand bg-surface text-ink"
        }`}
      >
        <span className="sr-only">
          {mine ? t("chat.you") : t("chat.mindmate")}:{" "}
        </span>
        {children}
      </div>
    </li>
  );
}
