import { useCallback, useEffect, useRef, useState } from "react";
import { AboutPanel } from "./components/AboutPanel";
import { AppShell } from "./components/AppShell";
import { AuditLogsPage } from "./components/AuditLogsPage";
import { ChatComposer } from "./components/ChatComposer";
import { ChatMessage, MessageTypingIndicator } from "./components/ChatMessage";
import { MyAppointmentsPage } from "./components/MyAppointmentsPage";
import { TriageResult } from "./components/TriageResult";
import { WelcomeScreen } from "./components/WelcomeScreen";
import { useConnectivity } from "./hooks/useConnectivity";
import { useTheme } from "./hooks/useTheme";
import { TRANSLATIONS } from "./i18n/translations";
import {
  confirmAppointmentBooking,
  createSession,
  fetchMyProfile,
  resetConversation,
  saveMyProfile,
  streamConversation,
} from "./services/api";

function isStaffRoute() {
  try {
    const params = new URLSearchParams(window.location.search);
    return (
      window.location.pathname === "/staff" ||
      window.location.pathname === "/admin" ||
      params.get("staff") === "1" ||
      params.get("admin") === "1"
    );
  } catch {
    return false;
  }
}

function generateLocalPatientId() {
  return `P-${Math.random().toString(36).slice(2, 8).toUpperCase()}`;
}

