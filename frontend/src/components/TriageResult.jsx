import { useEffect, useMemo, useState } from "react";
import { fetchDoctorAvailability } from "../services/api";
import { AlertTriangleIcon, CloseIcon } from "./Icons";

function formatIsoDate(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}

export function TriageResult({
  result,
  sessionToken,
  patientProfile,
  onSaveProfile,
  onConfirmBooking,
  onRejectDoctor,
  isBooking,
  onViewAppointments,
  onCloseDrawer,
}) {
  const [explicitChecked, setExplicitChecked] = useState(false);
  const [selectedDoctorIdx, setSelectedDoctorIdx] = useState(0);
  const [selectedDate, setSelectedDate] = useState(() => formatIsoDate(0));
  const [dateSlots, setDateSlots] = useState(null);
  const [dateReason, setDateReason] = useState("");
  const [loadingDate, setLoadingDate] = useState(false);
  const [selectedSlot, setSelectedSlot] = useState("");

  const [editingProfile, setEditingProfile] = useState(false);
  const [profileForm, setProfileForm] = useState({
    full_name: "",
    age: "",
    mobile: "",
    email: "",
    gender: "",
    is_existing_patient: false,
    existing_mrn: "",
    guardian_name: "",
    guardian_relation: "",
  });
  const [profileError, setProfileError] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);

  const doctorsList = useMemo(() => {
    if (Array.isArray(result?.doctors) && result.doctors.length > 0) {
      return result.doctors;
    }
    return result?.doctor ? [result.doctor] : [];
  }, [result]);

  const activeDoctor = doctorsList[selectedDoctorIdx] || doctorsList[0] || null;

  useEffect(() => {
    setSelectedDoctorIdx(0);
    setExplicitChecked(false);
    setDateSlots(null);
    setDateReason("");
  }, [result?.doctor?.doctor_id, result?.doctors?.length]);

  useEffect(() => {
    if (patientProfile) {
      setProfileForm({
        full_name: patientProfile.full_name || "",
        age: patientProfile.age ?? "",
        mobile: patientProfile.mobile || "",
        email: patientProfile.email || "",
        gender: patientProfile.gender || "",
        is_existing_patient: Boolean(patientProfile.is_existing_patient),
        existing_mrn: patientProfile.existing_mrn || "",
        guardian_name: patientProfile.guardian_name || "",
        guardian_relation: patientProfile.guardian_relation || "",
      });
    }
  }, [patientProfile]);

  const availableSlots = useMemo(() => {
    if (Array.isArray(dateSlots)) return dateSlots;
    return activeDoctor?.available_slots || [];
  }, [dateSlots, activeDoctor]);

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
  const minDate = formatIsoDate(0);
  const maxDate = formatIsoDate(30);
  const needsProfile = !patientProfile || editingProfile;

  const handleDateChange = async (newDate) => {
    setSelectedDate(newDate);
    setDateReason("");
    if (!activeDoctor?.doctor_id || !activeDoctor?.doctor_type) return;
    setLoadingDate(true);
    try {
      const res = await fetchDoctorAvailability(
        activeDoctor.doctor_type,
        activeDoctor.doctor_id,
        newDate,
        sessionToken,
      );
      setDateSlots(res.slots || []);
      if (!res.available && res.reason) setDateReason(res.reason);
    } catch {
      setDateSlots(null);
    } finally {
      setLoadingDate(false);
    }
  };

  const handleSavePatientDetails = async (e) => {
    e.preventDefault();
    if (!onSaveProfile) return;
    setProfileError("");
    setSavingProfile(true);
    try {
      const ageNum = profileForm.age === "" ? null : Number(profileForm.age);
      await onSaveProfile({
        full_name: profileForm.full_name.trim(),
        age: ageNum,
        mobile: profileForm.mobile.trim(),
        email: profileForm.email.trim() || null,
        gender: profileForm.gender || null,
        is_existing_patient: profileForm.is_existing_patient,
        existing_mrn: profileForm.existing_mrn.trim() || null,
        guardian_name: profileForm.guardian_name.trim() || null,
        guardian_relation: profileForm.guardian_relation.trim() || null,
        preferred_date: selectedDate,
        preferred_time: selectedSlot || null,
      });
      setEditingProfile(false);
    } catch (err) {
      setProfileError(err.message || "Please check all required patient fields.");
    } finally {
      setSavingProfile(false);
    }
  };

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

        {doctorsList.length > 1 && (
          <div className="sheet-section">
            <div style={{ fontSize: "0.75rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600, marginBottom: "0.45rem" }}>
              Eligible Doctors ({doctorsList.length})
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: "0.35rem" }}>
              {doctorsList.map((doc, idx) => (
                <button
                  key={doc.doctor_id || doc.name}
                  type="button"
                  className={idx === selectedDoctorIdx ? "slot-chip selected" : "slot-chip"}
                  style={{ textAlign: "left", justifyContent: "space-between", display: "flex", width: "100%" }}
                  onClick={() => {
                    setSelectedDoctorIdx(idx);
                    setDateSlots(null);
                    setDateReason("");
                    setExplicitChecked(false);
                  }}
                >
                  <span>{doc.name}</span>
                  <span style={{ fontSize: "0.75rem", opacity: 0.85 }}>
                    {doc.branch || "Main Campus"} · ₹{doc.consultation_fee || 500}
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}

        {activeDoctor && (
          <div className="sheet-section">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
              <div style={{ fontSize: "0.75rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600 }}>
                Selected Doctor
              </div>
              {onRejectDoctor && activeDoctor.doctor_id && (
                <button
                  type="button"
                  className="btn-secondary"
                  style={{ fontSize: "0.75rem", padding: "0.2rem 0.5rem" }}
                  onClick={() => onRejectDoctor(activeDoctor)}
                >
                  Show other doctors
                </button>
              )}
            </div>
            <h3 style={{ margin: "0.2rem 0 0.15rem", fontSize: "1.02rem" }}>
              {activeDoctor.name}
            </h3>
            <div style={{ fontSize: "0.84rem", fontWeight: 600, color: "var(--accent)", textTransform: "capitalize" }}>
              {activeDoctor.qualification_or_specialty}
              {activeDoctor.experience_years ? ` · ${activeDoctor.experience_years} yrs exp` : ""}
            </div>
            <div style={{ fontSize: "0.8rem", color: "var(--text-secondary)", marginTop: "0.2rem" }}>
              {activeDoctor.branch || "Main Campus"} · {activeDoctor.consultation_type || "In-Person"}
              {activeDoctor.consultation_fee ? ` · ₹${activeDoctor.consultation_fee}` : ""}
            </div>
            <p style={{ margin: "0.35rem 0 0", fontSize: "0.85rem", color: "var(--text-secondary)" }}>
              {activeDoctor.description}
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
                <li key={index} style={{ marginBottom: "0.3rem" }}>{step}</li>
              ))}
            </ul>
          </div>
        )}

        {activeDoctor && (
          <div className="sheet-section">
            {result.appointment?.booked ? (
              <div className="alert-box alert-success" role="status">
                <strong>Appointment Confirmed:</strong> {result.appointment.message}
              </div>
            ) : (
              <>
                <div style={{ marginBottom: "0.75rem" }}>
                  <label htmlFor="booking-date-input" style={{ display: "block", fontSize: "0.75rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600, marginBottom: "0.3rem" }}>
                    Appointment Date (Next 30 Days)
                  </label>
                  <input
                    id="booking-date-input"
                    type="date"
                    className="field-input"
                    min={minDate}
                    max={maxDate}
                    value={selectedDate}
                    onChange={(e) => handleDateChange(e.target.value)}
                  />
                </div>

                <div style={{ fontSize: "0.75rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600 }}>
                  Available Slots
                </div>
                {loadingDate ? (
                  <p style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>Checking slots for {selectedDate}...</p>
                ) : availableSlots.length > 0 ? (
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
                ) : (
                  <div className="alert-box alert-info" style={{ marginTop: "0.45rem" }}>
                    {dateReason || "No unbooked slots available on this date. Try another date."}
                  </div>
                )}

                {onSaveProfile && needsProfile && (
                  <form onSubmit={handleSavePatientDetails} style={{ marginTop: "0.85rem", paddingTop: "0.75rem", borderTop: "1px solid var(--border-subtle)" }}>
                    <div style={{ fontSize: "0.75rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600, marginBottom: "0.45rem" }}>
                      Patient Details Required Before Booking
                    </div>
                    {profileError && (
                      <div className="alert-box alert-error" role="alert" style={{ marginBottom: "0.5rem" }}>
                        {profileError}
                      </div>
                    )}
                    <div style={{ display: "grid", gap: "0.45rem" }}>
                      <input className="field-input" placeholder="Full Name *" required value={profileForm.full_name} onChange={(e) => setProfileForm((p) => ({ ...p, full_name: e.target.value }))} />
                      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.45rem" }}>
                        <input className="field-input" type="number" min="0" max="120" placeholder="Age *" required value={profileForm.age} onChange={(e) => setProfileForm((p) => ({ ...p, age: e.target.value }))} />
                        <select className="field-input" value={profileForm.gender} onChange={(e) => setProfileForm((p) => ({ ...p, gender: e.target.value }))}>
                          <option value="">Gender</option>
                          <option value="M">Male</option>
                          <option value="F">Female</option>
                          <option value="O">Other</option>
                        </select>
                      </div>
                      <input className="field-input" placeholder="Mobile Number (10+ digits) *" required value={profileForm.mobile} onChange={(e) => setProfileForm((p) => ({ ...p, mobile: e.target.value }))} />
                      <input className="field-input" type="email" placeholder="Email (optional)" value={profileForm.email} onChange={(e) => setProfileForm((p) => ({ ...p, email: e.target.value }))} />
                      {profileForm.age !== "" && Number(profileForm.age) < 18 && (
                        <input className="field-input" placeholder="Parent / Guardian Name (Required under 18) *" required value={profileForm.guardian_name} onChange={(e) => setProfileForm((p) => ({ ...p, guardian_name: e.target.value }))} />
                      )}
                    </div>
                    <button type="submit" className="btn-secondary" style={{ width: "100%", marginTop: "0.5rem" }} disabled={savingProfile}>
                      {savingProfile ? "Saving Details..." : "Save Patient Details"}
                    </button>
                  </form>
                )}

                {patientProfile && !editingProfile && availableSlots.length > 0 && (
                  <div style={{ marginTop: "0.85rem", paddingTop: "0.75rem", borderTop: "1px solid var(--border-subtle)" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: "0.82rem", marginBottom: "0.5rem" }}>
                      <span>
                        <strong>Patient:</strong> {patientProfile.full_name} ({patientProfile.mobile})
                      </span>
                      <button type="button" className="btn-secondary" style={{ fontSize: "0.75rem", padding: "0.15rem 0.45rem" }} onClick={() => setEditingProfile(true)}>
                        Edit
                      </button>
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
                        {selectedSlot ? <strong>{selectedSlot}</strong> : "the selected slot"} on{" "}
                        <strong>{selectedDate}</strong> with <strong>{activeDoctor.name}</strong>.
                      </span>
                    </label>

                    <button
                      type="button"
                      className="btn-primary"
                      style={{ width: "100%" }}
                      onClick={() => onConfirmBooking(selectedSlot, activeDoctor, selectedDate)}
                      disabled={!explicitChecked || !selectedSlot || isBooking}
                    >
                      {isBooking ? "Booking Appointment..." : "Confirm Appointment"}
                    </button>
                  </div>
                )}

                {!onSaveProfile && availableSlots.length > 0 && (
                  <>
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
                        <strong>{activeDoctor.name}</strong>.
                      </span>
                    </label>
                    <button
                      type="button"
                      className="btn-primary"
                      style={{ width: "100%" }}
                      onClick={() => onConfirmBooking(selectedSlot, activeDoctor, selectedDate)}
                      disabled={!explicitChecked || !selectedSlot || isBooking}
                    >
                      {isBooking ? "Booking Appointment..." : "Confirm Appointment"}
                    </button>
                  </>
                )}

                {result.appointment && !result.appointment.booked && (
                  <div className="alert-box alert-error" role="alert" style={{ marginTop: "0.65rem" }}>
                    {result.appointment.message}
                  </div>
                )}
              </>
            )}
          </div>
        )}

        <div className="sheet-section">
          <div style={{ fontSize: "0.8rem", color: "var(--text-muted)", marginBottom: "0.65rem" }}>
            {result.disclaimer || "This is not a medical diagnosis."}
          </div>
          {onViewAppointments && (
            <button
              type="button"
              className="btn-secondary"
              style={{ width: "100%" }}
              onClick={onViewAppointments}
            >
              View My Appointments
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
