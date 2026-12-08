import { useState } from "react";

export function ConfirmAppointmentButton({
  doctorName,
  appointment,
  onConfirmBooking,
  isBooking,
}) {
  const [explicitChecked, setExplicitChecked] = useState(false);

  if (appointment?.booked) {
    return (
      <div className="alert-box alert-success" role="status">
        <strong>Appointment Confirmed:</strong> {appointment.message}
      </div>
    );
  }

  const handleBook = () => {
    if (!explicitChecked || isBooking) return;
    onConfirmBooking();
  };

  return (
    <div className="confirm-box">
      <label className="checkbox-row">
        <input
          type="checkbox"
          checked={explicitChecked}
          onChange={(e) => setExplicitChecked(e.target.checked)}
          disabled={isBooking}
        />
        <span>
          I explicitly confirm booking the first available slot with{" "}
          <strong>{doctorName}</strong>.
        </span>
      </label>

      <button
        type="button"
        className="btn-primary"
        onClick={handleBook}
        disabled={!explicitChecked || isBooking}
      >
        {isBooking ? "Booking Appointment..." : "Confirm Appointment"}
      </button>

      {appointment && !appointment.booked && (
        <div className="alert-box alert-error" role="alert">
          {appointment.message}
        </div>
      )}
    </div>
  );
}
