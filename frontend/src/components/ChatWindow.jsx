import { ResultCard } from "./ResultCard";

export function ChatWindow({
  messages,
  isLoading,
  error,
  onConfirmBooking,
  isBooking,
}) {
  return (
    <section className="card chat-panel" aria-label="Healthcare Conversation">
      <div className="chat-stack">
        {messages.length === 0 && !isLoading && !error && (
          <div className="chat-empty">
            <h2 className="card-title" style={{ marginBottom: "0.4rem" }}>
              How can I help you today?
            </h2>
            <p style={{ margin: 0 }}>
              Describe your symptoms below to get a doctor recommendation and next steps.
            </p>
          </div>
        )}

        {messages.map((entry) => (
          <div key={entry.id} className="chat-stack">
            <div className="chat-bubble patient">
              <div className="chat-bubble-meta">You</div>
              <div>{entry.request.problem}</div>
            </div>

            {entry.response && (
              <ResultCard
                result={entry.response}
                onConfirmBooking={() => onConfirmBooking(entry.id)}
                isBooking={isBooking}
              />
            )}
          </div>
        ))}

        {isLoading && (
          <div className="chat-bubble" role="status" aria-live="polite">
            Analyzing your symptoms and finding the right care...
          </div>
        )}

        {error && (
          <div className="alert-box alert-error" role="alert">
            <strong>Unable to complete request:</strong> {error}. Your message has been preserved.
          </div>
        )}
      </div>
    </section>
  );
}
