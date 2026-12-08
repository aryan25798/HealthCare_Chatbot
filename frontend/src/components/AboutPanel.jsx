export function AboutPanel() {
  return (
    <section className="page-container" aria-label="Help and Hospital Information">
      <h2 style={{ margin: "0 0 0.5rem", fontSize: "1.2rem" }}>Help &amp; Hospital Information</h2>
      <p style={{ color: "var(--text-secondary)", marginTop: 0 }}>
        CareRoute helps patients describe symptoms, understand urgency, and connect with an
        appropriate General Physician or Specialist.
      </p>

      <div className="sheet-section" style={{ marginTop: "1rem" }}>
        <h3 style={{ fontSize: "0.95rem", margin: "0 0 0.35rem" }}>OPD &amp; Emergency Hours</h3>
        <p style={{ margin: 0, fontSize: "0.88rem", color: "var(--text-secondary)" }}>
          Outpatient Departments: Monday – Saturday, 08:30 AM – 06:00 PM
          <br />
          Emergency Department: Open 24/7 (Call <strong>112</strong> or Ambulance <strong>108</strong>)
        </p>
      </div>

      <div className="sheet-section" style={{ marginTop: "1rem" }}>
        <h3 style={{ fontSize: "0.95rem", margin: "0 0 0.35rem" }}>Privacy &amp; Safety</h3>
        <ul style={{ margin: 0, paddingLeft: "1.15rem", fontSize: "0.88rem", color: "var(--text-secondary)" }}>
          <li>Emergency warning signs are screened immediately before AI processing.</li>
          <li>Conversations are isolated to your active patient session.</li>
          <li>This assistant provides care navigation, not a medical diagnosis.</li>
        </ul>
      </div>
    </section>
  );
}
