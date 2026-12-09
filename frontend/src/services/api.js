const API_BASE_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export function getApiBaseUrl() {
  return API_BASE_URL;
}

export async function checkHealth() {
  const response = await fetch(`${API_BASE_URL}/health`, {
    method: "GET",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error(`Health check failed with status ${response.status}`);
  }
  return response.json();
}

export async function createSession(mode = "personal") {
  const response = await fetch(`${API_BASE_URL}/api/sessions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ mode }),
  });
  if (!response.ok) {
    throw new Error(`Failed to initialize session (${response.status})`);
  }
  return response.json();
}

export async function terminateSession(sessionToken) {
  if (!sessionToken) return { terminated: true };
  const response = await fetch(`${API_BASE_URL}/api/sessions/current`, {
    method: "DELETE",
    headers: {
      Accept: "application/json",
      "X-Patient-Session": sessionToken,
    },
  });
  if (!response.ok && response.status !== 401) {
    throw new Error(`Failed to end session (${response.status})`);
  }
  return { terminated: true };
}

export async function fetchProviders() {
  const response = await fetch(`${API_BASE_URL}/api/providers`, {
    method: "GET",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new Error(`Failed to fetch providers (${response.status})`);
  }
  return response.json();
}

export async function resetConversation(sessionToken) {
  if (!sessionToken) return { reset: true };
  const response = await fetch(`${API_BASE_URL}/api/conversations/reset`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "X-Patient-Session": sessionToken,
    },
  });
  if (!response.ok && response.status !== 401) {
    throw new Error(`Failed to reset conversation (${response.status})`);
  }
  return { reset: true };
}

export async function confirmAppointmentBooking({
  doctor_id,
  doctor_type,
  slot,
  appointment_date = null,
  idempotency_key = null,
  sessionToken,
}) {
  const response = await fetch(`${API_BASE_URL}/api/appointments/confirm`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      "X-Patient-Session": sessionToken,
    },
    body: JSON.stringify({
      doctor_id,
      doctor_type,
      slot,
      appointment_date,
      idempotency_key,
    }),
  });
  if (!response.ok) {
    let detail = `Booking failed (${response.status})`;
    try {
      const err = await response.json();
      if (typeof err?.detail === "string") detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return response.json();
}

export async function streamConversation({
  message,
  provider,
  sessionToken,
  signal,
  onDelta,
}) {
  const response = await fetch(`${API_BASE_URL}/api/converse/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      ...(sessionToken ? { "X-Patient-Session": sessionToken } : {}),
    },
    body: JSON.stringify({ message, provider }),
    signal,
  });

  if (!response.ok) {
    let detail = `AI request failed (${response.status})`;
    try {
      const err = await response.json();
      if (typeof err?.detail === "string") detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }

  if (!response.body || typeof response.body.getReader !== "function") {
    const text = await response.text();
    return _parseSseText(text, onDelta);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalPayload = null;

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const events = buffer.split("\n\n");
    buffer = events.pop() || "";

    for (const rawEvent of events) {
      const parsed = _parseSingleSseEvent(rawEvent);
      if (!parsed) continue;
      if (parsed.event === "delta" && parsed.data?.text) {
        onDelta?.(parsed.data.text);
      } else if (parsed.event === "error") {
        throw new Error(parsed.data?.detail || "AI provider error");
      } else if (parsed.event === "done") {
        finalPayload = parsed.data;
      }
    }
  }

  if (buffer.trim()) {
    const parsed = _parseSingleSseEvent(buffer);
    if (parsed?.event === "error") {
      throw new Error(parsed.data?.detail || "AI provider error");
    }
    if (parsed?.event === "done") {
      finalPayload = parsed.data;
    }
  }

  if (!finalPayload) {
    throw new Error("Stream ended unexpectedly without a final response.");
  }
  return finalPayload;
}

function _parseSseText(text, onDelta) {
  let finalPayload = null;
  for (const rawEvent of text.split("\n\n")) {
    const parsed = _parseSingleSseEvent(rawEvent);
    if (!parsed) continue;
    if (parsed.event === "delta" && parsed.data?.text) {
      onDelta?.(parsed.data.text);
    } else if (parsed.event === "error") {
      throw new Error(parsed.data?.detail || "AI provider error");
    } else if (parsed.event === "done") {
      finalPayload = parsed.data;
    }
  }
  if (!finalPayload) {
    throw new Error("Stream ended unexpectedly.");
  }
  return finalPayload;
}

function _parseSingleSseEvent(rawEvent) {
  const lines = rawEvent.split("\n").map((l) => l.trim()).filter(Boolean);
  if (lines.length === 0) return null;
  let eventName = "message";
  let dataStr = "";
  for (const line of lines) {
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataStr += line.slice(5).trim();
    }
  }
  if (!dataStr) return null;
  try {
    return { event: eventName, data: JSON.parse(dataStr) };
  } catch {
    return null;
  }
}