function formatTime() {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function App() {
  const { theme, toggleTheme } = useTheme();
  const { isOnline } = useConnectivity();

  const [staffMode] = useState(() => isStaffRoute());
  const [language, setLanguage] = useState("en");
  const [activeTab, setActiveTab] = useState("chat");
  const [sessionToken, setSessionToken] = useState("");
  const [patientId, setPatientId] = useState(() => generateLocalPatientId());

  const [composerValue, setComposerValue] = useState("");
  const [composerError, setComposerError] = useState("");
  const [lastFailedMessage, setLastFailedMessage] = useState("");
  const [timeline, setTimeline] = useState([]);

  const [latestResult, setLatestResult] = useState(null);
  const [patientProfile, setPatientProfile] = useState(null);
  const [assessmentDrawerOpen, setAssessmentDrawerOpen] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isBooking, setIsBooking] = useState(false);
  const [apiError, setApiError] = useState("");

  const chatEndRef = useRef(null);
  const abortControllerRef = useRef(null);
  const copy = TRANSLATIONS[language] || TRANSLATIONS.en;

  useEffect(() => {
    let active = true;
    createSession("personal")
      .then((created) => {
        if (!active) return;
        const tok = created.session_token || "";
        setSessionToken(tok);
        if (created.patient_id) setPatientId(created.patient_id);
        if (tok) {
          fetchMyProfile(tok)
            .then((res) => {
              if (active && res?.registered && res.profile) {
                setPatientProfile(res.profile);
              }
            })
            .catch(() => {});
        }
      })
      .catch(() => {
        // Offline / local fallback
      });
    return () => {
      active = false;
    };
  }, []);

  const handleNewChat = useCallback(async () => {
    abortControllerRef.current?.abort();
    setTimeline([]);
    setComposerValue("");
    setComposerError("");
    setLastFailedMessage("");
    setLatestResult(null);
    setAssessmentDrawerOpen(false);
    setApiError("");
    setIsLoading(false);
    try {
      await resetConversation(sessionToken);
    } catch {
      // ignore offline reset
    }
  }, [sessionToken]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [timeline, isLoading, apiError]);

  if (staffMode) {
    return (
      <div className="app-shell">
        <header className="topbar">
          <div className="topbar-left">
            <h1 className="brand-name">CareRoute · Staff Portal</h1>
          </div>
          <div className="topbar-right">
            <a href="/" className="btn-secondary" style={{ textDecoration: "none" }}>
              Back to Patient Chat
            </a>
          </div>
        </header>
        <div className="page-scroll">
          <div className="page-container">
            <AuditLogsPage />
          </div>
        </div>
      </div>
    );
  }

  const sendMessageToAgent = async (rawText) => {
    const trimmed = rawText.trim();
    if (!trimmed) {
      setComposerError("Please type a message.");
      return;
    }
    if (trimmed.length > 1000) {
      setComposerError("Message must be 1000 characters or fewer.");
      return;
    }
    if (isLoading) return;

    setComposerError("");
    setApiError("");
    setLastFailedMessage("");
    setComposerValue("");

    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now() + 1}`;

    setTimeline((prev) => [
      ...prev,
      {
        id: userMsgId,
        sender: "patient",
        text: trimmed,
        timestamp: formatTime(),
      },
      {
        id: assistantMsgId,
        sender: "assistant",
        text: "",
        timestamp: "",
      },
    ]);

    setIsLoading(true);
    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const donePayload = await streamConversation({
        message: trimmed,
        sessionToken,
        signal: controller.signal,
        onDelta: (chunk) => {
          setTimeline((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId ? { ...m, text: m.text + chunk } : m
            )
          );
        },
      });

      setTimeline((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? {
                ...m,
                text: donePayload.reply || m.text,
                timestamp: `CareRoute · ${formatTime()}`,
              }
            : m
        )
      );

      if (donePayload.emergency) {
        setLatestResult({
          type: "EMERGENCY",
          priority: "EMERGENCY",
          doctor: null,
          emergency_contacts: donePayload.emergency_contacts,
          procedure: [
            `Call ${donePayload.emergency_contacts?.emergency || "112"} immediately.`,
            `Call ambulance ${donePayload.emergency_contacts?.ambulance || "108"} where appropriate.`,
            "Do not travel alone.",
          ],
          disclaimer: donePayload.disclaimer,
          appointment: null,
        });
        setAssessmentDrawerOpen(true);
      } else if (donePayload.doctor || (Array.isArray(donePayload.doctors) && donePayload.doctors.length > 0)) {
        const docs = Array.isArray(donePayload.doctors) && donePayload.doctors.length > 0
          ? donePayload.doctors
          : [donePayload.doctor];
        const primaryDoc = docs[0];
        setLatestResult({
          type: primaryDoc.doctor_type === "GENERAL" ? "PHYSICIAN" : "SPECIALIST",
          priority: "NORMAL",
          doctor: primaryDoc,
          doctors: docs,
          procedure: [
            `Review eligible doctors and choose a date within the next 30 days.`,
            "Complete your patient details and confirm your preferred slot.",
          ],
          disclaimer: donePayload.disclaimer,
          appointment: null,
        });
        setAssessmentDrawerOpen(true);
      }
    } catch (err) {
      if (err.name === "AbortError") {
        setTimeline((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId && !m.text
              ? { ...m, text: "Response cancelled.", timestamp: formatTime() }
              : m
          )
        );
      } else {
        setTimeline((prev) => prev.filter((m) => m.id !== assistantMsgId));
        setLastFailedMessage(trimmed);
        setApiError(err.message || "Unable to reach the care assistant.");
      }
    } finally {
      setIsLoading(false);
      abortControllerRef.current = null;
    }
  };

  const handleSaveProfile = async (payload) => {
    const saved = await saveMyProfile(sessionToken, payload);
    setPatientProfile(saved);
    return saved;
  };

  const handleConfirmBooking = async (selectedSlot, chosenDoctor = null, chosenDate = null) => {
    const targetDoctor = chosenDoctor || latestResult?.doctor;
    if (!targetDoctor || !selectedSlot || isBooking) return;
    setIsBooking(true);
    setApiError("");
    try {
      const idempotencyKey = `${patientId}-${targetDoctor.doctor_id}-${chosenDate || "today"}-${selectedSlot}-${Date.now()}`;
      const booking = await confirmAppointmentBooking({
        doctor_id: targetDoctor.doctor_id,
        doctor_type: targetDoctor.doctor_type,
        slot: selectedSlot,
        appointment_date: chosenDate,
        idempotency_key: idempotencyKey,
        sessionToken,
      });
      setLatestResult((prev) => {
        if (!prev) return prev;
        const remainingSlots = booking.booked
          ? (targetDoctor.available_slots || []).filter((s) => s !== selectedSlot)
          : targetDoctor.available_slots || [];
        return {
          ...prev,
          doctor: { ...targetDoctor, available_slots: remainingSlots },
          appointment: booking,
        };
      });
    } catch (err) {
      setApiError(err.message || "Appointment booking failed.");
    } finally {
      setIsBooking(false);
    }
  };

  return (
    <AppShell
      activeTab={activeTab}
      onSelectTab={setActiveTab}
      isOnline={isOnline}
      theme={theme}
      onToggleTheme={toggleTheme}
      onNewChat={handleNewChat}
      showNewChat={timeline.length > 0}
      language={language}
      onChangeLanguage={setLanguage}
      copy={copy}
    >
      {activeTab === "chat" && (
        <>
          <div className="chat-scroll">
            <div className="chat-container">
              {timeline.length === 0 && (
                <WelcomeScreen
                  copy={copy}
                  onSelectPrompt={(prompt) => sendMessageToAgent(prompt)}
                />
              )}

              {timeline.map((msg) => {
                if (msg.sender === "assistant" && !msg.text && isLoading) {
                  return <MessageTypingIndicator key={msg.id} />;
                }
                return (
                  <ChatMessage
                    key={msg.id}
                    sender={msg.sender}
                    text={msg.text}
                    timestamp={msg.timestamp}
                  />
                );
              })}

              {apiError && (
                <div className="alert-box alert-error" role="alert">
                  <span>{apiError}</span>
                  {lastFailedMessage && (
                    <button
                      type="button"
                      className="btn-secondary"
                      style={{ marginLeft: "0.75rem" }}
                      onClick={() => sendMessageToAgent(lastFailedMessage)}
                    >
                      Retry
                    </button>
                  )}
                </div>
              )}

              <div ref={chatEndRef} />
            </div>
          </div>

          {latestResult && (
            <div style={{ padding: "0 0.85rem" }}>
              <div className={`assessment-bar ${latestResult.type === "EMERGENCY" ? "emergency" : ""}`}>
                <span>
                  {latestResult.type === "EMERGENCY"
                    ? "Emergency instructions ready"
                    : latestResult.appointment?.booked
                    ? `Appointment confirmed: ${latestResult.appointment.slot}`
                    : `${latestResult.doctor?.name || "Care Summary"} · ${latestResult.doctor?.available_slots?.length || 0} slots available`}
                </span>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => setAssessmentDrawerOpen(true)}
                >
                  {latestResult.type === "EMERGENCY" ? "View Emergency Steps" : "View Care Summary & Book"}
                </button>
              </div>
            </div>
          )}

          <ChatComposer
            value={composerValue}
            onChange={(val) => {
              setComposerValue(val);
              if (composerError) setComposerError("");
            }}
            onSend={() => sendMessageToAgent(composerValue)}
            onStop={() => abortControllerRef.current?.abort()}
            isSubmitting={isLoading}
            error={composerError}
            placeholder={copy?.composerPlaceholder}
          />

          {latestResult && assessmentDrawerOpen && (
            <div
              className="sheet-backdrop"
              role="dialog"
              aria-modal="true"
              aria-label="Care Summary Drawer"
              onClick={() => setAssessmentDrawerOpen(false)}
            >
              <div className="sheet-panel right" onClick={(e) => e.stopPropagation()}>
                <TriageResult
                  result={latestResult}
                  sessionToken={sessionToken}
                  patientProfile={patientProfile}
                  onSaveProfile={handleSaveProfile}
                  onConfirmBooking={handleConfirmBooking}
                  onRejectDoctor={(doc) => {
                    setAssessmentDrawerOpen(false);
                    sendMessageToAgent(
                      `I don't want ${doc.name} (${doc.doctor_id}). Please show me other eligible doctors.`
                    );
                  }}
                  isBooking={isBooking}
                  onViewAppointments={() => {
                    setAssessmentDrawerOpen(false);
                    setActiveTab("appointments");
                  }}
                  onCloseDrawer={() => setAssessmentDrawerOpen(false)}
                />
              </div>
            </div>
          )}
        </>
      )}

      {activeTab === "appointments" && (
        <div className="page-scroll">
          <MyAppointmentsPage
            sessionToken={sessionToken}
            patientId={patientId}
            isOnline={isOnline}
          />
        </div>
      )}

      {activeTab === "about" && (
        <div className="page-scroll">
          <AboutPanel />
        </div>
      )}
    </AppShell>
  );
}

export default App;
