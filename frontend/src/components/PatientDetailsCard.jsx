import { useState } from "react";
import { EditIcon, UserIcon } from "./Icons";

export function PatientDetailsCard({
  details,
  onChangeDetails,
  onSubmitAssessment,
  isSubmitting,
}) {
  const [isEditing, setIsEditing] = useState(false);
  const [errors, setErrors] = useState({});

  const validate = () => {
    const nextErrors = {};
    if (!details.patient_id.trim()) {
      nextErrors.patient_id = "Patient ID is required.";
    }
    const ageNum = Number(details.age);
    if (
      details.age === "" ||
      Number.isNaN(ageNum) ||
      !Number.isInteger(ageNum) ||
      ageNum < 0 ||
      ageNum > 120
    ) {
      nextErrors.age = "Age must be between 0 and 120.";
    }
    if (!["M", "F", "O"].includes(details.gender)) {
      nextErrors.gender = "Select a valid gender.";
    }
    const daysNum = Number(details.days_suffering);
    if (
      details.days_suffering === "" ||
      Number.isNaN(daysNum) ||
      !Number.isInteger(daysNum) ||
      daysNum < 0
    ) {
      nextErrors.days_suffering = "Days must be 0 or greater.";
    }
    setErrors(nextErrors);
    return Object.keys(nextErrors).length === 0;
  };

  const handleConfirmSubmit = () => {
    if (isSubmitting) return;
    if (!validate()) {
      setIsEditing(true);
      return;
    }
    setIsEditing(false);
    onSubmitAssessment();
  };

  const genderLabel =
    details.gender === "M" ? "Male" : details.gender === "F" ? "Female" : "Other";

  return (
    <div className="intake-card" aria-label="Patient Details Review">
      <div className="intake-summary-bar">
        <div className="intake-items">
          <span className="intake-item">
            <UserIcon size={14} />
            <span className="intake-item-label">Patient ID:</span>
            <strong>{details.patient_id}</strong>
          </span>
          <span className="intake-item">
            <span className="intake-item-label">Age:</span>
            <strong>{details.age}</strong>
          </span>
          <span className="intake-item">
            <span className="intake-item-label">Gender:</span>
            <strong>{genderLabel}</strong>
          </span>
          <span className="intake-item">
            <span className="intake-item-label">Days:</span>
            <strong>{details.days_suffering}</strong>
          </span>
        </div>

        <button
          type="button"
          className="btn-secondary"
          onClick={() => setIsEditing((prev) => !prev)}
          disabled={isSubmitting}
        >
          <EditIcon size={14} />
          <span>{isEditing ? "Done" : "Edit"}</span>
        </button>
      </div>

      {isEditing && (
        <div className="intake-form-grid">
          <div className="field-group">
            <label className="field-label" htmlFor="intake-patient-id">
              Patient ID *
            </label>
            <input
              id="intake-patient-id"
              type="text"
              className="field-input"
              value={details.patient_id}
              onChange={(e) =>
                onChangeDetails({ ...details, patient_id: e.target.value })
              }
            />
            {errors.patient_id && <p className="field-error">{errors.patient_id}</p>}
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="intake-age">
              Age *
            </label>
            <input
              id="intake-age"
              type="number"
              min="0"
              max="120"
              className="field-input"
              value={details.age}
              onChange={(e) => onChangeDetails({ ...details, age: e.target.value })}
            />
            {errors.age && <p className="field-error">{errors.age}</p>}
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="intake-gender">
              Gender *
            </label>
            <select
              id="intake-gender"
              className="field-select"
              value={details.gender}
              onChange={(e) => onChangeDetails({ ...details, gender: e.target.value })}
            >
              <option value="M">Male</option>
              <option value="F">Female</option>
              <option value="O">Other</option>
            </select>
            {errors.gender && <p className="field-error">{errors.gender}</p>}
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="intake-days">
              Days Suffering *
            </label>
            <input
              id="intake-days"
              type="number"
              min="0"
              className="field-input"
              value={details.days_suffering}
              onChange={(e) =>
                onChangeDetails({ ...details, days_suffering: e.target.value })
              }
            />
            {errors.days_suffering && (
              <p className="field-error">{errors.days_suffering}</p>
            )}
          </div>

          <div className="field-group intake-span-2">
            <label className="field-label" htmlFor="intake-diseases">
              Existing Conditions (comma-separated)
            </label>
            <input
              id="intake-diseases"
              type="text"
              className="field-input"
              placeholder="e.g., diabetes, hypertension"
              value={details.other_diseases_text}
              onChange={(e) =>
                onChangeDetails({ ...details, other_diseases_text: e.target.value })
              }
            />
          </div>
        </div>
      )}

      <div className="intake-actions">
        <button
          type="button"
          className="btn-primary"
          onClick={handleConfirmSubmit}
          disabled={isSubmitting}
        >
          {isSubmitting ? "Assessing..." : "Confirm & Assess"}
        </button>
      </div>
    </div>
  );
}
