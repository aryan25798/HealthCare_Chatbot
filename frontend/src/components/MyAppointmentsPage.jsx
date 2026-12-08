import { useCallback, useEffect, useState } from "react";
import {
  cancelAppointment,
  fetchMyAppointments,
  fetchRescheduleSlots,
  rescheduleAppointment,
} from "../services/api";

export function MyAppointmentsPage({ sessionToken, patientId, isOnline }) {
  const [appointments, setAppointments] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyId, setBusyId] = useState(null);

  const [rescheduleTargetId, setRescheduleTargetId] = useState(null);
  const [openSlots, setOpenSlots] = useState([]);
  const [selectedNewSlot, setSelectedNewSlot] = useState("");
  const [loadingSlots, setLoadingSlots] = useState(false);

  const loadAppointments = useCallback(async () => {
    if (!sessionToken) {
      setAppointments([]);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const rows = await fetchMyAppointments(sessionToken);
      setAppointments(Array.isArray(rows) ? rows : []);
    } catch (err) {
      setError(err.message || "Unable to load appointments.");
    } finally {
      setLoading(false);
    }
  }, [sessionToken]);

  useEffect(() => {
    loadAppointments();
  }, [loadAppointments]);

  const handleStartReschedule = async (appt) => {
    setError("");
    setNotice("");
    setRescheduleTargetId(appt.id);
    setOpenSlots([]);
    setSelectedNewSlot("");
    setLoadingSlots(true);
    try {
      const data = await fetchRescheduleSlots(appt.id, sessionToken);
      const slots = (data.available_slots || []).filter((s) => s !== appt.slot);
      setOpenSlots(slots);
      setSelectedNewSlot(slots[0] || "");
    } catch (err) {
      setError(err.message || "Unable to load open slots.");
      setRescheduleTargetId(null);
    } finally {
      setLoadingSlots(false);
    }
  };

  const handleConfirmReschedule = async (apptId) => {
    if (!selectedNewSlot) return;
    setBusyId(apptId);
    setError("");
    setNotice("");
    try {
      const res = await rescheduleAppointment(apptId, selectedNewSlot, sessionToken);
      if (!res.booked) {
        setError(res.message || "Unable to reschedule appointment.");
      } else {
        setNotice(res.message);
        setRescheduleTargetId(null);
        await loadAppointments();
      }
    } catch (err) {
      setError(err.message || "Reschedule failed.");
    } finally {
      setBusyId(null);
    }
  };

  const handleCancel = async (appt) => {
    setBusyId(appt.id);
    setError("");
    setNotice("");
    try {
      const res = await cancelAppointment(appt.id, sessionToken);
      setNotice(res.message || "Appointment cancelled.");
      if (rescheduleTargetId === appt.id) {
        setRescheduleTargetId(null);
      }
      await loadAppointments();
    } catch (err) {
      setError(err.message || "Cancellation failed.");
    } finally {
      setBusyId(null);
    }
  };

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

      {notice && (
        <div className="alert-box alert-success" role="status" style={{ marginBottom: "0.85rem" }}>
          {notice}
        </div>
      )}

      {error && (
        <div className="alert-box alert-error" role="alert" style={{ marginBottom: "0.85rem" }}>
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
          {appointments.map((appt) => {
            const isEditing = rescheduleTargetId === appt.id;
            const isBusy = busyId === appt.id;
            return (
              <article key={appt.id} className="sheet-section">
                <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
                  <strong>{appt.doctor_name}</strong>
                  <span className="badge badge-neutral">{appt.slot}</span>
                </div>
                <p style={{ margin: "0.25rem 0 0.65rem", fontSize: "0.84rem", color: "var(--text-secondary)" }}>
                  {appt.doctor_type} · Booked {new Date(appt.created_at).toLocaleString()}
                </p>

                <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={isBusy || !isOnline}
                    onClick={() => handleStartReschedule(appt)}
                  >
                    Reschedule
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={isBusy || !isOnline}
                    onClick={() => handleCancel(appt)}
                  >
                    {isBusy ? "Updating..." : "Cancel Appointment"}
                  </button>
                </div>

                {isEditing && (
                  <div style={{ marginTop: "0.75rem", paddingTop: "0.75rem", borderTop: "1px solid var(--border-subtle)" }}>
                    {loadingSlots ? (
                      <p style={{ margin: 0, fontSize: "0.84rem", color: "var(--text-muted)" }}>Loading open slots...</p>
                    ) : openSlots.length === 0 ? (
                      <p style={{ margin: 0, fontSize: "0.84rem", color: "var(--text-muted)" }}>
                        No other open slots are currently available for {appt.doctor_name}.
                      </p>
                    ) : (
                      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", alignItems: "center" }}>
                        <select
                          aria-label="Select new slot"
                          className="field-input"
                          style={{ maxWidth: "180px" }}
                          value={selectedNewSlot}
                          onChange={(e) => setSelectedNewSlot(e.target.value)}
                        >
                          {openSlots.map((s) => (
                            <option key={s} value={s}>{s}</option>
                          ))}
                        </select>
                        <button
                          type="button"
                          className="btn-primary"
                          disabled={isBusy || !selectedNewSlot}
                          onClick={() => handleConfirmReschedule(appt.id)}
                        >
                          Save New Slot
                        </button>
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => setRescheduleTargetId(null)}
                        >
                          Close
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
