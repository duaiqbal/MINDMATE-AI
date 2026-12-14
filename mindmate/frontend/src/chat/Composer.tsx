import { useLayoutEffect, type KeyboardEvent, type RefObject } from "react";
import { useTranslation } from "react-i18next";

export const MAX_CHARS = 4000;
const COUNTER_FROM = 3500;

interface Props {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  disabled: boolean;
  inputRef: RefObject<HTMLTextAreaElement | null>;
}

export function Composer({ value, onChange, onSend, disabled, inputRef }: Props) {
  const { t } = useTranslation();

  // Auto-grow; the CSS max-height (about 6 lines) caps it and then it scrolls.
  useLayoutEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [value, inputRef]);

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (!disabled) onSend();
    }
  };

  const canSend = !disabled && value.trim().length > 0;

  return (
    <form
      className="border-t border-sand pt-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (canSend) onSend();
      }}
    >
      <div className="flex items-end gap-2">
        <label className="sr-only" htmlFor="chat-input">
          {t("chat.inputLabel")}
        </label>
        <textarea
          id="chat-input"
          ref={inputRef}
          rows={1}
          maxLength={MAX_CHARS}
          disabled={disabled}
          className="max-h-36 min-h-11 flex-1 resize-none rounded-xl border border-sand bg-surface px-3 py-2 text-ink placeholder:text-ink-muted focus:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-70"
          placeholder={t("chat.placeholder")}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          aria-describedby={value.length > COUNTER_FROM ? "chat-counter" : undefined}
        />
        <button
          type="submit"
          disabled={!canSend}
          className="min-h-11 rounded-xl bg-primary px-4 py-2 font-medium text-surface focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:opacity-50"
        >
          {t("chat.send")}
        </button>
      </div>
      {value.length > COUNTER_FROM && (
        <p id="chat-counter" className="mt-1 text-right text-xs text-ink-muted">
          {t("chat.counter", { used: value.length, max: MAX_CHARS })}
        </p>
      )}
    </form>
  );
}
