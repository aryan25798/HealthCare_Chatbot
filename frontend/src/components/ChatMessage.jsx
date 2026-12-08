function renderInlineBold(line) {
  const parts = line.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    return <span key={idx}>{part}</span>;
  });
}

function renderFormattedText(text) {
  const lines = String(text || "").split("\n");
  return lines.map((line, index) => (
    <div key={index} style={{ minHeight: line.trim() ? "auto" : "0.5rem" }}>
      {renderInlineBold(line)}
    </div>
  ));
}

export function ChatMessage({ sender, text, timestamp }) {
  const isPatient = sender === "patient";
  return (
    <div className={`msg-group ${isPatient ? "patient" : "assistant"}`}>
      {isPatient ? (
        <div className="msg-patient-bubble">{text}</div>
      ) : (
        <div className="msg-assistant-prose">{renderFormattedText(text)}</div>
      )}
      {timestamp && <div className="msg-meta">{timestamp}</div>}
    </div>
  );
}

export function MessageTypingIndicator() {
  return (
    <div className="msg-group assistant" role="status" aria-live="polite">
      <div className="typing-dots" aria-label="CareRoute is responding">
        <span />
        <span />
        <span />
      </div>
    </div>
  );
}