export async function submitTriage(payload, sessionToken = "") {
  const headers = {
    "Content-Type": "application/json",
    Accept: "application/json",
  };
  if (sessionToken) {
    headers["X-Patient-Session"] = sessionToken;
  }
  const response = await fetch(`${API_BASE_URL}/api/chat`, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const errData = await response.json();
      if (Array.isArray(errData?.detail)) {
        message = errData.detail
          .map((item) => item.msg || "Invalid input")
          .join("; ");
      } else if (typeof errData?.detail === "string") {
        message = errData.detail;
      }
    } catch {
      // Keep fallback error message
    }
    throw new Error(message);
  }

  return response.json();
}

export async function fetchMyAppointments(sessionToken) {
  if (!sessionToken) return [];
  const response = await fetch(`${API_BASE_URL}/api/appointments/me`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      "X-Patient-Session": sessionToken,
    },
  });
  if (!response.ok) {
    throw new Error(`Failed to load appointments (${response.status})`);
  }
  return response.json();
}

export async function fetchLogs(patientId = "", staffToken = "", limit = 25, offset = 0) {
  const params = new URLSearchParams();
  if (patientId.trim()) params.set("patient_id", patientId.trim());
  params.set("limit", String(limit));
  params.set("offset", String(offset));
  const headers = { Accept: "application/json" };
  if (staffToken.trim()) {
    headers["X-Staff-Token"] = staffToken.trim();
  }
  const response = await fetch(`${API_BASE_URL}/api/logs?${params.toString()}`, {
    method: "GET",
    headers,
  });
  if (!response.ok) {
    let detail = `Failed to load logs (${response.status})`;
    try {
      const err = await response.json();
      if (typeof err?.detail === "string") detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return response.json();
}

export async function staffLogin(username, password) {
  const response = await fetch(`${API_BASE_URL}/api/staff/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!response.ok) {
    let detail = `Login failed (${response.status})`;
    try {
      const err = await response.json();
      if (typeof err?.detail === "string") detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return response.json();
}

export async function staffLogout(token) {
  if (!token) return { logged_out: true };
  const response = await fetch(`${API_BASE_URL}/api/staff/logout`, {
    method: "POST",
    headers: { Accept: "application/json", "X-Staff-Token": token },
  });
  return response.ok ? response.json() : { logged_out: true };
}

async function adminFetch(path, token, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      "X-Staff-Token": token,
      ...(options.headers || {}),
    },
  });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const err = await response.json();
      if (typeof err?.detail === "string") detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return response.json();
}

export const adminListSpecialists = (token, limit = 25, offset = 0) =>
  adminFetch(`/api/admin/specialists?limit=${limit}&offset=${offset}`, token);

export const adminCreateSpecialist = (token, payload) =>
  adminFetch("/api/admin/specialists", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const adminToggleSpecialist = (token, id) =>
  adminFetch(`/api/admin/specialists/${id}/toggle`, token, { method: "PATCH" });

export const adminListStaff = (token, limit = 25, offset = 0) =>
  adminFetch(`/api/admin/staff?limit=${limit}&offset=${offset}`, token);

export const adminCreateStaff = (token, payload) =>
  adminFetch("/api/admin/staff", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const adminToggleStaff = (token, id) =>
  adminFetch(`/api/admin/staff/${id}/toggle`, token, { method: "PATCH" });

export const adminListAiUsage = (token, limit = 25, offset = 0) =>
  adminFetch(`/api/admin/ai-usage?limit=${limit}&offset=${offset}`, token);

export const adminListKnowledge = (token, limit = 50, offset = 0) =>
  adminFetch(`/api/admin/knowledge?limit=${limit}&offset=${offset}`, token);

export const adminCreateKnowledge = (token, payload) =>
  adminFetch("/api/admin/knowledge", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });

export const adminToggleKnowledge = (token, id) =>
  adminFetch(`/api/admin/knowledge/${id}/toggle`, token, { method: "PATCH" });

export async function fetchRescheduleSlots(appointmentId, sessionToken) {
  const response = await fetch(`${API_BASE_URL}/api/appointments/${appointmentId}/slots`, {
    headers: {
      Accept: "application/json",
      "X-Patient-Session": sessionToken,
    },
  });
  if (!response.ok) {
    throw new Error(`Unable to load open slots (${response.status})`);
  }
  return response.json();
}

export async function rescheduleAppointment(appointmentId, slot, sessionToken) {
  const response = await fetch(`${API_BASE_URL}/api/appointments/${appointmentId}/reschedule`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      "X-Patient-Session": sessionToken,
    },
    body: JSON.stringify({ slot }),
  });
  if (!response.ok) {
    let detail = `Reschedule failed (${response.status})`;
    try {
      const err = await response.json();
      if (typeof err?.detail === "string") detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return response.json();
}

export async function fetchMyProfile(sessionToken) {
  const response = await fetch(`${API_BASE_URL}/api/patients/me`, {
    headers: { Accept: "application/json", "X-Patient-Session": sessionToken },
  });
  if (!response.ok) throw new Error(`Profile load failed (${response.status})`);
  return response.json();
}

export async function saveMyProfile(sessionToken, payload) {
  const response = await fetch(`${API_BASE_URL}/api/patients/me`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      "X-Patient-Session": sessionToken,
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    let detail = `Unable to save patient details (${response.status})`;
    try {
      const err = await response.json();
      if (typeof err?.detail === "string") detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return response.json();
}

export async function fetchMyNotifications(sessionToken) {
  const response = await fetch(`${API_BASE_URL}/api/notifications/me`, {
    headers: { Accept: "application/json", "X-Patient-Session": sessionToken },
  });
  if (!response.ok) return [];
  return response.json();
}

export async function fetchDoctorAvailability(doctorType, doctorId, date, sessionToken = "") {
  const headers = { Accept: "application/json" };
  if (sessionToken) headers["X-Patient-Session"] = sessionToken;
  const response = await fetch(
    `${API_BASE_URL}/api/doctors/${encodeURIComponent(doctorType)}/${encodeURIComponent(doctorId)}/availability?date=${encodeURIComponent(date)}`,
    { headers },
  );
  if (!response.ok) throw new Error(`Unable to fetch availability (${response.status})`);
  return response.json();
}

export const staffChangePassword = (token, current_password, new_password) =>
  adminFetch("/api/staff/change-password", token, {
    method: "POST",
    body: JSON.stringify({ current_password, new_password }),
  });

export const fetchAdminDashboard = (token) => adminFetch("/api/admin/dashboard", token);

export const adminListAppointments = (token, params = {}) => {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== "") qs.set(k, String(v));
  });
  return adminFetch(`/api/admin/appointments?${qs.toString()}`, token);
};

export const adminUpdateAppointmentStatus = (token, id, payload) =>
  adminFetch(`/api/admin/appointments/${id}/status`, token, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });

export const adminListPatients = (token, q = "") =>
  adminFetch(`/api/admin/patients?q=${encodeURIComponent(q)}&limit=50&offset=0`, token);

export const adminListGps = (token, limit = 50, offset = 0) =>
  adminFetch(`/api/admin/gps?limit=${limit}&offset=${offset}`, token);

export const adminSaveGp = (token, payload) =>
  adminFetch("/api/admin/gps", token, { method: "POST", body: JSON.stringify(payload) });

export const adminToggleGp = (token, doctorId) =>
  adminFetch(`/api/admin/gps/${encodeURIComponent(doctorId)}/toggle`, token, { method: "PATCH" });

export const adminSyncGps = (token) =>
  adminFetch("/api/admin/gps/sync", token, { method: "POST" });

export const adminReconcileGps = (token) => adminFetch("/api/admin/gps/reconcile", token);

export async function adminImportGps(token, file) {
  const formData = new FormData();
  formData.append("file", file);
  const response = await fetch(`${API_BASE_URL}/api/admin/gps/import`, {
    method: "POST",
    headers: { "X-Staff-Token": token },
    body: formData,
  });
  if (!response.ok) {
    let detail = `Import failed (${response.status})`;
    try {
      const err = await response.json();
      if (typeof err?.detail === "string") detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return response.json();
}

export const adminListLeaves = (token) => adminFetch("/api/admin/leaves", token);

export const adminCreateLeave = (token, payload) =>
  adminFetch("/api/admin/leaves", token, { method: "POST", body: JSON.stringify(payload) });

export const adminToggleLeave = (token, id) =>
  adminFetch(`/api/admin/leaves/${id}/toggle`, token, { method: "PATCH" });

export const adminListHolidays = (token) => adminFetch("/api/admin/holidays", token);

export const adminCreateHoliday = (token, payload) =>
  adminFetch("/api/admin/holidays", token, { method: "POST", body: JSON.stringify(payload) });

export const adminDeleteHoliday = (token, id) =>
  adminFetch(`/api/admin/holidays/${id}`, token, { method: "DELETE" });

export const adminOperationalReport = (token, period = "weekly") =>
  adminFetch(`/api/admin/reports/summary?period=${encodeURIComponent(period)}`, token);

export async function cancelAppointment(appointmentId, sessionToken) {
  const response = await fetch(`${API_BASE_URL}/api/appointments/${appointmentId}`, {
    method: "DELETE",
    headers: {
      Accept: "application/json",
      "X-Patient-Session": sessionToken,
    },
  });
  if (!response.ok) {
    let detail = `Cancellation failed (${response.status})`;
    try {
      const err = await response.json();
      if (typeof err?.detail === "string") detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return response.json();
}
