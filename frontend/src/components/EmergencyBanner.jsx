export function EmergencyBanner({ procedure = [] }) {
  return (
    <section
      className="emergency-banner"
      role="alert"
      aria-live="assertive"
      data-testid="emergency-banner"
    >
      <h3 className="emergency-title">EMERGENCY PRIORITY — IMMEDIATE ACTION REQUIRED</h3>
      <p style={{ margin: "0 0 0.5rem" }}>
        Potential life-threatening symptoms detected. Do not wait for an outpatient appointment.
      </p>
      <div className="emergency-actions">
        <span className="emergency-pill">Call 112 Immediately</span>
        <span className="emergency-pill">Ambulance: 108</span>
        <span className="emergency-pill">Do not travel alone</span>
      </div>
      {procedure.length > 0 && (
        <ul className="procedure-list" style={{ marginBottom: 0 }}>
          {procedure.map((step, index) => (
            <li key={index}>{step}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
