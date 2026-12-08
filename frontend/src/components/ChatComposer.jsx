import { SendIcon } from "./Icons";

export function ChatComposer({
  value,
  onChange,
  onSend,
  onStop,
  isSubmitting,
  error,
  placeholder,
}) {
  const handleSubmit = (event) => {
    event.preventDefault();
    if (isSubmitting) return;
    onSend();
  };

  const handleKeyDown = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!isSubmitting) {
        onSend();
      }
    }
  };

  return (
    <footer className="composer-footer">
      <form className="composer-shell" onSubmit={handleSubmit} noValidate aria-label="Chat Composer">
        <div className="composer-box">
          <label htmlFor="chat-composer-input" className="sr-only">
            Type your message
          </label>
          <textarea
            id="chat-composer-input"
            rows={1}
            className="composer-textarea"
            maxLength={1000}
            placeholder={placeholder || "Describe your symptoms or ask a question..."}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={handleKeyDown}
            aria-invalid={Boolean(error)}
          />
          {isSubmitting ? (
            <button type="button" className="btn-secondary" onClick={onStop}>
              Stop
            </button>
          ) : (
            <button
              type="submit"
              className="composer-send"
              disabled={!value.trim()}
              aria-label="Send message"
            >
              <SendIcon size={16} />
            </button>
          )}
        </div>
        {error && <p className="field-error">{error}</p>}
        <p className="composer-hint">
          CareRoute provides care navigation, not a medical diagnosis. In an emergency, call 112 or 108.
        </p>
      </form>
    </footer>
  );
}
