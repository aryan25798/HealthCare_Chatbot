import { useCallback, useEffect, useState } from "react";
import { fetchLogs } from "../services/api";

export function LogsPage() {
  const [logs, setLogs] = useState([]);
  const [patientFilter, setPatientFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadLogs = useCallback(async (filterValue = "") => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchLogs(filterValue);
      setLogs(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || "Unable to load audit logs.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadLogs("");
  }, [loadLogs]);

  const handleFilterSubmit = (event) => {
    event.preventDefault();
    loadLogs(patientFilter);
  };

  return (
    <section className="card" aria-label="Activity Logs">
      <div className="logs-toolbar">
        <div>
          <h2 className="card-title">Audit Logs (Read-Only)</h2>
          <p className="card-subtitle" style={{ marginBottom: 0 }}>
            Sanitized consultation records without full symptom text.
          </p>
        </div>

        <form className="logs-filter" onSubmit={handleFilterSubmit}>
          <input
            type="text"
            className="field-input"
            aria-label="Filter by Patient ID"
            placeholder="Filter by Patient ID..."
            value={patientFilter}
            onChange={(e) => setPatientFilter(e.target.value)}
            style={{ flex: 1, minWidth: "160px" }}
          />
          <button type="submit" className="btn-secondary">
            Filter
          </button>
        </form>
      </div>

      {error && (
        <div className="alert-box alert-error" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <p style={{ color: "var(--text-muted)" }}>Loading audit logs...</p>
      ) : logs.length === 0 ? (
        <p style={{ color: "var(--text-muted)" }}>No consultation log entries found.</p>
      ) : (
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
                  <td>
                    <span className={`badge badge-priority-${entry.priority}`}>
                      {entry.priority}
                    </span>
                  </td>
                  <td>{entry.source_used}</td>
                  <td>{entry.status}</td>
                  <td>{new Date(entry.timestamp).toLocaleString()}</td>
                  <td>{entry.duration_ms} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
