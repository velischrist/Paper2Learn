import { useEffect, useRef, useState } from "react";
import { Budget, getBudget } from "../api";

const POLL_MS = 5000;
const dollars = (amount: number) => `$${amount.toFixed(2)}`;
type Props = { mock?: boolean; sessionId?: string | null };
type Snapshot = { scope: string | null; budget: Budget };

export default function BudgetStatus({ mock = false, sessionId = null }: Props) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const panel = useRef<HTMLDetailsElement>(null);
  // A previous session's charge must never appear as the current session's usage.
  const budget = snapshot?.scope === sessionId ? snapshot.budget : null;

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    let controller: AbortController | undefined;
    setError(null);

    const refresh = async () => {
      controller = new AbortController();
      try {
        const next = await getBudget(sessionId, controller.signal);
        if (!cancelled) {
          setSnapshot({ scope: sessionId, budget: next });
          setError(null);
        }
      } catch (failure) {
        if (!cancelled) setError((failure as Error).message);
      } finally {
        // Schedule after completion: a slow poll cannot overlap a newer one and
        // later overwrite its cumulative charge with an older response.
        if (!cancelled) timer = window.setTimeout(refresh, POLL_MS);
      }
    };

    void refresh();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      controller?.abort();
    };
  }, [sessionId]);

  useEffect(() => {
    const closeOutside = (event: PointerEvent) => {
      if (panel.current && !panel.current.contains(event.target as Node)) {
        panel.current.open = false;
      }
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, []);

  const capped = budget?.limit_usd != null;
  const headline = budget
    ? capped
      ? `${dollars(budget.spent_usd)} / ${dollars(budget.limit_usd!)}`
      : sessionId
        ? `${dollars(budget.session_spent_usd ?? 0)} this session`
        : `${dollars(budget.spent_usd)} all sessions`
    : error ? "Usage unavailable" : "Usage…";

  return (
    <details className="budget-status" ref={panel} onKeyDown={(event) => {
      if (event.key === "Escape" && panel.current?.open) {
        event.stopPropagation();
        panel.current.open = false;
        panel.current.querySelector("summary")?.focus();
      }
    }}>
      <summary
        aria-label={`API usage: ${headline}${error && budget ? ", last known value" : ""}`}
        title={error && budget ? "Showing last known charges; the latest refresh failed." : undefined}
        className={budget?.blocked ? "budget-blocked" : undefined}
      >
        {headline}{error && budget && <span className="muted"> (stale)</span>}
      </summary>
      <div className="budget-panel">
        <h2>API usage</h2>
        <p className="muted">Confirmed charges accumulate as calls finish.</p>
        {error && (
          <p role="status" className="error">
            {budget ? "Showing last known charges. " : ""}{error}
          </p>
        )}
        {budget && <>
          <dl>
            {sessionId && <div>
              <dt>This session</dt><dd>{dollars(budget.session_spent_usd ?? 0)}</dd>
            </div>}
            <div><dt>All sessions</dt><dd>{dollars(budget.spent_usd)}</dd></div>
            <div><dt>Pending reservations</dt><dd>{dollars(budget.reserved_usd)}</dd></div>
            {sessionId && <div>
              <dt>This session pending</dt><dd>{dollars(budget.session_reserved_usd ?? 0)}</dd>
            </div>}
            <div><dt>App spending cap</dt><dd>{capped ? dollars(budget.limit_usd!) : "None"}</dd></div>
            {capped && <div>
              <dt>Available</dt><dd>{dollars(budget.remaining_usd ?? 0)}</dd>
            </div>}
          </dl>
          {budget.unassigned_spent_usd > 0 && <p className="hint">
            All-session charges include {dollars(budget.unassigned_spent_usd)} from earlier
            or unassigned calls. Those are not counted as this session's spending.
          </p>}
          {(mock || budget.mock) && <p>Mock mode makes no paid calls.</p>}
          {budget.blocked && <p className="error">Paid calls are paused. Your saved work is still available.</p>}
          {budget.uncertain_calls > 0 && <p>Some charges are unknown. Their reservations remain held.</p>}
          <p className="hint">
            Reservations are estimates, separate from confirmed spending.
            {capped
              ? " Set a matching limit on your OpenRouter key for provider-side protection."
              : " This app has no spending cap. An OpenRouter key limit can still apply."}
          </p>
        </>}
      </div>
    </details>
  );
}
