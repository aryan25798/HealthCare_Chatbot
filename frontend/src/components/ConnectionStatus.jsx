export function ConnectionStatus({ isOnline }) {
  return (
    <span
      className={`conn-indicator ${isOnline ? "online" : "offline"}`}
      role="status"
      aria-label={isOnline ? "Connection status: Online" : "Connection status: Offline"}
    >
      <span className="conn-dot" aria-hidden="true" />
      <span>{isOnline ? "Online" : "Offline"}</span>
    </span>
  );
}
