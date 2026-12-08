import { expect, Page, test } from "@playwright/test";

const ID = "timed-study-fixture";
const RETURN = "http://127.0.0.1:8989/";
const session = {
  id: ID, status: "ready", error: null, mock: true, filename: "study-paper.pdf", page_count: 1, background: "",
  messages: [], chat_status: "idle", chat_error: null, visuals: [], quizzes: [], artifacts: [], feedback: null,
  guide: { paper_title: "A timed learning paper", summary: [{ text: "Private learning content.", source_ids: [] }],
    glossary: [], argument_nodes: [], argument_edges: [], learning_objectives: [], limitations: [] },
};

async function fixture(page: Page) {
  await page.route(`**/api/sessions/${ID}`, route => route.fulfill({ json: session }));
  await page.route("**/api/budget**", route => route.fulfill({ json: {
    mock: true, limit_usd: 5, spent_usd: 0, reserved_usd: 0, remaining_usd: 5,
    blocked: false, call_count: 0, uncertain_calls: 0, session_id: ID,
    session_spent_usd: 0, session_reserved_usd: 0, unassigned_spent_usd: 0,
  } }));
  await page.route(RETURN, route => route.fulfill({ contentType: "text/html", body: "<h1>Returned to study questions</h1>" }));
}

function status(seconds: number, reason = "learning") {
  return { bound: true, active: reason === "learning", reason, remaining_seconds: seconds,
    deadline: new Date(Date.now() + seconds * 1000).toISOString(), server_now: new Date().toISOString(), return_url: RETURN };
}

test("study content stays hidden until learning starts, and standalone sessions remain ordinary", async ({ page }) => {
  await fixture(page);
  let state = status(600, "not_started");
  await page.route(`**/api/sessions/${ID}/study-status`, route => route.fulfill({ json: state }));
  let reads = 0;
  page.on("request", request => { if (request.url().endsWith(`/sessions/${ID}`)) reads++; });
  await page.goto(`/?session=${ID}`);
  await expect(page.getByRole("heading", { name: "Start this session from the study." })).toBeVisible();
  await expect(page.locator(".workspace")).toHaveCount(0);
  expect(reads).toBe(0);
  state = { ...status(0), bound: false, active: true, reason: "unbound" };
  await page.reload();
  await expect(page.locator(".workspace")).toBeVisible();
  await expect(page.locator(".study-timer-bar")).toHaveCount(0);
  await page.getByRole("tab", { name: "Paper", exact: true }).click();
  await expect(page.getByRole("link", { name: "Open in new tab" })).toBeVisible();
});

test("countdown closes content and frames even after status goes offline or the computer clock changes", async ({ page }) => {
  await fixture(page);
  const end = Date.now() + 3500;
  let offline = false;
  await page.route(`**/api/sessions/${ID}/study-status`, route => offline ? route.abort() : route.fulfill({ json: status(Math.max(0, (end - Date.now()) / 1000)) }));
  await page.goto(`/?session=${ID}`);
  await expect(page.locator(".study-timer-bar")).toBeVisible();
  await expect(page.locator(".workspace")).toBeVisible();
  await page.getByRole("tab", { name: "Paper", exact: true }).click();
  await expect(page.locator(".paper iframe")).toBeVisible();
  await expect(page.getByRole("link", { name: "Open in new tab" })).toHaveCount(0);
  await page.evaluate(() => { Date.now = () => 0; });
  offline = true;
  await expect(page.locator(".workspace")).toHaveCount(0, { timeout: 2500 });
  await expect(page.locator(".paper iframe")).toHaveCount(0);
  await expect(page).toHaveURL(RETURN, { timeout: 5000 });
  await expect(page.getByRole("heading", { name: "Returned to study questions" })).toBeVisible();
});

test("a late session response cannot reveal content after the deadline", async ({ page }) => {
  await fixture(page);
  await page.unroute(`**/api/sessions/${ID}`);
  await page.route(`**/api/sessions/${ID}`, async route => {
    await new Promise(resolve => setTimeout(resolve, 1800));
    await route.fulfill({ json: session }).catch(() => {});
  });
  const end = Date.now() + 900;
  await page.route(`**/api/sessions/${ID}/study-status`, route => route.fulfill({ json: status(Math.max(0, (end - Date.now()) / 1000)) }));
  await page.goto(`/?session=${ID}`);
  await expect(page).toHaveURL(RETURN, { timeout: 4000 });
  await expect(page.locator(".workspace")).toHaveCount(0);
});

test("reopening an expired session returns directly to the questions", async ({ page }) => {
  await fixture(page);
  await page.route(`**/api/sessions/${ID}/study-status`, route => route.fulfill({ json: status(0, "expired") }));
  await page.goto(`/?session=${ID}`);
  await expect(page).toHaveURL(RETURN);
  await expect(page.locator(".workspace")).toHaveCount(0);
});
