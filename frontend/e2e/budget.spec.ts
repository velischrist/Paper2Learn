import { expect, Page, test } from "@playwright/test";
import type { Budget, Session } from "../src/api";

const badge = (page: Page) => page.locator(".budget-status summary");

function usage(changes: Partial<Budget> = {}): Budget {
  return {
    limit_usd: 5, spent_usd: 0.2, reserved_usd: 0,
    remaining_usd: 4.8, blocked: false, call_count: 1,
    uncertain_calls: 0, mock: true, session_id: null,
    session_spent_usd: null, session_reserved_usd: null,
    unassigned_spent_usd: 0,
    ...changes,
  };
}

function session(id: string): Session {
  return {
    id, status: "ready", error: null, mock: true, filename: "paper.pdf",
    page_count: 1, background: "", messages: [], chat_status: "idle",
    chat_error: null, visuals: [], quizzes: [], feedback: null,
    guide: {
      paper_title: "A paper for the usage display",
      summary: [{ text: "A short explanation.", source_ids: [] }],
      glossary: [], learning_objectives: ["Understand the idea"], limitations: [],
      argument_nodes: [
        { id: "problem", label: "Problem", detail: "The problem.", source_ids: [] },
        { id: "result", label: "Result", detail: "The result.", source_ids: [] },
      ],
      argument_edges: [{ source: "problem", target: "result", label: "leads to" }],
    },
  };
}

test("confirmed cumulative spending stays steady when reservations change", async ({ page }) => {
  await page.clock.install();
  const snapshots = [
    usage({ reserved_usd: 1.5, remaining_usd: 3.3 }),
    usage({ reserved_usd: 0.5, remaining_usd: 4.3 }),
    usage({ spent_usd: 0.3, remaining_usd: 4.7 }),
  ];
  let snapshot = snapshots[0];
  await page.route("**/api/budget**", (route) => route.fulfill({
    json: snapshot,
  }));
  await page.goto("/");
  await expect(badge(page)).toHaveText("$0.20 / $5.00");
  await badge(page).click();
  const pending = page.locator(".budget-panel dt", { hasText: "Pending reservations" }).locator("+ dd");
  await expect(pending).toHaveText("$1.50");
  snapshot = snapshots[1];
  await page.clock.fastForward(5000);
  await expect(pending).toHaveText("$0.50");
  await expect(badge(page)).toHaveText("$0.20 / $5.00");
  snapshot = snapshots[2];
  await page.clock.fastForward(5000);
  await expect(badge(page)).toHaveText("$0.30 / $5.00");
  await expect(pending).toHaveText("$0.00");
});

test("a failed usage refresh keeps the last confirmed amount until recovery", async ({ page }) => {
  await page.clock.install();
  let failing = false;
  let spent = 0.42;
  await page.route("**/api/budget**", (route) => {
    return failing
      ? route.fulfill({ status: 503, json: { detail: "Temporarily unavailable." } })
      : route.fulfill({ json: usage({ spent_usd: spent }) });
  });
  await page.goto("/");
  await expect(badge(page)).toHaveText("$0.42 / $5.00");
  await badge(page).click();
  failing = true;
  await page.clock.fastForward(5000);
  await expect(badge(page)).toHaveText("$0.42 / $5.00 (stale)");
  await expect(page.getByRole("status")).toContainText("Showing last known charges.");
  failing = false;
  spent = 0.45;
  await page.clock.fastForward(5000);
  await expect(badge(page)).toHaveText("$0.45 / $5.00");
});

test("uncapped usage shows the active session with global totals in details", async ({ page }) => {
  const scopes: Array<string | null> = [];
  await page.route("**/api/sessions/*", (route) => route.fulfill({
    json: session(new URL(route.request().url()).pathname.split("/").at(-1)!),
  }));
  await page.route("**/api/budget**", (route) => {
    const id = new URL(route.request().url()).searchParams.get("session_id");
    scopes.push(id);
    return route.fulfill({ json: usage({
      limit_usd: null, remaining_usd: null, spent_usd: 3.4,
      session_id: id, session_spent_usd: id === "budget-a" ? 0.25 : 0.6,
      session_reserved_usd: 0.2, reserved_usd: 0.7, unassigned_spent_usd: 1.5,
    }) });
  });
  await page.goto("/?session=budget-a");
  await expect(badge(page)).toHaveText("$0.25 this session");
  await badge(page).click();
  const allSessions = page.locator(".budget-panel dt", { hasText: "All sessions" }).locator("+ dd");
  await expect(allSessions).toHaveText("$3.40");
  await expect(page.locator(".budget-panel dt", { hasText: "App spending cap" }).locator("+ dd")).toHaveText("None");
  await page.evaluate(() => {
    window.history.pushState(null, "", "?session=budget-b");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  await expect(badge(page)).toHaveText("$0.60 this session");
  expect(scopes).toContain("budget-a");
  expect(scopes).toContain("budget-b");
});

test("slow budget requests never overlap another poll", async ({ page }) => {
  await page.clock.install({ time: new Date("2026-11-05T12:00:00Z") });
  await page.clock.pauseAt(new Date("2026-11-05T12:00:01Z"));

  // StrictMode may start and abort an initial fetch before mounting the effect
  // again. Let initialization settle, then measure a scheduled poll instead.
  await page.route("**/api/budget**", (route) => route.fulfill({ json: usage() }));
  await page.goto("/");
  await expect(badge(page)).toHaveText("$0.20 / $5.00");
  await page.unrouteAll({ behavior: "wait" });

  let calls = 0;
  let release: (() => void) | undefined;
  await page.route("**/api/budget**", async (route) => {
    calls += 1;
    if (calls === 1) await new Promise<void>((resolve) => { release = resolve; });
    await route.fulfill({ json: usage({ spent_usd: 0.21 }) });
  });
  await page.clock.fastForward(5000);
  await expect.poll(() => calls).toBe(1);
  try {
    await page.clock.fastForward(30000);
    expect(calls).toBe(1);
  } finally {
    release?.();
  }
  await expect(badge(page)).toHaveText("$0.21 / $5.00");
  await page.clock.fastForward(5000);
  await expect.poll(() => calls).toBe(2);
});
