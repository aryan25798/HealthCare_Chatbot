import { useState } from "react";

function parseChatDetails(text) {
  const lower = text.toLowerCase();

  let age = 30;
  const ageMatch =
    lower.match(/\b(\d{1,3})\s*(?:years?\s*old|yrs?\s*old|yr\s*old|y\/o)\b/) ||
    lower.match(/\bage\s*(?:is|:)?\s*(\d{1,3})\b/);
  if (ageMatch) {
    const parsedAge = Number(ageMatch[1]);
    if (Number.isInteger(parsedAge) && parsedAge >= 0 && parsedAge <= 120) {
      age = parsedAge;
    }
  }

  let gender = "O";
  if (/\b(male|man|boy|son|father|husband)\b/.test(lower)) {
    gender = "M";
  } else if (/\b(female|woman|girl|daughter|mother|wife)\b/.test(lower)) {
    gender = "F";
  }

  let days_suffering = 1;
  const daysMatch = lower.match(/\b(\d{1,3})\s*days?\b/);
  const weeksMatch = lower.match(/\b(\d{1,2})\s*weeks?\b/);
  if (daysMatch) {
    days_suffering = Math.max(0, Number(daysMatch[1]));
  } else if (weeksMatch) {
    days_suffering = Math.max(0, Number(weeksMatch[1]) * 7);
  }

  const knownConditions = [
    "diabetes",
    "hypertension",
    "high blood pressure",
    "asthma",
    "thyroid",
    "heart disease",
  ];
  const other_diseases = knownConditions.filter((cond) => lower.includes(cond));

  return { age, gender, days_suffering, other_diseases };
}

export function PatientForm({ patientId, onSubmit, isSubmitting }) {
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (isSubmitting) return;

    const trimmed = query.trim();
    if (!trimmed) {
      setError("Please describe your health problem.");
      return;
    }
    if (trimmed.length > 1000) {
      setError("Message must be 1000 characters or fewer.");
      return;
    }

    setError("");
    const extracted = parseChatDetails(trimmed);
    const succeeded = await onSubmit({
      patient_id: patientId,
      age: extracted.age,
      gender: extracted.gender,
      problem: trimmed,
      days_suffering: extracted.days_suffering,
      other_diseases: extracted.other_diseases,
      confirm_appointment: false,
    });

    if (succeeded) {
      setQuery("");
    }
  };

  const handleKeyDown = (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      handleSubmit(event);
    }
  };

  return (
    <form className="chat-composer" onSubmit={handleSubmit} noValidate aria-label="Chat Input">
      <div className="composer-row">
        <label htmlFor="chat-query" className="sr-only">
          Describe your symptoms
        </label>
        <textarea
          id="chat-query"
          name="problem"
          className="field-textarea composer-input"
          rows={2}
          maxLength={1000}
          placeholder="Describe your symptoms (e.g., I have had migraines for 5 days, or mild fever)..."
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            if (error) setError("");
          }}
          onKeyDown={handleKeyDown}
          aria-invalid={Boolean(error)}
        />
        <button type="submit" className="btn-primary composer-send" disabled={isSubmitting}>
          {isSubmitting ? "Sending..." : "Send"}
        </button>
      </div>
      {error && <p className="field-error">{error}</p>}
    </form>
  );
}
