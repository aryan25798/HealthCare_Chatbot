import { useEffect, useState } from "react";
import { AlertTriangleIcon, CloseIcon } from "./Icons";

export function TriageResult({
  result,
  onConfirmBooking,
  isBooking,
  onViewAppointments,
  onCloseDrawer,
}) {
  const [explicitChecked, setExplicitChecked] = useState(false);
  const [selectedSlot, setSelectedSlot] = useState("");

  const availableSlots = result?.doctor?.available_slots || [];

  useEffect(() => {
    if (availableSlots.length > 0 && !availableSlots.includes(selectedSlot)) {
      setSelectedSlot(availableSlots[0]);
    } else if (availableSlots.length === 0) {
      setSelectedSlot("");
    }
  }, [availableSlots, selectedSlot]);

  if (!result) return null;

  const isEmergency = result.type === "EMERGENCY";
  const emergencyNum = result.emergency_contacts?.emergency || "112";
  const ambulanceNum = result.emergency_contacts?.ambulance || "108";
  const procedure = result.procedure || [];

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <div className="sheet-header">
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <strong style={{ fontSize: "0.95rem" }}>Care Summary</strong>
          <span className={`badge badge-priority-${result.priority || "NORMAL"}`}>
            {result.priority || "NORMAL"}
          </span>
        </div>
        {onCloseDrawer && (
          <button
            type="button"
            className="icon-btn"
            onClick={onCloseDrawer}
            aria-label="Close care summary"
          >
            <CloseIcon size={18} />
          </button>
        )}
      </div>

      <div className="sheet-body">
        {isEmergency && (
          <div className="sheet-section">
            <div className="alert-box alert-error" role="alert" data-testid="emergency-banner">
              <div style={{ display: "flex", alignItems: "center", gap: "0.45rem", fontWeight: 700, marginBottom: "0.35rem" }}>
                <AlertTriangleIcon size={18} />
                <span>Emergency Priority</span>
              </div>
              <p style={{ margin: 0 }}>
                Call {emergencyNum} or Ambulance {ambulanceNum} immediately. Do not travel alone.
              </p>
            </div>
          </div>
        )}

        {result.doctor && (
          <div className="sheet-section">
            <div style={{ fontSize: "0.75rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600 }}>
              Recommended Doctor
            </div>
            <h3 style={{ margin: "0.2rem 0 0.15rem", fontSize: "1.02rem" }}>
              {result.doctor.name}
            </h3>
            <div style={{ fontSize: "0.84rem", fontWeight: 600, color: "var(--accent)", textTransform: "capitalize" }}>
              {result.doctor.qualification_or_specialty}
            </div>
            <p style={{ margin: "0.35rem 0 0", fontSize: "0.85rem", color: "var(--text-secondary)" }}>
              {result.doctor.description}
            </p>
          </div>
        )}

        {procedure.length > 0 && (
          <div className="sheet-section">
            <div style={{ fontSize: "0.75rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600, marginBottom: "0.45rem" }}>
              Next Steps
            </div>
            <ul style={{ margin: 0, paddingLeft: "1.1rem", fontSize: "0.86rem", color: "var(--text-primary)" }}>
              {procedure.map((step, index) => (
                <li key={index} style={{ marginBottom: "0.3rem" }}>
                  {step}
                </li>
              ))}
            </ul>
          </div>
        )}

        {result.doctor && (
          <div className="sheet-section">
            {result.appointment?.booked ? (
              <div className="alert-box alert-success" role="status">
                <strong>Appointment Confirmed:</strong> {result.appointment.message}
              </div>
            ) : availableSlots.length > 0 ? (
              <>
                <div style={{ fontSize: "0.75rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600 }}>
                  Available Slots
                </div>
                <div className="slots-grid" role="radiogroup" aria-label="Available appointment slots">
                  {availableSlots.map((slot) => (
                    <button
                      key={slot}
                      type="button"
                      role="radio"
                      aria-checked={selectedSlot === slot}
                      className={`slot-chip ${selectedSlot === slot ? "selected" : ""}`}
                      onClick={() => setSelectedSlot(slot)}
                      disabled={isBooking}
                    >
                      {slot}
                    </button>
                  ))}
                </div>

                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={explicitChecked}
                    onChange={(e) => setExplicitChecked(e.target.checked)}
                    disabled={isBooking}
                  />
                  <span>
                    I explicitly confirm booking{" "}
                    {selectedSlot ? <strong>{selectedSlot}</strong> : "the selected slot"} with{" "}
                    <strong>{result.doctor.name}</strong>.
                  </span>
                </label>

                <button
                  type="button"
                  className="btn-primary"
                  style={{ width: "100%" }}
                  onClick={() => onConfirmBooking(selectedSlot)}
                  disabled={!explicitChecked || !selectedSlot || isBooking}
                >
                  {isBooking ? "Booking Appointment..." : "Confirm Appointment"}
                </button>

                {result.appointment && !result.appointment.booked && (
                  <div className="alert-box alert-error" role="alert" style={{ marginTop: "0.6rem" }}>
                    {result.appointment.message}
                  </div>
                )}
              </>
            ) : (
              <div className="alert-box alert-info" role="status">
                No unbooked slots remain for this doctor.
              </div>
            )}
          </div>
        )}

        <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
          <p style={{ margin: 0, fontSize: "0.78rem", color: "var(--text-muted)" }}>
            {result.disclaimer || "This is not a medical diagnosis."}
          </p>

          {onViewAppointments && (
            <button type="button" className="btn-secondary" onClick={onViewAppointments}>
              View My Appointments
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
