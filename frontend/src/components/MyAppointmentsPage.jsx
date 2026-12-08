import { useEffect, useState } from "react";
import { fetchMyAppointments } from "../services/api";

export function MyAppointmentsPage({ sessionToken, patientId, isOnline }) {
  const [appointments, setAppointments] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    if (!sessionToken) {
      setAppointments([]);
      return;
    }
    setLoading(true);
    setError("");
    fetchMyAppointments(sessionToken)
      .then((rows) => {
        if (!cancelled) setAppointments(Array.isArray(rows) ? rows : []);
      })
      .catch((err) => {
        if (!cancelled) setError(err.message || "Unable to load appointments.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [sessionToken]);

  return (
    <section className="page-container" aria-label="My Appointments">
      <h2 style={{ margin: "0 0 0.25rem", fontSize: "1.2rem" }}>My Appointments</h2>
      <p style={{ margin: "0 0 1rem", fontSize: "0.86rem", color: "var(--text-secondary)" }}>
        Confirmed appointments for your current session ({patientId}).
      </p>

      {!isOnline && (
        <div className="alert-box alert-info" style={{ marginBottom: "0.85rem" }}>
          Offline mode: remote hospital synchronization is unavailable.
        </div>
      )}

      {error && (
        <div className="alert-box alert-error" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <p style={{ color: "var(--text-muted)" }}>Loading your appointments...</p>
      ) : appointments.length === 0 ? (
        <p style={{ color: "var(--text-muted)" }}>
          No appointments booked yet in this session.
        </p>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          {appointments.map((appt) => (
            <article key={appt.id} className="sheet-section">
              <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", flexWrap: "wrap" }}>
                <strong>{appt.doctor_name}</strong>
                <span className="badge badge-neutral">{appt.slot}</span>
              </div>
              <p style={{ margin: "0.25rem 0 0", fontSize: "0.84rem", color: "var(--text-secondary)" }}>
                {appt.doctor_type} · Booked {new Date(appt.created_at).toLocaleString()}
              </p>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
