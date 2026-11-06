import { expect, Page, TestInfo, test } from "@playwright/test";
import type { Session, Visual } from "../src/api";

const browse = (page: Page) => page.getByRole("button", { name: "Browse visuals", exact: true });
const menu = (page: Page) => page.getByRole("menu", { name: "Browse visuals", exact: true });
const row = (page: Page, id: string) => menu(page).locator(`[role="menuitemradio"][data-visual-id="${id}"]`);
const previous = (page: Page) => page.getByRole("button", { name: "Previous visual", exact: true });
const next = (page: Page) => page.getByRole("button", { name: "Next visual", exact: true });
const activeFrame = (page: Page) => page.frameLocator('.artifact-pane.active .group-item.active iframe');
const position = (page: Page) => page.locator(".artifact-pane.active").getByText(/^Visual \d+ of \d+$/);

function makeVisual(number: number): Visual {
  return {
    id: `v${number}`, message_id: number,
    title: number <= 2 ? "Compare attention" : `Visual ${number}: a detailed view of the proposed method and its evidence`,
    caption: `**View ${number}:** compare $x_{${number}}$ with the baseline. [Reference](https://example.org/${number}).`,
    source_ids: [],
  };
}

async function openFixture(page: Page, count = 3) {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const session: Session = {
    id: "visual-switcher", status: "ready", error: null, mock: true,
    filename: "attention-fixture.pdf", page_count: 1, background: "",
    chat_status: "idle", chat_error: null, feedback: null,
    messages: Array.from({ length: count }, (_, index) => ({
      id: index + 1, role: "teacher", content: `Prepared visual ${index + 1}.`,
    })),
    visuals: Array.from({ length: count }, (_, index) => makeVisual(index + 1)),
    quizzes: [1, 2].map((number) => ({
      id: `q${number}`, title: `Quiz ${number}`, message_id: null,
      questions: [{ id: `question-${number}`, prompt: `Question from quiz ${number}.`,
        options: ["First option", "Second option"], attempts: [], finished: false,
        correct_option: null, explanation: null, source_ids: [] }],
    })),
    guide: {
      paper_title: "Understanding attention", summary: [{ text: "Compare several views of the same method.", source_ids: [] }],
      glossary: [], argument_nodes: [{ id: "n1", label: "Compare the evidence", detail: "Inspect the result.", source_ids: [] }],
      argument_edges: [], learning_objectives: ["Explain the method."], limitations: [],
    },
  };
  const loads: Record<string, number> = {};
  const sent: { content: string; context: { kind: string; id: string } | null }[] = [];
  await page.route("**/api/budget**", (route) => route.fulfill({ json: {
    limit_usd: 5, spent_usd: 0, reserved_usd: 0, remaining_usd: 5,
    blocked: false, call_count: 0, uncertain_calls: 0, mock: true,
    session_id: session.id, session_spent_usd: 0, session_reserved_usd: 0, unassigned_spent_usd: 0,
  } }));
  await page.route("**/api/sessions/visual-switcher", (route) => route.fulfill({ json: session }));
  await page.route("**/api/sessions/visual-switcher/messages", async (route) => {
    const payload = route.request().postDataJSON();
    sent.push(payload);
    session.messages.push({ id: 100, role: "user", content: payload.content });
    session.chat_status = "thinking";
    await route.fulfill({ status: 202, json: session });
  });
  await page.route("**/api/sessions/visual-switcher/visuals/*/frame", (route) => {
    const id = new URL(route.request().url()).pathname.split("/").at(-2)!;
    loads[id] = (loads[id] ?? 0) + 1;
    return route.fulfill({ contentType: "text/html", body: `<!doctype html><html><body>
      <h1 id="identity">Frame ${id}</h1>
      <label>Value <input id="slider" type="range" min="0" max="10" value="0"></label>
      <output id="value">0</output>
      <button id="press" style="position:absolute;bottom:24px;left:24px">Clicks: 0</button>
      <script>
        document.getElementById('slider').addEventListener('input', (event) => {
          document.getElementById('value').textContent = event.target.value;
        });
        let clicks = 0;
        document.getElementById('press').addEventListener('click', (event) => {
          event.target.textContent = 'Clicks: ' + (++clicks);
        });
      </script>
    </body></html>` });
  });
  await page.goto("/?session=visual-switcher");
  await expect(page.locator(".screen")).toBeVisible();
  const panelButton = page.getByRole("button", { name: "Learning panel", exact: true });
  if (await panelButton.isVisible()) await panelButton.click();
  await page.getByRole("tab", { name: "Visuals", exact: true }).click();
  await expect(activeFrame(page).locator("#identity")).toHaveText(`Frame v${count}`);
  return {
    loads, sent,
    finishNewVisual() {
      const number = session.visuals.length + 1;
      session.visuals.push({ ...makeVisual(number), message_id: 101 });
      session.messages.push({ id: 101, role: "teacher", content: "Here is another visual." });
      session.chat_status = "idle";
    },
  };
}

