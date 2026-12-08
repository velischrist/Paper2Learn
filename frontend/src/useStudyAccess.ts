import { useEffect, useState } from "react";

export type StudyAccess = {
  bound: boolean;
  active: boolean;
  reason: string;
  remaining_seconds: number | null;
  deadline: string | null;
  server_now: string;
  return_url: string | null;
};

export function studyReturnUrl(value: string | null | undefined) {
  if (!value) return null;
  try {
    const url = new URL(value);
    if (url.protocol !== "http:" || !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)
        || !url.port || url.username || url.password || url.search || url.hash
        || (url.pathname !== "/" && url.pathname !== "")) return null;
    return url.origin + "/";
  } catch { return null; }
}

export function clockText(seconds: number) {
  const value = Math.max(0, Math.ceil(seconds));
  return `${Math.floor(value / 60)}:${String(value % 60).padStart(2, "0")}`;
}

type Snapshot = { id: string | null; status: StudyAccess | null; unavailable: boolean; remaining: number };

/** Unknown and inaccessible study state never displays a cached learning page. */
export default function useStudyAccess(sessionId: string | null) {
  const [snapshot, setSnapshot] = useState<Snapshot>({ id: null, status: null, unavailable: false, remaining: 0 });
  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    let current: StudyAccess | null = null;
    let deadline = Infinity;
    let terminal = false;
    let checking = false;
    let poll: number | undefined;
    let controller: AbortController | undefined;
    const publish = (unavailable = false) => {
      if (cancelled) return;
      const remaining = Math.max(0, (deadline - performance.now()) / 1000);
      if (current?.bound && current.active && remaining <= 0) {
        terminal = true;
        current = { ...current, active: false, reason: "expired", remaining_seconds: 0 };
      }
      setSnapshot({ id: sessionId, status: current, unavailable, remaining: Number.isFinite(remaining) ? remaining : 0 });
    };
    const check = async () => {
      if (cancelled || checking || terminal) return;
      checking = true;
      const requestedAt = performance.now();
      controller = new AbortController();
      const timeout = window.setTimeout(() => controller?.abort(), 4000);
      try {
        const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}/study-status`, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error("Study status unavailable");
        const next: StudyAccess = await response.json();
        if (typeof next.bound !== "boolean" || typeof next.active !== "boolean"
            || (next.bound && next.active && (typeof next.remaining_seconds !== "number" || !Number.isFinite(next.remaining_seconds)))) {
          throw new Error("Study status invalid");
        }
        if (cancelled || terminal) return;
        current = next;
        if (current.bound && current.active) {
          // Anchor to server time, then use a monotonic browser clock. Changing the
          // laptop clock cannot extend the session; fresh polls can only shorten it.
          deadline = Math.min(deadline, requestedAt + Math.max(0, next.remaining_seconds!) * 1000);
        }
        if (current.bound && ["expired", "finished"].includes(current.reason)) terminal = true;
        publish();
      } catch {
        if (!cancelled && !terminal) publish(true);
      } finally {
        clearTimeout(timeout);
        checking = false;
        if (!cancelled && !terminal && current?.bound !== false) poll = window.setTimeout(check, 1000);
      }
    };
    const wake = () => {
      if (document.visibilityState === "hidden" || current?.bound === false || terminal) return;
      // Some operating systems pause the monotonic clock while asleep. Hide the
      // content until the authoritative deadline is checked when returning.
      publish(true);
      clearTimeout(poll);
      void check();
    };
    setSnapshot({ id: sessionId, status: null, unavailable: false, remaining: 0 });
    void check();
    const ticking = window.setInterval(() => {
      if (!current?.bound || !current.active) return;
      const remaining = Math.max(0, (deadline - performance.now()) / 1000);
      if (remaining <= 0) publish();
      else setSnapshot(previous => previous.id === sessionId ? { ...previous, remaining } : previous);
    }, 200);
    window.addEventListener("focus", wake);
    window.addEventListener("pageshow", wake);
    document.addEventListener("visibilitychange", wake);
    return () => {
      cancelled = true;
      controller?.abort();
      clearInterval(ticking);
      clearTimeout(poll);
      window.removeEventListener("focus", wake);
      window.removeEventListener("pageshow", wake);
      document.removeEventListener("visibilitychange", wake);
    };
  }, [sessionId]);

  const current = snapshot.id === sessionId ? snapshot : { id: sessionId, status: null, unavailable: false, remaining: 0 };
  const allowed = !sessionId || Boolean(current.status && !current.unavailable && (!current.status.bound || current.status.active));
  return { ...current, allowed, returnUrl: studyReturnUrl(current.status?.return_url) };
}
