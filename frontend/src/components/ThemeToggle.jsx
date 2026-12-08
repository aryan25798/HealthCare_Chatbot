import { MoonIcon, SunIcon } from "./Icons";

export function ThemeToggle({ theme, onToggle }) {
  const isLight = theme === "light";
  return (
    <button
      type="button"
      className="icon-btn"
      onClick={onToggle}
      aria-label={`Switch to ${isLight ? "dark" : "light"} mode`}
      title={`Switch to ${isLight ? "dark" : "light"} mode`}
    >
      {isLight ? <MoonIcon size={17} /> : <SunIcon size={17} />}
    </button>
  );
}