async function selectVisual(page: Page, id: string) {
  await browse(page).click();
  await row(page, id).click();
}

async function capture(page: Page, testInfo: TestInfo, name: string) {
  const path = testInfo.outputPath(`${name}.png`);
  await page.screenshot({ path });
  await testInfo.attach(name, { path, contentType: "image/png" });
}

test("previous, next, browse, and chat cards select stable visuals while preserving each running frame", async ({ page }, testInfo) => {
  const fixture = await openFixture(page);
  await expect(position(page)).toHaveText("Visual 3 of 3");
  await expect(next(page)).toBeDisabled();
  await expect(previous(page)).toBeEnabled();
  await activeFrame(page).locator("#slider").fill("9");
  await page.locator("#chat-input").fill("An unfinished question");
  await previous(page).click();
  await expect(position(page)).toHaveText("Visual 2 of 3");
  await expect(activeFrame(page).locator("#identity")).toHaveText("Frame v2");
  await activeFrame(page).locator("#slider").fill("8");
  await previous(page).click();
  await expect(position(page)).toHaveText("Visual 1 of 3");
  await expect(previous(page)).toBeDisabled();
  await expect(next(page)).toBeEnabled();
  await activeFrame(page).locator("#slider").fill("7");
  await expect(page.locator(".artifact-pane.active .artifact-heading h2")).toHaveText("Compare attention");
  await next(page).click();
  await expect(activeFrame(page).locator("#value")).toHaveText("8");

  await browse(page).click();
  await expect(row(page, "v2")).toHaveAttribute("aria-checked", "true");
  await expect(menu(page).locator('[aria-checked="true"]')).toHaveCount(1);
  await expect(row(page, "v1").getByText("View 1:", { exact: true })).toBeVisible();
  await expect(row(page, "v1").locator(".katex")).toHaveCount(1);
  await expect(menu(page).locator('[role="menuitemradio"] a, [role="menuitemradio"] button, [role="menuitemradio"] input'))
    .toHaveCount(0);
  await capture(page, testInfo, "visual-browser-desktop");
  await row(page, "v3").click();
  await expect(activeFrame(page).locator("#value")).toHaveText("9");
  await page.locator(".artifact-card").first().click();
  await expect(position(page)).toHaveText("Visual 1 of 3");
  await expect(activeFrame(page).locator("#value")).toHaveText("7");
  await expect(page.locator(".artifact-card").first()).toHaveClass(/shown/);
  await expect(page.locator(".chat-context")).toContainText("Compare attention");
  await expect(page.locator("#chat-input")).toHaveValue("An unfinished question");
  expect(fixture.loads).toEqual({ v3: 1, v2: 1, v1: 1 });
  await capture(page, testInfo, "visual-switcher-desktop");
});

