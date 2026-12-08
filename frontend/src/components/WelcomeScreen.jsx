import { AlertTriangleIcon } from "./Icons";

const DEFAULT_PROMPTS = [
  "I have a headache",
  "I've been experiencing chest discomfort",
  "I have a skin problem",
  "I have joint pain",
];

export function WelcomeScreen({ onSelectPrompt, copy }) {
  const prompts = copy?.prompts || DEFAULT_PROMPTS;

  return (
    <section className="welcome-empty" aria-label="Welcome">
      <h2 className="welcome-heading">
        {copy?.welcomeHeading || "How can we help you today?"}
      </h2>
      <p className="welcome-copy">
        {copy?.welcomeBody ||
          "Describe your symptoms or ask about hospital services to get guided care recommendations."}
      </p>

      {copy?.emergencyNotice && (
        <div className="emergency-note" role="note">
          <AlertTriangleIcon size={16} />
          <span>{copy.emergencyNotice}</span>
        </div>
      )}

      <div className="prompt-grid" role="group" aria-label="Suggested symptom prompts">
        {prompts.map((prompt) => (
          <button
            key={prompt}
            type="button"
            className="prompt-pill"
            onClick={() => onSelectPrompt(prompt)}
          >
            {prompt}
          </button>
        ))}
      </div>
    </section>
  );
}
