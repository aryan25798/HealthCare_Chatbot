import { useCallback, useState } from "react";
import {
  adminCreateKnowledge,
  adminCreateSpecialist,
  adminCreateStaff,
  adminListAiUsage,
  adminListKnowledge,
  adminListSpecialists,
  adminListStaff,
  adminToggleKnowledge,
  adminToggleSpecialist,
  adminToggleStaff,
  fetchLogs,
  staffLogin,
  staffLogout,
} from "../services/api";

const PAGE_SIZE = 25;

export function AuditLogsPage() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [session, setSession] = useState(null); // { token, username, full_name, role }
  const [portalTab, setPortalTab] = useState("logs"); // logs | specialists | staff | ai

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
    role: "STAFF",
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

  const loadLogs = useCallback(async (tok, filterVal, offsetVal) => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchLogs(filterVal, tok, PAGE_SIZE, offsetVal);
      setLogs(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || "Unable to load audit logs.");
    } finally {
      setLoading(false);
    }
  }, []);

  const handleLogin = async (event) => {
    event.preventDefault();
    if (!username.trim() || !password) {
      setError("Username and password are required.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const auth = await staffLogin(username.trim(), password);
      setSession(auth);
      setPassword("");
      setPageOffset(0);
      await loadLogs(auth.token, "", 0);
    } catch (err) {
      setError(err.message || "Authentication failed.");
      setLoading(false);
    }
  };

  const handleLogout = async () => {
    if (session?.token) {
      await staffLogout(session.token);
    }
    setSession(null);
    setLogs([]);
    setSpecialists([]);
    setStaffUsers([]);
    setAiUsage([]);
    setPortalTab("logs");
  };

  const switchPortalTab = async (tab) => {
    setPortalTab(tab);
    setError("");
    if (!session?.token) return;
    setLoading(true);
    try {
      if (tab === "logs") {
        await loadLogs(session.token, patientFilter, 0);
        setPageOffset(0);
      } else if (tab === "specialists") {
        setSpecialists(await adminListSpecialists(session.token, 50, 0));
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

  const handleAddSpecialist = async (e) => {
    e.preventDefault();
    if (!session?.token) return;
    setError("");
    try {
      await adminCreateSpecialist(session.token, {
        name: newSpec.name,
        specialty: newSpec.specialty,
        description: newSpec.description,
        available_slots: newSpec.slots.split(",").map((s) => s.trim()).filter(Boolean),
      });
      setNewSpec({ name: "", specialty: "cardiology", description: "", slots: "09:00 AM, 11:00 AM" });
      setSpecialists(await adminListSpecialists(session.token, 50, 0));
    } catch (err) {
      setError(err.message || "Failed to create specialist.");
    }
  };

  const handleAddStaff = async (e) => {
    e.preventDefault();
    if (!session?.token) return;
    setError("");
    try {
      await adminCreateStaff(session.token, newStaff);
      setNewStaff({ username: "", full_name: "", password: "", role: "STAFF" });
      setStaffUsers(await adminListStaff(session.token, 50, 0));
    } catch (err) {
      setError(err.message || "Failed to create staff user.");
    }
  };

  if (!session) {
    return (
      <section aria-label="Staff & Admin Login">
        <h2 style={{ margin: "0 0 0.25rem", fontSize: "1.2rem" }}>Staff &amp; Admin Sign In</h2>
        <p style={{ margin: "0 0 1rem", fontSize: "0.86rem", color: "var(--text-secondary)" }}>
          Restricted hospital portal. Authorized staff and administrators only.
        </p>

        <form onSubmit={handleLogin} style={{ maxWidth: "380px", display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <div>
            <label htmlFor="staff-username" style={{ fontSize: "0.82rem", fontWeight: 600 }}>
              Username
            </label>
            <input
              id="staff-username"
              type="text"
              className="field-input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Enter username"
            />
          </div>
          <div>
            <label htmlFor="staff-password" style={{ fontSize: "0.82rem", fontWeight: 600 }}>
              Password
            </label>
            <input
              id="staff-password"
              type="password"
              className="field-input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter password"
            />
          </div>
          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? "Signing in..." : "Sign In"}
          </button>
        </form>

        {error && (
          <div className="alert-box alert-error" role="alert" style={{ marginTop: "0.85rem", maxWidth: "380px" }}>
            {error}
          </div>
        )}
      </section>
    );
  }

  const isAdmin = session.role === "ADMIN";

  return (
    <section aria-label="Staff & Admin Portal">
      <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: "0.75rem", marginBottom: "1rem", paddingBottom: "0.75rem", borderBottom: "1px solid var(--border-subtle)" }}>
        <div>
          <h2 style={{ margin: 0, fontSize: "1.15rem" }}>
            {session.full_name} <span className="badge badge-neutral">{session.role}</span>
          </h2>
        </div>
        <button type="button" className="btn-secondary" onClick={handleLogout}>
          Sign Out
        </button>
      </div>

      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem", marginBottom: "1rem" }}>
        <button type="button" className={portalTab === "logs" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("logs")}>
          Audit Logs
        </button>
        {isAdmin && (
          <>
            <button type="button" className={portalTab === "specialists" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("specialists")}>
              Specialists
            </button>
            <button type="button" className={portalTab === "staff" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("staff")}>
              Staff Accounts
            </button>
            <button type="button" className={portalTab === "ai" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("ai")}>
              AI Usage
            </button>
            <button type="button" className={portalTab === "kb" ? "btn-primary" : "btn-secondary"} onClick={() => switchPortalTab("kb")}>
              Hospital KB
            </button>
          </>
        )}
      </div>

      {error && (
        <div className="alert-box alert-error" role="alert" style={{ marginBottom: "0.85rem" }}>
          {error}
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
            <input
              type="text"
              className="field-input"
              aria-label="Filter by Patient ID"
              placeholder="Filter by Patient ID..."
              value={patientFilter}
              onChange={(e) => setPatientFilter(e.target.value)}
            />
            <button type="submit" className="btn-primary">Filter</button>
          </form>

          <div className="table-wrap">
            <table className="logs-table">
              <thead>
                <tr>
                  <th>Patient ID</th>
                  <th>Route</th>
                  <th>Priority</th>
                  <th>Source</th>
                  <th>Status</th>
                  <th>Timestamp</th>
                  <th>Duration</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((entry) => (
                  <tr key={entry.id}>
                    <td>{entry.patient_id}</td>
                    <td>{entry.route}</td>
                    <td><span className={`badge badge-priority-${entry.priority}`}>{entry.priority}</span></td>
                    <td>{entry.source_used}</td>
                    <td>{entry.status}</td>
                    <td>{new Date(entry.timestamp).toLocaleString()}</td>
                    <td>{entry.duration_ms} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div style={{ display: "flex", gap: "0.5rem", marginTop: "0.85rem" }}>
            <button
              type="button"
              className="btn-secondary"
              disabled={pageOffset === 0 || loading}
              onClick={() => {
                const next = Math.max(0, pageOffset - PAGE_SIZE);
                setPageOffset(next);
                loadLogs(session.token, patientFilter, next);
              }}
            >
              Previous
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={logs.length < PAGE_SIZE || loading}
              onClick={() => {
                const next = pageOffset + PAGE_SIZE;
                setPageOffset(next);
                loadLogs(session.token, patientFilter, next);
              }}
            >
              Next
            </button>
          </div>
        </div>
      )}

      {portalTab === "specialists" && isAdmin && (
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <form onSubmit={handleAddSpecialist} style={{ display: "grid", gap: "0.5rem", maxWidth: "520px" }}>
            <input className="field-input" placeholder="Doctor Name" value={newSpec.name} onChange={(e) => setNewSpec({ ...newSpec, name: e.target.value })} required />
            <select className="field-input" value={newSpec.specialty} onChange={(e) => setNewSpec({ ...newSpec, specialty: e.target.value })}>
              {["cardiology", "dermatology", "orthopedics", "neurology", "ENT", "gastroenterology", "pediatrics"].map((sp) => (
                <option key={sp} value={sp}>{sp}</option>
              ))}
            </select>
            <input className="field-input" placeholder="Description" value={newSpec.description} onChange={(e) => setNewSpec({ ...newSpec, description: e.target.value })} required />
            <input className="field-input" placeholder="Comma-separated slots" value={newSpec.slots} onChange={(e) => setNewSpec({ ...newSpec, slots: e.target.value })} required />
            <button type="submit" className="btn-primary">Add Specialist</button>
          </form>

          <div className="table-wrap">
            <table className="logs-table">
              <thead>
                <tr><th>ID</th><th>Name</th><th>Specialty</th><th>Active</th><th>Action</th></tr>
              </thead>
              <tbody>
                {specialists.map((s) => (
                  <tr key={s.id}>
                    <td>SP{String(s.id).padStart(3, "0")}</td>
                    <td>{s.name}</td>
                    <td>{s.specialty}</td>
                    <td>{s.active ? "Active" : "Inactive"}</td>
                    <td>
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={async () => {
                          await adminToggleSpecialist(session.token, s.id);
                          setSpecialists(await adminListSpecialists(session.token, 50, 0));
                        }}
                      >
                        {s.active ? "Deactivate" : "Activate"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {portalTab === "staff" && isAdmin && (
        <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <form onSubmit={handleAddStaff} style={{ display: "grid", gap: "0.5rem", maxWidth: "460px" }}>
            <input className="field-input" placeholder="Username" value={newStaff.username} onChange={(e) => setNewStaff({ ...newStaff, username: e.target.value })} required />
            <input className="field-input" placeholder="Full Name" value={newStaff.full_name} onChange={(e) => setNewStaff({ ...newStaff, full_name: e.target.value })} required />
            <input className="field-input" type="password" placeholder="Password (min 8 chars)" value={newStaff.password} onChange={(e) => setNewStaff({ ...newStaff, password: e.target.value })} required />
            <select className="field-input" value={newStaff.role} onChange={(e) => setNewStaff({ ...newStaff, role: e.target.value })}>
              <option value="STAFF">STAFF</option>
              <option value="ADMIN">ADMIN</option>
            </select>
            <button type="submit" className="btn-primary">Create Staff Account</button>
          </form>

          <div className="table-wrap">
            <table className="logs-table">
              <thead>
                <tr><th>Username</th><th>Name</th><th>Role</th><th>Status</th><th>Action</th></tr>
              </thead>
              <tbody>
                {staffUsers.map((u) => (
                  <tr key={u.id}>
                    <td>{u.username}</td>
                    <td>{u.full_name}</td>
                    <td>{u.role}</td>
                    <td>{u.active ? "Active" : "Disabled"}</td>
                    <td>
                      {u.username !== session.username && (
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={async () => {
                            await adminToggleStaff(session.token, u.id);
                            setStaffUsers(await adminListStaff(session.token, 50, 0));
                          }}
                        >
                          {u.active ? "Disable" : "Enable"}
                        </button>
                      )}
                    </td>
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
            <thead>
              <tr><th>Provider</th><th>Model</th><th>Prompt Tokens</th><th>Completion Tokens</th><th>Latency</th><th>Success</th><th>Timestamp</th></tr>
            </thead>
            <tbody>
              {aiUsage.map((row) => (
                <tr key={row.id}>
                  <td>{row.provider}</td>
                  <td>{row.model}</td>
                  <td>{row.prompt_tokens}</td>
                  <td>{row.completion_tokens}</td>
                  <td>{row.duration_ms} ms</td>
                  <td>{row.success ? "OK" : "FAILED"}</td>
                  <td>{new Date(row.timestamp).toLocaleString()}</td>
                </tr>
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
              if (!session?.token) return;
              setError("");
              try {
                await adminCreateKnowledge(session.token, newDoc);
                setNewDoc({ title: "", category: "general", content: "", verified_by: "" });
                setKnowledgeDocs(await adminListKnowledge(session.token, 50, 0));
              } catch (err) {
                setError(err.message || "Failed to publish knowledge article.");
              }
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
              <input className="field-input" placeholder="Verified By (e.g. Chief Medical Officer)" required value={newDoc.verified_by} onChange={(e) => setNewDoc((p) => ({ ...p, verified_by: e.target.value }))} />
              <input className="field-input" placeholder="Policy / Prep Content" required value={newDoc.content} onChange={(e) => setNewDoc((p) => ({ ...p, content: e.target.value }))} />
            </div>
            <button type="submit" className="btn-primary" style={{ marginTop: "0.65rem" }}>Publish Article</button>
          </form>

          <div className="table-wrap">
            <table className="logs-table">
              <thead>
                <tr><th>ID</th><th>Title</th><th>Category</th><th>Verified By</th><th>Status</th><th>Action</th></tr>
              </thead>
              <tbody>
                {knowledgeDocs.map((doc) => (
                  <tr key={doc.id}>
                    <td>{doc.id}</td>
                    <td>{doc.title}</td>
                    <td>{doc.category}</td>
                    <td>{doc.verified_by}</td>
                    <td>{doc.active ? "Active" : "Archived"}</td>
                    <td>
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={async () => {
                          await adminToggleKnowledge(session.token, doc.id);
                          setKnowledgeDocs(await adminListKnowledge(session.token, 50, 0));
                        }}
                      >
                        {doc.active ? "Archive" : "Activate"}
                      </button>
                    </td>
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
