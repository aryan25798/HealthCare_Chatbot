import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";

function sseResponse(events) {
  const payload = events
    .map((e) => `event: ${e.event}\ndata: ${JSON.stringify(e.data)}\n\n`)
    .join("");
  return {
    ok: true,
    body: null,
    text: async () => payload,
  };
}

describe("CareRoute Conversational AI Frontend", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
    Object.defineProperty(window.navigator, "onLine", {
      configurable: true,
      value: true,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("handles natural greeting without showing premature doctor card or intake form", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((url, options) => {
      if (String(url).endsWith("/health")) {
        return Promise.resolve({ ok: true, json: async () => ({ status: "ok", llm_enabled: true }) });
      }
      if (String(url).endsWith("/api/sessions")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ session_token: "tok-1", patient_id: "P-AI01", mode: "personal", expires_in_seconds: 3600 }),
        });
      }
      if (String(url).endsWith("/api/providers")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            default_provider: "gemini",
            llm_enabled: true,
            openai: { configured: false, model: "gpt-4o-mini" },
            gemini: { configured: true, model: "gemini-2.5-flash" },
          }),
        });
      }
      if (String(url).endsWith("/api/converse/stream")) {
        return Promise.resolve(
          sseResponse([
            { event: "delta", data: { text: "Hello! " } },
            { event: "delta", data: { text: "How can I assist you today?" } },
            {
              event: "done",
              data: {
                reply: "Hello! How can I assist you today?",
                provider: "gemini",
                model: "gemini-2.5-flash",
                emergency: false,
                doctor: null,
                disclaimer: "This is not a medical diagnosis.",
              },
            },
          ])
        );
      }
      return Promise.reject(new Error(`Unexpected URL ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    // Patient UI must NOT expose provider dropdown or Staff Logs
    expect(screen.queryByLabelText(/AI Provider/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Staff Logs/i })).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/Type your message/i), "Hi");
    await user.click(screen.getByRole("button", { name: /Send message/i }));

    await waitFor(() => {
      expect(screen.getByText(/Hello! How can I assist you today\?/i)).toBeInTheDocument();
    });
    expect(screen.queryByLabelText(/Care Summary Drawer/i)).not.toBeInTheDocument();
  });

  it("renders tool-retrieved doctor and confirms appointment via /api/appointments/confirm", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((url, options) => {
      if (String(url).endsWith("/health")) {
        return Promise.resolve({ ok: true, json: async () => ({ status: "ok", llm_enabled: true }) });
      }
      if (String(url).endsWith("/api/sessions")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ session_token: "tok-2", patient_id: "P-AI02", mode: "personal", expires_in_seconds: 3600 }),
        });
      }
      if (String(url).endsWith("/api/providers")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ default_provider: "gemini", llm_enabled: true, openai: { configured: false }, gemini: { configured: true } }),
        });
      }
      if (String(url).endsWith("/api/converse/stream")) {
        return Promise.resolve(
          sseResponse([
            {
              event: "done",
              data: {
                reply: "I recommend consulting Dr. Ananya Sharma.",
                provider: "gemini",
                model: "gemini-2.5-flash",
                emergency: false,
                doctor: {
                  doctor_id: "GP001",
                  name: "Dr. Ananya Sharma",
                  qualification_or_specialty: "MBBS",
                  description: "General physician",
                  doctor_type: "GENERAL",
                  available_slots: ["09:00 AM", "10:00 AM"],
                },
                disclaimer: "This is not a medical diagnosis.",
              },
            },
          ])
        );
      }
      if (String(url).endsWith("/api/patients/me") && (!options || !options.method || options.method === "GET")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ registered: false, profile: null }),
        });
      }
      if (String(url).endsWith("/api/patients/me") && options?.method === "POST") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ id: 1, patient_id: "P-TEST2", full_name: "Asha Rao", age: 30, mobile: "9876543210" }),
        });
      }
      if (String(url).endsWith("/api/appointments/confirm")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            booked: true,
            doctor_id: "GP001",
            slot: "09:00 AM",
            message: "Appointment confirmed with Dr. Ananya Sharma at 09:00 AM.",
          }),
        });
      }
      return Promise.reject(new Error(`Unexpected URL ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("button", { name: /I have a headache/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Dr. Ananya Sharma" })).toBeInTheDocument();
    });

    await user.type(screen.getByPlaceholderText(/Full Name/i), "Asha Rao");
    await user.type(screen.getByPlaceholderText("Age *"), "30");
    await user.type(screen.getByPlaceholderText(/Mobile Number/i), "9876543210");
    await user.click(screen.getByRole("button", { name: /Save Patient Details/i }));

    const confirmBtn = await screen.findByRole("button", { name: /Confirm Appointment/i });
    expect(confirmBtn).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /explicitly confirm booking/i }));
    await user.click(confirmBtn);

    await waitFor(() => {
      expect(screen.getByText(/Appointment confirmed with Dr. Ananya Sharma/i)).toBeInTheDocument();
    });
  });

  it("renders prominent Emergency banner when emergency is detected", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((url, options) => {
      if (String(url).endsWith("/health")) {
        return Promise.resolve({ ok: true, json: async () => ({ status: "ok", llm_enabled: true }) });
      }
      if (String(url).endsWith("/api/sessions")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ session_token: "tok-3", patient_id: "P-EM", mode: "personal", expires_in_seconds: 3600 }),
        });
      }
      if (String(url).endsWith("/api/providers")) {
        return Promise.resolve({ ok: true, json: async () => ({ default_provider: "gemini" }) });
      }
      if (String(url).endsWith("/api/converse/stream")) {
        return Promise.resolve(
          sseResponse([
            {
              event: "done",
              data: {
                reply: "URGENT SAFETY NOTICE: Call 112 immediately.",
                provider: "safety_engine",
                model: "deterministic",
                emergency: true,
                emergency_contacts: { emergency: "112", ambulance: "108" },
                disclaimer: "This is not a medical diagnosis.",
              },
            },
          ])
        );
      }
      return Promise.reject(new Error(`Unexpected URL ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText(/Type your message/i), "Severe chest pain");
    await user.click(screen.getByRole("button", { name: /Send message/i }));

    await waitFor(() => {
      expect(screen.getByTestId("emergency-banner")).toBeInTheDocument();
    });
  });

  it("shows transparent provider error with Retry button without silent fallback", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((url, options) => {
      if (String(url).endsWith("/health")) {
        return Promise.resolve({ ok: true, json: async () => ({ status: "ok", llm_enabled: false }) });
      }
      if (String(url).endsWith("/api/sessions")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ session_token: "tok-4", patient_id: "P-ERR", mode: "personal", expires_in_seconds: 3600 }),
        });
      }
      if (String(url).endsWith("/api/providers")) {
        return Promise.resolve({ ok: true, json: async () => ({ default_provider: "openai" }) });
      }
      if (String(url).endsWith("/api/converse/stream")) {
        return Promise.resolve({
          ok: false,
          status: 503,
          json: async () => ({ detail: "OpenAI is selected, but OPENAI_API_KEY is not configured." }),
        });
      }
      return Promise.reject(new Error(`Unexpected URL ${url}`));
    });

    const user = userEvent.setup();
    render(<App />);

    await user.type(screen.getByLabelText(/Type your message/i), "Hello");
    await user.click(screen.getByRole("button", { name: /Send message/i }));

    await waitFor(() => {
      expect(screen.getByText(/OPENAI_API_KEY is not configured/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^Retry$/i })).toBeInTheDocument();
  });

  it("shows Offline indicator when navigator is offline", async () => {
    Object.defineProperty(window.navigator, "onLine", {
      configurable: true,
      value: false,
    });
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Offline"));

    render(<App />);

    await waitFor(() => {
      expect(screen.getByLabelText(/Connection status: Offline/i)).toBeInTheDocument();
    });
  });
});
