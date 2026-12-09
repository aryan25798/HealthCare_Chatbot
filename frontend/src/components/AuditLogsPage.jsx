import { useCallback, useState } from "react";
import {
  adminCreateHoliday,
  adminCreateKnowledge,
  adminCreateLeave,
  adminCreateSpecialist,
  adminCreateStaff,
  adminDeleteHoliday,
  adminImportGps,
  adminListAiUsage,
  adminListAppointments,
  adminListGps,
  adminListHolidays,
  adminListKnowledge,
  adminListLeaves,
  adminListPatients,
  adminListSpecialists,
  adminListStaff,
  adminOperationalReport,
  adminReconcileGps,
  adminSaveGp,
  adminSyncGps,
  adminToggleGp,
  adminToggleKnowledge,
  adminToggleLeave,
  adminToggleSpecialist,
  adminToggleStaff,
  adminUpdateAppointmentStatus,
  fetchAdminDashboard,
  fetchLogs,
  getApiBaseUrl,
  staffChangePassword,
  staffLogin,
  staffLogout,
} from "../services/api";

const PAGE_SIZE = 25;

export function AuditLogsPage() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [session, setSession] = useState(null); // { token, username, full_name, role, must_change_password }
  const [portalTab, setPortalTab] = useState("overview");

  const [pwdForm, setPwdForm] = useState({ current: "", next: "" });
  const [dashboard, setDashboard] = useState(null);
  const [appointments, setAppointments] = useState([]);
  const [apptFilter, setApptFilter] = useState({ q: "", status: "" });
  const [patients, setPatients] = useState([]);
  const [patientQuery, setPatientQuery] = useState("");

  const [gps, setGps] = useState([]);
  const [reconcile, setReconcile] = useState(null);
  const [newGp, setNewGp] = useState({
    doctor_id: "",
    name: "",
    qualification: "MBBS, MD",
    branch: "Main Campus",
    consultation_fee: 500,
    slot_times: "09:00 AM, 11:30 AM, 04:00 PM",
    description: "",
  });

  const [leaves, setLeaves] = useState([]);
  const [holidays, setHolidays] = useState([]);
  const [newLeave, setNewLeave] = useState({
    doctor_id: "",
    doctor_type: "SPECIALIST",
    start_date: "",
    end_date: "",
    reason: "",
  });
  const [affectedAppts, setAffectedAppts] = useState([]);
  const [newHoliday, setNewHoliday] = useState({ holiday_date: "", branch: "ALL", name: "" });

  const [report, setReport] = useState(null);
  const [logs, setLogs] = useState([]);
  const [patientFilter, setPatientFilter] = useState("");
  const [pageOffset, setPageOffset] = useState(0);

  const [specialists, setSpecialists] = useState([]);
  const [newSpec, setNewSpec] = useState({
    name: "",
    specialty: "cardiology",
    description: "",
    slots: "09:00 AM, 11:00 AM, 03:00 PM",
  });

  const [staffUsers, setStaffUsers] = useState([]);
  const [newStaff, setNewStaff] = useState({
    username: "",
    full_name: "",
    password: "",
    role: "RECEPTIONIST",
  });

  const [aiUsage, setAiUsage] = useState([]);
  const [knowledgeDocs, setKnowledgeDocs] = useState([]);
  const [newDoc, setNewDoc] = useState({
    title: "",
    category: "general",
    content: "",
    verified_by: "",
  });

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadLogs = useCallback(async (token, filterId, offset) => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchLogs(filterId, token, PAGE_SIZE, offset);
      setLogs(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || "Unable to fetch audit logs.");
    } finally {
      setLoading(false);
    }
  }, []);

  const handleLogin = async (e) => {
    e.preventDefault();
    setError("");
    setNotice("");
    setLoading(true);
    try {
      const auth = await staffLogin(username.trim(), password);
      setSession(auth);
      setPassword("");
      setPortalTab("overview");
      if (!auth.must_change_password) {
        setDashboard(await fetchAdminDashboard(auth.token));
      }
    } catch (err) {
      setError(err.message || "Authentication failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = async () => {
    if (session?.token) {
      await staffLogout(session.token);
    }
    setSession(null);
    setDashboard(null);
    setLogs([]);
    setPortalTab("overview");
  };

  const switchPortalTab = async (tab) => {
    setPortalTab(tab);
    setError("");
    setNotice("");
    if (!session?.token) return;
    setLoading(true);
    try {
      if (tab === "overview") {
        setDashboard(await fetchAdminDashboard(session.token));
      } else if (tab === "appointments") {
        setAppointments(await adminListAppointments(session.token, apptFilter));
      } else if (tab === "patients") {
        setPatients(await adminListPatients(session.token, patientQuery));
      } else if (tab === "gps") {
        const [gpRows, rec] = await Promise.all([
          adminListGps(session.token, 50, 0),
          adminReconcileGps(session.token),
        ]);
        setGps(gpRows);
        setReconcile(rec);
      } else if (tab === "specialists") {
        setSpecialists(await adminListSpecialists(session.token, 50, 0));
      } else if (tab === "schedules") {
        const [lv, hol] = await Promise.all([
          adminListLeaves(session.token),
          adminListHolidays(session.token),
        ]);
        setLeaves(lv);
        setHolidays(hol);
      } else if (tab === "reports") {
        setReport(await adminOperationalReport(session.token, "weekly"));
      } else if (tab === "logs") {
        await loadLogs(session.token, patientFilter, 0);
        setPageOffset(0);
      } else if (tab === "staff") {
        setStaffUsers(await adminListStaff(session.token, 50, 0));
      } else if (tab === "ai") {
        setAiUsage(await adminListAiUsage(session.token, 50, 0));
      } else if (tab === "kb") {
        setKnowledgeDocs(await adminListKnowledge(session.token, 50, 0));
      }
    } catch (err) {
      setError(err.message || "Failed to load data.");
    } finally {
      setLoading(false);
    }
  };

  if (!session) {
    return (
      <section className="sheet-section" style={{ maxWidth: "420px", margin: "2rem auto" }} aria-label="Staff Login">
        <h2 style={{ margin: "0 0 0.35rem", fontSize: "1.15rem" }}>Hospital Staff &amp; Admin Sign In</h2>
        <p style={{ margin: "0 0 1rem", fontSize: "0.86rem", color: "var(--text-secondary)" }}>
          Restricted hospital operations portal. Authorized personnel only.
        </p>
        <form onSubmit={handleLogin} style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <div>
            <label htmlFor="staff-username" className="field-label">Username</label>
            <input id="staff-username" type="text" className="field-input" value={username} onChange={(e) => setUsername(e.target.value)} required autoComplete="username" />
          </div>
          <div>
            <label htmlFor="staff-password" className="field-label">Password</label>
            <input id="staff-password" type="password" className="field-input" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
          </div>
          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? "Signing in..." : "Sign In"}
          </button>
        </form>
        {error && <div className="alert-box alert-error" role="alert" style={{ marginTop: "0.85rem" }}>{error}</div>}
      </section>
    );
  }

  if (session.must_change_password) {
    return (
      <section className="sheet-section" style={{ maxWidth: "420px", margin: "2rem auto" }} aria-label="Password Rotation Required">
        <h2 style={{ margin: "0 0 0.35rem", fontSize: "1.15rem" }}>Change Initial Password</h2>
        <p style={{ margin: "0 0 1rem", fontSize: "0.86rem", color: "var(--text-secondary)" }}>
          First-login security policy requires updating your password before accessing hospital records.
        </p>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setError("");
            try {
              await staffChangePassword(session.token, pwdForm.current, pwdForm.next);
              setSession((prev) => ({ ...prev, must_change_password: false }));
              setDashboard(await fetchAdminDashboard(session.token));
            } catch (err) {
              setError(err.message || "Unable to update password.");
            }
          }}
          style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}
        >
          <input type="password" className="field-input" placeholder="Current Password" required value={pwdForm.current} onChange={(e) => setPwdForm((p) => ({ ...p, current: e.target.value }))} />
          <input type="password" className="field-input" placeholder="New Strong Password (min 8 chars)" required minLength={8} value={pwdForm.next} onChange={(e) => setPwdForm((p) => ({ ...p, next: e.target.value }))} />
          <button type="submit" className="btn-primary">Update Password &amp; Continue</button>
        </form>
        {error && <div className="alert-box alert-error" role="alert" style={{ marginTop: "0.85rem" }}>{error}</div>}
      </section>
    );
  }

  const isAdmin = session.role === "ADMIN";
  const isOps = isAdmin || session.role === "RECEPTIONIST" || session.role === "DOCTOR";

  return (
    <section aria-label="Staff & Admin Portal">
      <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", marginBottom: "1rem", paddingBottom: "0.75rem", borderBottom: "1px solid var(--border-subtle)" }}>
        <h2 style={{ margin: 0, fontSize: "1.15rem" }}>
          {session.full_name} <span className="badge badge-neutral">{session.role}</span>
        </h2>
        <button type="button" className="btn-secondary" onClick={handleLogout}>Sign Out</button>
      </div>

      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem", marginBottom: "1rem" }}>
        <button type="button" className={portalTab === "overview" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("overview")}>Overview</button>
        {isOps && (
          <>
            <button type="button" className={portalTab === "appointments" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("appointments")}>Appointments</button>
            <button type="button" className={portalTab === "patients" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("patients")}>Patients</button>
            <button type="button" className={portalTab === "reports" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("reports")}>Reports</button>
          </>
        )}
        <button type="button" className={portalTab === "logs" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("logs")}>Audit Logs</button>
        {isAdmin && (
          <>
            <button type="button" className={portalTab === "gps" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("gps")}>GPs (DB+Excel)</button>
            <button type="button" className={portalTab === "specialists" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("specialists")}>Specialists</button>
            <button type="button" className={portalTab === "schedules" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("schedules")}>Schedules &amp; Leave</button>
            <button type="button" className={portalTab === "staff" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("staff")}>Staff Accounts</button>
            <button type="button" className={portalTab === "ai" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("ai")}>AI Usage</button>
            <button type="button" className={portalTab === "kb" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("kb")}>Hospital KB</button>
          </>
        )}
      </div>

      {notice && <div className="alert-box alert-success" role="status" style={{ marginBottom: "0.85rem" }}>{notice}</div>}
      {error && <div className="alert-box alert-error" role="alert" style={{ marginBottom: "0.85rem" }}>{error}</div>}

      {portalTab === "overview" && dashboard && (
        <div className="table-wrap">
          <table className="logs-table">
            <thead>
              <tr><th>Metric</th><th>Live Count</th><th>Metric</th><th>Live Count</th></tr>
            </thead>
            <tbody>
              <tr><td>Registered Patients</td><td><strong>{dashboard.total_patients}</strong></td><td>Total Doctors (GP + Spec)</td><td><strong>{dashboard.total_doctors}</strong></td></tr>
              <tr><td>General Physicians</td><td><strong>{dashboard.total_general_physicians}</strong></td><td>Specialists</td><td><strong>{dashboard.total_specialists}</strong></td></tr>
              <tr><td>Active Doctors</td><td><strong>{dashboard.active_doctors}</strong></td><td>Unavailable / On Leave Today</td><td><strong>{dashboard.unavailable_doctors}</strong></td></tr>
              <tr><td>Today&apos;s Appointments</td><td><strong>{dashboard.today_appointments}</strong></td><td>Upcoming Appointments</td><td><strong>{dashboard.upcoming_appointments}</strong></td></tr>
              <tr><td>Confirmed</td><td><strong>{dashboard.confirmed_appointments}</strong></td><td>Cancelled</td><td><strong>{dashboard.cancelled_appointments}</strong></td></tr>
              <tr><td>Completed</td><td><strong>{dashboard.completed_appointments}</strong></td><td>No-Show</td><td><strong>{dashboard.no_show_appointments}</strong></td></tr>
            </tbody>
          </table>
        </div>
      )}

      {portalTab === "appointments" && isOps && (
        <div>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setAppointments(await adminListAppointments(session.token, apptFilter));
            }}
            style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", marginBottom: "0.85rem" }}
          >
            <input className="field-input" style={{ maxWidth: "240px" }} placeholder="Search Ref, Patient, Doctor..." value={apptFilter.q} onChange={(e) => setApptFilter((p) => ({ ...p, q: e.target.value }))} />
            <select className="field-input" style={{ maxWidth: "160px" }} value={apptFilter.status} onChange={(e) => setApptFilter((p) => ({ ...p, status: e.target.value }))}>
              <option value="">All Statuses</option>
              <option value="CONFIRMED">CONFIRMED</option>
              <option value="RESCHEDULED">RESCHEDULED</option>
              <option value="COMPLETED">COMPLETED</option>
              <option value="NO_SHOW">NO_SHOW</option>
              <option value="CANCELLED">CANCELLED</option>
            </select>
            <button type="submit" className="btn-primary">Search</button>
          </form>
          <div className="table-wrap">
            <table className="logs-table">
              <thead>
                <tr><th>Ref</th><th>Patient</th><th>Doctor</th><th>Date &amp; Slot</th><th>Status</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {appointments.map((a) => (
                  <tr key={a.id}>
                    <td>{a.booking_ref || a.id}</td>
                    <td>{a.patient_name || a.patient_id}</td>
                    <td>{a.doctor_name} ({a.department})</td>
                    <td>{a.appointment_date || "Today"} · {a.slot}</td>
                    <td>{a.status}</td>
                    <td style={{ display: "flex", gap: "0.3rem" }}>
                      <button type="button" className="btn-secondary" onClick={async () => {
                        await adminUpdateAppointmentStatus(session.token, a.id, { status: "COMPLETED" });
                        setAppointments(await adminListAppointments(session.token, apptFilter));
                      }}>Complete</button>
                      <button type="button" className="btn-secondary" onClick={async () => {
                        await adminUpdateAppointmentStatus(session.token, a.id, { status: "NO_SHOW" });
                        setAppointments(await adminListAppointments(session.token, apptFilter));
                      }}>No-Show</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {portalTab === "patients" && isOps && (
        <div>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setPatients(await adminListPatients(session.token, patientQuery));
            }}
            style={{ display: "flex", gap: "0.5rem", marginBottom: "0.85rem", maxWidth: "420px" }}
          >
            <input className="field-input" placeholder="Search Name, Mobile, Patient ID..." value={patientQuery} onChange={(e) => setPatientQuery(e.target.value)} />
            <button type="submit" className="btn-primary">Search</button>
          </form>
          <div className="table-wrap">
            <table className="logs-table">
              <thead><tr><th>Patient ID</th><th>Name</th><th>Age</th><th>Mobile</th><th>Guardian (Minor)</th></tr></thead>
              <tbody>
                {patients.map((pt) => (
                  <tr key={pt.id}>
                    <td>{pt.patient_id}</td>
                    <td>{pt.full_name}</td>
                    <td>{pt.age ?? pt.date_of_birth ?? "-"}</td>
                    <td>{pt.mobile}</td>
                    <td>{pt.guardian_name || "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {portalTab === "gps" && isAdmin && (
        <div>
          {reconcile && (
            <div className={`alert-box ${reconcile.in_sync ? "alert-success" : "alert-error"}`} style={{ marginBottom: "0.85rem", display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem", alignItems: "center" }}>
              <span>
                <strong>DB ↔ Excel Sync:</strong> DB={reconcile.db_count}, Excel={reconcile.excel_count} · {reconcile.in_sync ? "In Sync" : "Mismatch Detected"}
              </span>
              <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
                <button type="button" className="btn-secondary" onClick={async () => {
                  const res = await adminSyncGps(session.token);
                  setNotice(res.synced ? `Synced ${res.records_processed} GPs to Excel.` : res.error);
                  setReconcile(await adminReconcileGps(session.token));
                }}>Sync DB → Excel</button>
                <a className="btn-secondary" style={{ textDecoration: "none" }} href={`${getApiBaseUrl()}/api/admin/gps/export`} onClick={(e) => {
                  e.preventDefault();
                  fetch(`${getApiBaseUrl()}/api/admin/gps/export`, { headers: { "X-Staff-Token": session.token } })
                    .then((r) => r.blob())
                    .then((blob) => {
                      const url = URL.createObjectURL(blob);
                      const a = document.createElement("a");
                      a.href = url;
                      a.download = "gp_doctors_export.xlsx";
                      a.click();
                      URL.revokeObjectURL(url);
                    });
                }}>Export .xlsx</a>
                <label className="btn-secondary" style={{ cursor: "pointer" }}>
                  Import .xlsx
                  <input type="file" accept=".xlsx" style={{ display: "none" }} onChange={async (e) => {
                    const f = e.target.files?.[0];
                    if (!f) return;
                    const res = await adminImportGps(session.token, f);
                    setNotice(`Imported: ${res.created} created, ${res.updated} updated.`);
                    setGps(await adminListGps(session.token, 50, 0));
                    setReconcile(await adminReconcileGps(session.token));
                  }} />
                </label>
              </div>
            </div>
          )}

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              setError("");
              try {
                const res = await adminSaveGp(session.token, newGp);
                setNotice(res.excel_sync?.synced ? "GP saved to DB and synced to Excel." : (res.excel_sync?.error || "Saved to DB."));
                setNewGp({ doctor_id: "", name: "", qualification: "MBBS, MD", branch: "Main Campus", consultation_fee: 500, slot_times: "09:00 AM, 11:30 AM, 04:00 PM", description: "" });
                setGps(await adminListGps(session.token, 50, 0));
                setReconcile(await adminReconcileGps(session.token));
              } catch (err) {
                setError(err.message || "Failed to save GP.");
              }
            }}
            className="sheet-section"
            style={{ marginBottom: "1rem" }}
          >
            <h3 style={{ margin: "0 0 0.65rem", fontSize: "0.95rem" }}>Add / Update General Physician (DB + Excel)</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: "0.5rem" }}>
              <input className="field-input" placeholder="Doctor ID (e.g. GP101)" required value={newGp.doctor_id} onChange={(e) => setNewGp((p) => ({ ...p, doctor_id: e.target.value }))} />
              <input className="field-input" placeholder="Full Name" required value={newGp.name} onChange={(e) => setNewGp((p) => ({ ...p, name: e.target.value }))} />
              <input className="field-input" placeholder="Qualification" required value={newGp.qualification} onChange={(e) => setNewGp((p) => ({ ...p, qualification: e.target.value }))} />
              <input className="field-input" placeholder="Branch" required value={newGp.branch} onChange={(e) => setNewGp((p) => ({ ...p, branch: e.target.value }))} />
              <input className="field-input" placeholder="Description" required value={newGp.description} onChange={(e) => setNewGp((p) => ({ ...p, description: e.target.value }))} />
            </div>
            <button type="submit" className="btn-primary" style={{ marginTop: "0.65rem" }}>Save &amp; Sync GP</button>
          </form>

          <div className="table-wrap">
            <table className="logs-table">
              <thead><tr><th>ID</th><th>Name</th><th>Branch</th><th>Fee</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {gps.map((gp) => (
                  <tr key={gp.doctor_id}>
                    <td>{gp.doctor_id}</td><td>{gp.name}</td><td>{gp.branch}</td><td>₹{gp.consultation_fee}</td><td>{gp.active ? "Active" : "Inactive"}</td>
                    <td>
                      <button type="button" className="btn-secondary" onClick={async () => {
                        await adminToggleGp(session.token, gp.doctor_id);
                        setGps(await adminListGps(session.token, 50, 0));
                      }}>{gp.active ? "Deactivate" : "Activate"}</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {portalTab === "schedules" && isAdmin && (
        <div style={{ display: "grid", gap: "1rem" }}>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const res = await adminCreateLeave(session.token, newLeave);
              setAffectedAppts(res.affected_appointments || []);
              setNotice("Leave saved.");
              setLeaves(await adminListLeaves(session.token));
            }}
            className="sheet-section"
          >
            <h3 style={{ margin: "0 0 0.65rem", fontSize: "0.95rem" }}>Mark Doctor Unavailable / Leave</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: "0.5rem" }}>
              <input className="field-input" placeholder="Doctor ID (e.g. SP001 or GP001)" required value={newLeave.doctor_id} onChange={(e) => setNewLeave((p) => ({ ...p, doctor_id: e.target.value }))} />
              <select className="field-input" value={newLeave.doctor_type} onChange={(e) => setNewLeave((p) => ({ ...p, doctor_type: e.target.value }))}>
                <option value="SPECIALIST">SPECIALIST</option>
                <option value="GENERAL">GENERAL</option>
              </select>
              <input type="date" className="field-input" required value={newLeave.start_date} onChange={(e) => setNewLeave((p) => ({ ...p, start_date: e.target.value }))} />
              <input type="date" className="field-input" required value={newLeave.end_date} onChange={(e) => setNewLeave((p) => ({ ...p, end_date: e.target.value }))} />
              <input className="field-input" placeholder="Reason" required value={newLeave.reason} onChange={(e) => setNewLeave((p) => ({ ...p, reason: e.target.value }))} />
            </div>
            <button type="submit" className="btn-primary" style={{ marginTop: "0.65rem" }}>Save Leave</button>
          </form>

          {affectedAppts.length > 0 && (
            <div className="alert-box alert-error">
              <strong>Affected Existing Appointments ({affectedAppts.length}):</strong> Staff must contact/reschedule these bookings: {affectedAppts.map((a) => `${a.booking_ref || a.id} (${a.appointment_date} ${a.slot})`).join(", ")}
            </div>
          )}

          <div className="table-wrap">
            <table className="logs-table">
              <thead><tr><th>Doctor</th><th>Dates</th><th>Reason</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {leaves.map((lv) => (
                  <tr key={lv.id}>
                    <td>{lv.doctor_id}</td><td>{lv.start_date} → {lv.end_date}</td><td>{lv.reason}</td><td>{lv.active ? "Active" : "Cleared"}</td>
                    <td><button type="button" className="btn-secondary" onClick={async () => { await adminToggleLeave(session.token, lv.id); setLeaves(await adminListLeaves(session.token)); }}>{lv.active ? "Clear" : "Restore"}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await adminCreateHoliday(session.token, newHoliday);
              setNewHoliday({ holiday_date: "", branch: "ALL", name: "" });
              setHolidays(await adminListHolidays(session.token));
            }}
            className="sheet-section"
          >
            <h3 style={{ margin: "0 0 0.65rem", fontSize: "0.95rem" }}>Hospital Holidays</h3>
            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
              <input type="date" className="field-input" style={{ maxWidth: "180px" }} required value={newHoliday.holiday_date} onChange={(e) => setNewHoliday((p) => ({ ...p, holiday_date: e.target.value }))} />
              <input className="field-input" style={{ maxWidth: "150px" }} placeholder="Branch (ALL)" value={newHoliday.branch} onChange={(e) => setNewHoliday((p) => ({ ...p, branch: e.target.value }))} />
              <input className="field-input" style={{ maxWidth: "240px" }} placeholder="Holiday Name" required value={newHoliday.name} onChange={(e) => setNewHoliday((p) => ({ ...p, name: e.target.value }))} />
              <button type="submit" className="btn-primary">Add Holiday</button>
            </div>
            {holidays.length > 0 && (
              <ul style={{ marginTop: "0.65rem", paddingLeft: "1.1rem", fontSize: "0.85rem" }}>
                {holidays.map((h) => (
                  <li key={h.id}>
                    {h.holiday_date} ({h.branch}) — {h.name}{" "}
                    <button type="button" className="btn-secondary" style={{ fontSize: "0.75rem", padding: "0.1rem 0.4rem" }} onClick={async () => { await adminDeleteHoliday(session.token, h.id); setHolidays(await adminListHolidays(session.token)); }}>Remove</button>
                  </li>
                ))}
              </ul>
            )}
          </form>
        </div>
      )}

      {portalTab === "reports" && isOps && report && (
        <div className="sheet-section">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
            <h3 style={{ margin: 0, fontSize: "0.98rem" }}>Operational Summary ({report.period})</h3>
            <select className="field-input" style={{ maxWidth: "150px" }} value={report.period} onChange={async (e) => setReport(await adminOperationalReport(session.token, e.target.value))}>
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
            </select>
          </div>
          <div className="table-wrap">
            <table className="logs-table">
              <thead><tr><th>Department</th><th>Appointments</th></tr></thead>
              <tbody>
                {(report.by_department || []).map((d) => (
                  <tr key={d.department}><td>{d.department}</td><td>{d.count}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {portalTab === "logs" && (
        <div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setPageOffset(0);
              loadLogs(session.token, patientFilter, 0);
            }}
            style={{ display: "flex", gap: "0.5rem", marginBottom: "0.85rem", maxWidth: "420px" }}
          >
            <input type="text" className="field-input" aria-label="Filter by Patient ID" placeholder="Filter by Patient ID..." value={patientFilter} onChange={(e) => setPatientFilter(e.target.value)} />
            <button type="submit" className="btn-primary">Filter</button>
          </form>
          <div className="table-wrap">
            <table className="logs-table">
              <thead><tr><th>Patient ID</th><th>Route</th><th>Priority</th><th>Source</th><th>Status</th><th>Timestamp</th><th>Duration</th></tr></thead>
              <tbody>
                {logs.map((entry) => (
                  <tr key={entry.id}>
                    <td>{entry.patient_id}</td><td>{entry.route}</td><td><span className={`badge badge-priority-${entry.priority}`}>{entry.priority}</span></td><td>{entry.source_used}</td><td>{entry.status}</td><td>{new Date(entry.timestamp).toLocaleString()}</td><td>{entry.duration_ms} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.85rem" }}>
            <button type="button" className="btn-secondary" disabled={pageOffset === 0 || loading} onClick={() => { const next = Math.max(0, pageOffset - PAGE_SIZE); setPageOffset(next); loadLogs(session.token, patientFilter, next); }}>Previous</button>
            <button type="button" className="btn-secondary" disabled={logs.length < PAGE_SIZE || loading} onClick={() => { const next = pageOffset + PAGE_SIZE; setPageOffset(next); loadLogs(session.token, patientFilter, next); }}>Next</button>
          </div>
        </div>
      )}

      {portalTab === "specialists" && isAdmin && (
        <div>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await adminCreateSpecialist(session.token, {
                name: newSpec.name,
                specialty: newSpec.specialty,
                description: newSpec.description,
                available_slots: newSpec.slots.split(",").map((s) => s.trim()).filter(Boolean),
              });
              setNewSpec({ name: "", specialty: "cardiology", description: "", slots: "09:00 AM, 11:00 AM, 03:00 PM" });
              setSpecialists(await adminListSpecialists(session.token, 50, 0));
            }}
            className="sheet-section"
            style={{ marginBottom: "1rem" }}
          >
            <h3 style={{ margin: "0 0 0.65rem", fontSize: "0.95rem" }}>Add Specialist</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "0.5rem" }}>
              <input className="field-input" placeholder="Doctor Name" required value={newSpec.name} onChange={(e) => setNewSpec((p) => ({ ...p, name: e.target.value }))} />
              <select className="field-input" value={newSpec.specialty} onChange={(e) => setNewSpec((p) => ({ ...p, specialty: e.target.value }))}>
                <option value="cardiology">cardiology</option>
                <option value="dermatology">dermatology</option>
                <option value="orthopedics">orthopedics</option>
                <option value="neurology">neurology</option>
                <option value="ENT">ENT</option>
                <option value="gastroenterology">gastroenterology</option>
                <option value="pediatrics">pediatrics</option>
              </select>
              <input className="field-input" placeholder="Description" required value={newSpec.description} onChange={(e) => setNewSpec((p) => ({ ...p, description: e.target.value }))} />
              <input className="field-input" placeholder="Slots (comma separated)" required value={newSpec.slots} onChange={(e) => setNewSpec((p) => ({ ...p, slots: e.target.value }))} />
            </div>
            <button type="submit" className="btn-primary" style={{ marginTop: "0.65rem" }}>Add Specialist</button>
          </form>
          <div className="table-wrap">
            <table className="logs-table">
              <thead><tr><th>ID</th><th>Name</th><th>Specialty</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {specialists.map((sp) => (
                  <tr key={sp.id}>
                    <td>SP{String(sp.id).padStart(3, "0")}</td><td>{sp.name}</td><td>{sp.specialty}</td><td>{sp.active ? "Active" : "Inactive"}</td>
                    <td><button type="button" className="btn-secondary" onClick={async () => { await adminToggleSpecialist(session.token, sp.id); setSpecialists(await adminListSpecialists(session.token, 50, 0)); }}>{sp.active ? "Deactivate" : "Activate"}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {portalTab === "staff" && isAdmin && (
        <div>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await adminCreateStaff(session.token, newStaff);
              setNewStaff({ username: "", full_name: "", password: "", role: "RECEPTIONIST" });
              setStaffUsers(await adminListStaff(session.token, 50, 0));
            }}
            className="sheet-section"
            style={{ marginBottom: "1rem" }}
          >
            <h3 style={{ margin: "0 0 0.65rem", fontSize: "0.95rem" }}>Create Staff Account</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: "0.5rem" }}>
              <input className="field-input" placeholder="Username" required value={newStaff.username} onChange={(e) => setNewStaff((p) => ({ ...p, username: e.target.value }))} />
              <input className="field-input" placeholder="Full Name" required value={newStaff.full_name} onChange={(e) => setNewStaff((p) => ({ ...p, full_name: e.target.value }))} />
              <input type="password" className="field-input" placeholder="Password (min 8 chars)" required minLength={8} value={newStaff.password} onChange={(e) => setNewStaff((p) => ({ ...p, password: e.target.value }))} />
              <select className="field-input" value={newStaff.role} onChange={(e) => setNewStaff((p) => ({ ...p, role: e.target.value }))}>
                <option value="RECEPTIONIST">RECEPTIONIST</option>
                <option value="DOCTOR">DOCTOR</option>
                <option value="STAFF">STAFF</option>
                <option value="ADMIN">ADMIN</option>
              </select>
            </div>
            <button type="submit" className="btn-primary" style={{ marginTop: "0.65rem" }}>Create User</button>
          </form>
          <div className="table-wrap">
            <table className="logs-table">
              <thead><tr><th>Username</th><th>Full Name</th><th>Role</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {staffUsers.map((u) => (
                  <tr key={u.id}>
                    <td>{u.username}</td><td>{u.full_name}</td><td>{u.role}</td><td>{u.active ? "Active" : "Disabled"}</td>
                    <td>{u.username !== session.username && (<button type="button" className="btn-secondary" onClick={async () => { await adminToggleStaff(session.token, u.id); setStaffUsers(await adminListStaff(session.token, 50, 0)); }}>{u.active ? "Disable" : "Enable"}</button>)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {portalTab === "ai" && isAdmin && (
        <div className="table-wrap">
          <table className="logs-table">
            <thead><tr><th>Provider</th><th>Model</th><th>Prompt Tokens</th><th>Completion Tokens</th><th>Latency</th><th>Success</th><th>Timestamp</th></tr></thead>
            <tbody>
              {aiUsage.map((row) => (
                <tr key={row.id}><td>{row.provider}</td><td>{row.model}</td><td>{row.prompt_tokens}</td><td>{row.completion_tokens}</td><td>{row.duration_ms} ms</td><td>{row.success ? "OK" : "FAILED"}</td><td>{new Date(row.timestamp).toLocaleString()}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {portalTab === "kb" && isAdmin && (
        <div>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              await adminCreateKnowledge(session.token, newDoc);
              setNewDoc({ title: "", category: "general", content: "", verified_by: "" });
              setKnowledgeDocs(await adminListKnowledge(session.token, 50, 0));
            }}
            className="sheet-section"
            style={{ marginBottom: "1rem" }}
          >
            <h3 style={{ margin: "0 0 0.65rem", fontSize: "0.95rem" }}>Publish Verified Hospital Knowledge</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "0.5rem" }}>
              <input className="field-input" placeholder="Article Title" required value={newDoc.title} onChange={(e) => setNewDoc((p) => ({ ...p, title: e.target.value }))} />
              <select className="field-input" value={newDoc.category} onChange={(e) => setNewDoc((p) => ({ ...p, category: e.target.value }))}>
                <option value="general">general</option>
                <option value="departments">departments</option>
                <option value="diagnostics">diagnostics</option>
                <option value="preparation">preparation</option>
                <option value="insurance">insurance</option>
                <option value="visiting">visiting</option>
              </select>
              <input className="field-input" placeholder="Verified By" required value={newDoc.verified_by} onChange={(e) => setNewDoc((p) => ({ ...p, verified_by: e.target.value }))} />
              <input className="field-input" placeholder="Policy / Prep Content" required value={newDoc.content} onChange={(e) => setNewDoc((p) => ({ ...p, content: e.target.value }))} />
            </div>
            <button type="submit" className="btn-primary" style={{ marginTop: "0.65rem" }}>Publish Article</button>
          </form>
          <div className="table-wrap">
            <table className="logs-table">
              <thead><tr><th>ID</th><th>Title</th><th>Category</th><th>Verified By</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {knowledgeDocs.map((doc) => (
                  <tr key={doc.id}>
                    <td>{doc.id}</td><td>{doc.title}</td><td>{doc.category}</td><td>{doc.verified_by}</td><td>{doc.active ? "Active" : "Archived"}</td>
                    <td><button type="button" className="btn-secondary" onClick={async () => { await adminToggleKnowledge(session.token, doc.id); setKnowledgeDocs(await adminListKnowledge(session.token, 50, 0)); }}>{doc.active ? "Archive" : "Activate"}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