test("the visual browser supports keyboard selection and dismisses safely over an iframe or hidden panel", async ({ page }) => {
  await openFixture(page);
  await expect(browse(page)).toHaveAttribute("aria-haspopup", "menu");
  await browse(page).click();
  await expect(row(page, "v3")).toBeFocused();
  await browse(page).click();
  await expect(menu(page)).toBeHidden();
  await expect(browse(page)).toBeFocused();
  await browse(page).click();
  await expect(row(page, "v3")).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(row(page, "v2")).toBeFocused();
  await expect(row(page, "v3")).toHaveAttribute("aria-checked", "true");
  await page.keyboard.press("Home");
  await expect(row(page, "v3")).toBeFocused();
  await page.keyboard.press("End");
  await expect(row(page, "v1")).toBeFocused();
  await page.keyboard.press("Space");
  await expect(menu(page)).toBeHidden();
  await expect(browse(page)).toBeFocused();
  await expect(position(page)).toHaveText("Visual 1 of 3");
  await browse(page).click();
  await expect(row(page, "v1")).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("Enter");
  await expect(position(page)).toHaveText("Visual 2 of 3");
  await browse(page).click();
  await page.keyboard.press("Escape");
  await expect(menu(page)).toBeHidden();
  await expect(browse(page)).toBeFocused();

  const frameButton = activeFrame(page).getByRole("button", { name: "Clicks: 0" });
  const hit = (await frameButton.boundingBox())!;
  await browse(page).click();
  // The first click lands on the local shield, not inside the untrusted frame.
  await page.mouse.click(hit.x + hit.width / 2, hit.y + hit.height / 2);
  await expect(menu(page)).toBeHidden();
  await expect(frameButton).toHaveText("Clicks: 0");
  await frameButton.click();
  await expect(activeFrame(page).getByRole("button", { name: "Clicks: 1" })).toBeVisible();

  await browse(page).click();
  await page.getByRole("tab", { name: "Guide", exact: true }).click();
  await expect(menu(page)).toBeHidden();
  await page.getByRole("tab", { name: "Visuals", exact: true }).click();
  await expect(menu(page)).toBeHidden();
  await browse(page).click();
  await page.getByRole("button", { name: "Close learning panel", exact: true }).click();
  await page.getByRole("button", { name: "Open learning panel", exact: true }).click();
  await expect(menu(page)).toBeHidden();
  await expect(activeFrame(page).getByRole("button", { name: "Clicks: 1" })).toBeVisible();
});

test("many visuals remain browsable on a phone while quiz selection retains its native control", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openFixture(page, 14);
  await expect(position(page)).toHaveText("Visual 14 of 14");
  await browse(page).click();
  await expect(menu(page).getByRole("menuitemradio")).toHaveCount(14);
  await expect(row(page, "v14")).toBeFocused();
  await page.keyboard.press("End");
  await expect(row(page, "v1")).toBeFocused();
  await expect(row(page, "v1")).toBeInViewport({ ratio: 1 });
  const box = (await menu(page).boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.y + box.height).toBeLessThanOrEqual(844);
  await capture(page, testInfo, "visual-switcher-mobile");
  await page.keyboard.press("Enter");
  await expect(position(page)).toHaveText("Visual 1 of 14");
  await expect(activeFrame(page).locator("#identity")).toHaveText("Frame v1");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);

  await page.getByRole("tab", { name: "Quizzes", exact: true }).click();
  const quizPicker = page.getByLabel("Choose a quiz", { exact: true });
  await expect(quizPicker.locator("option")).toHaveCount(2);
  await quizPicker.selectOption("q1");
  await expect(page.locator(".artifact-pane.active .group-item.active .quiz-prompt"))
    .toContainText("Question from quiz 1.");
  await expect(browse(page)).toBeHidden();
  await expect(previous(page)).toBeHidden();
  await expect(next(page)).toBeHidden();
});

test("a newly generated visual closes the browser and keeps older visual numbers and frame state", async ({ page }) => {
  const fixture = await openFixture(page, 2);
  await selectVisual(page, "v1");
  await activeFrame(page).locator("#slider").fill("7");
  await page.locator("#chat-input").fill("Make another visual");
  await page.keyboard.press("Enter");
  await expect.poll(() => fixture.sent.length).toBe(1);
  expect(fixture.sent[0].context).toEqual({ kind: "visual", id: "v1" });
  await browse(page).click();
  await expect(row(page, "v1")).toBeFocused();
  fixture.finishNewVisual();
  await expect(position(page)).toHaveText("Visual 3 of 3");
  await expect(menu(page)).toBeHidden();
  await expect(activeFrame(page).locator("#identity")).toHaveText("Frame v3");
  await previous(page).click();
  await expect(position(page)).toHaveText("Visual 2 of 3");
  await previous(page).click();
  await expect(position(page)).toHaveText("Visual 1 of 3");
  await expect(activeFrame(page).locator("#value")).toHaveText("7");
  expect(fixture.loads).toEqual({ v2: 1, v1: 1, v3: 1 });
});
