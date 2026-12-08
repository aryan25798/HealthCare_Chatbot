import { useCallback, useEffect, useState } from "react";
import { checkHealth } from "../services/api";

export function useConnectivity() {
  const [browserOnline, setBrowserOnline] = useState(
    typeof navigator !== "undefined" ? navigator.onLine : true
  );
  const [backendReachable, setBackendReachable] = useState(true);
  const [llmEnabled, setLlmEnabled] = useState(false);

  const probeBackend = useCallback(async () => {
    if (typeof navigator !== "undefined" && !navigator.onLine) {
      setBrowserOnline(false);
    }
    try {
      const health = await checkHealth();
      setBackendReachable(true);
      setLlmEnabled(Boolean(health?.llm_enabled));
    } catch {
      setBackendReachable(false);
      setLlmEnabled(false);
    }
  }, []);

  useEffect(() => {
    const handleOnline = () => {
      setBrowserOnline(true);
      probeBackend();
    };
    const handleOffline = () => {
      setBrowserOnline(false);
      setLlmEnabled(false);
    };

    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    probeBackend();

    const intervalId = window.setInterval(probeBackend, 30000);
    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
      window.clearInterval(intervalId);
    };
  }, [probeBackend]);

  const isOnline = browserOnline && backendReachable;
  return {
    isOnline,
    browserOnline,
    backendReachable,
    llmEnabled,
    probeBackend,
  };
}
