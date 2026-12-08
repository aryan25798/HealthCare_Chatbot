import { ConfirmAppointmentButton } from "./ConfirmAppointmentButton";
import { EmergencyBanner } from "./EmergencyBanner";

export function ResultCard({ result, onConfirmBooking, isBooking }) {
  if (!result) return null;

  if (result.type === "EMERGENCY") {
    return (
      <div className="card">
        <EmergencyBanner procedure={result.procedure} />
        <p className="disclaimer-text">{result.disclaimer}</p>
      </div>
    );
  }

  return (
    <article className="card" aria-label="Care Recommendation">
      <div className="result-header">
        <span className="badge badge-type">{result.type}</span>
        <span className={`badge badge-priority-${result.priority}`}>
          Priority: {result.priority}
        </span>
      </div>

      {result.doctor ? (
        <div className="doctor-box">
          <h3 className="doctor-name">{result.doctor.name}</h3>
          <p className="doctor-spec">{result.doctor.qualification_or_specialty}</p>
          <p className="doctor-desc">{result.doctor.description}</p>
        </div>
      ) : (
        <div className="alert-box alert-error">
          No matching doctor is currently available in the selected source. Please follow the
          referral steps below.
        </div>
      )}

      <div>
        <strong style={{ fontSize: "0.9rem" }}>Recommended Next Steps</strong>
        <ul className="procedure-list">
          {result.procedure.map((step, index) => (
            <li key={index}>{step}</li>
          ))}
        </ul>
      </div>

      {result.doctor && (
        <ConfirmAppointmentButton
          doctorName={result.doctor.name}
          appointment={result.appointment}
          onConfirmBooking={onConfirmBooking}
          isBooking={isBooking}
        />
      )}

      <p className="disclaimer-text">{result.disclaimer}</p>
    </article>
  );
}
