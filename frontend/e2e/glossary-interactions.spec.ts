import { expect, Page, test } from "@playwright/test";

const explanation = "This supporting idea helps explain how the method relates one observation to another. ";
const readingText = "The paper connects its question to a proposed method and then tests the result. ";
const names = ["Term One", "Term Two", "Term Three", "Term Four", "Term Five", "Term Six", "Term Seven", "Term Eight"];

async function openFixture(page: Page, longTerm?: string) {
  await page.route("**/api/budget**", (route) => route.fulfill({
    json: {
      limit_usd: 5, spent_usd: 0, reserved_usd: 0, remaining_usd: 5,
      blocked: false, call_count: 0, uncertain_calls: 0, mock: true,
      session_id: "glossary-ui", session_spent_usd: 0, session_reserved_usd: 0,
      unassigned_spent_usd: 0,
    },
  }));
  const guide = {
    paper_title: "Understanding a paper",
    summary: [
      { text: "Term One is a useful starting point for understanding the method.", source_ids: [] },
      { text: readingText.repeat(18), source_ids: [] },
      { text: "Term Eight connects the result back to the paper's main question.", source_ids: [] },
    ],
    glossary: names.map((term) => ({
      term,
      definition: `${term}: ${explanation.repeat(term === longTerm ? 45 : 4)}`,
      origin: "background",
      source_ids: [],
    })),
    argument_nodes: names.slice(0, 4).map((name, index) => ({
      id: `n${index + 1}`, label: `Step ${index + 1}`, detail: `${name} helps explain this step.`, source_ids: [],
    })),
    argument_edges: [1, 2, 3].map((index) => ({ source: `n${index}`, target: `n${index + 1}`, label: "supports" })),
    learning_objectives: ["Explain the main idea.", "Describe the evidence."],
    limitations: [{ text: "The experiment tests a limited setting.", source_ids: [] }],
  };
  await page.route("**/api/sessions/glossary-ui", (route) => route.fulfill({
    json: {
      id: "glossary-ui", status: "ready", error: null, mock: true,
      filename: "glossary.pdf", page_count: 3, background: "", guide,
      messages: [], chat_status: "idle", chat_error: null,
      visuals: [], quizzes: [], feedback: null,
    },
  }));
  await page.goto("/?session=glossary-ui");
  await expect(page.locator(".screen")).toBeVisible();
}

const termButton = (page: Page, term: string) =>
  page.locator(".guide-summary").getByRole("button", { name: `Define ${term}`, exact: true });

async function readingScroll(page: Page) {
  return page.evaluate(() => ({
    guide: document.querySelector("#pane-guide")!.scrollTop,
    chat: document.querySelector(".chat-log")!.scrollTop,
    window: window.scrollY,
  }));
}

async function selectedBounds(page: Page) {
  return page.locator("#glossary-panel").evaluate((panel) => {
    const entry = panel.querySelector<HTMLElement>(".glossary-entry[data-selected='true']")!;
    const outer = panel.getBoundingClientRect();
    const item = entry.getBoundingClientRect();
    const style = getComputedStyle(panel);
    return {
      top: item.top,
      bottom: item.bottom,
      viewportTop: outer.top + panel.clientTop + parseFloat(style.paddingTop),
      viewportBottom: outer.top + panel.clientTop + panel.clientHeight - parseFloat(style.paddingBottom),
      scrollTop: panel.scrollTop,
    };
  });
}

test("an inline click reveals the entire glossary entry without moving the reading panes", async ({ page }) => {
  await openFixture(page);
  const term = termButton(page, "Term Eight");
  await term.scrollIntoViewIfNeeded();
  const before = await readingScroll(page);
  await term.click();
  await expect(page.locator(".glossary-floating")).toHaveAttribute("data-state", "pinned");
  await expect(page.locator(".glossary-entry[data-selected='true'] dt")).toBeFocused();
  await expect.poll(async () => {
    const bounds = await selectedBounds(page);
    return bounds.top >= bounds.viewportTop - 2 && bounds.bottom <= bounds.viewportBottom + 2;
  }).toBe(true);
  expect(await readingScroll(page)).toEqual(before);
  expect((await selectedBounds(page)).scrollTop).toBeGreaterThan(0);

  await page.keyboard.press("Escape");
  await expect(page.locator("#glossary-panel")).toBeHidden();
  await expect(term).toBeFocused();
  await page.waitForTimeout(260); // Restoring focus must not schedule a new preview.
  await expect(page.getByRole("tooltip")).toHaveCount(0);
  expect(await readingScroll(page)).toEqual(before);
});

test("an over-tall selected definition starts at the panel's readable top", async ({ page }) => {
  await openFixture(page, "Term Eight");
  const term = termButton(page, "Term Eight");
  await term.scrollIntoViewIfNeeded();
  const before = await readingScroll(page);
  await term.click();
  await expect.poll(async () => {
    const bounds = await selectedBounds(page);
    return Math.abs(bounds.top - bounds.viewportTop);
  }).toBeLessThan(2);
  const bounds = await selectedBounds(page);
  expect(bounds.bottom).toBeGreaterThan(bounds.viewportBottom);
  expect(await readingScroll(page)).toEqual(before);
});

test("hover previews a portaled definition without stealing focus and allows pointer handoff", async ({ page }) => {
  await openFixture(page);
  const input = page.locator("#chat-input");
  const term = termButton(page, "Term One");
  await input.focus();
  await term.hover();
  const bubble = page.getByRole("tooltip");
  await expect(bubble).toBeVisible();
  await expect(bubble).toContainText(explanation.trim());
  await expect(input).toBeFocused();
  await expect(page.locator("#glossary-panel")).toBeHidden();
  await expect(term).toHaveAttribute("aria-describedby", (await bubble.getAttribute("id"))!);
  expect(await bubble.evaluate((element) => element.parentElement === document.body)).toBe(true);

  await bubble.hover();
  await page.waitForTimeout(280); // Longer than the pointer-exit delay.
  await expect(bubble).toBeVisible();
  await input.hover();
  await expect(bubble).toBeHidden();
});

test("keyboard previews dismiss on Escape, reading scroll, outside interaction, and hidden anchors", async ({ page }) => {
  await openFixture(page);
  const term = termButton(page, "Term One");
  const bubble = page.getByRole("tooltip");
  await term.focus();
  await expect(bubble).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(bubble).toBeHidden();
  await expect(term).toBeFocused();
  await expect(term).not.toHaveAttribute("aria-describedby", /.+/);

  await page.locator("#chat-input").focus();
  await term.focus();
  await expect(bubble).toBeVisible();
  await page.locator("#pane-guide").evaluate((pane) => { pane.scrollTop += 30; });
  await expect(bubble).toBeHidden();

  await page.locator("#chat-input").focus();
  await term.focus();
  await expect(bubble).toBeVisible();
  await page.locator("#chat-input").click();
  await expect(bubble).toBeHidden();

  await term.focus();
  await expect(bubble).toBeVisible();
  await term.evaluate((element) => { element.style.visibility = "hidden"; });
  await expect(bubble).toBeHidden();
});

test("a narrow viewport clamps the bubble and flips it below a term near the top", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 900 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openFixture(page, "Term One");
  await page.getByRole("button", { name: "Learning panel", exact: true }).click();
  const term = termButton(page, "Term One");
  await page.locator("#pane-guide").evaluate((pane) => { pane.scrollTop = 130; });
  await term.focus();
  const bubble = page.getByRole("tooltip");
  await expect(bubble).toBeVisible();
  await expect(bubble).toHaveAttribute("data-placement", "below");
  const box = (await bubble.boundingBox())!;
  const anchor = (await term.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(7);
  expect(box.x + box.width).toBeLessThanOrEqual(383);
  expect(box.y).toBeGreaterThanOrEqual(anchor.y + anchor.height);
  expect(box.y + box.height).toBeLessThanOrEqual(893);
  expect(await bubble.evaluate((element) => getComputedStyle(element).animationName)).toBe("none");
});

test("keyboard focus can scroll a term into view and still open its definition", async ({ page }) => {
  await openFixture(page);
  const term = termButton(page, "Term Eight");
  await expect(page.locator("#pane-guide")).toHaveJSProperty("scrollTop", 0);
  await term.focus();
  await expect(term).toBeFocused();
  await expect.poll(() => page.locator("#pane-guide").evaluate((pane) => pane.scrollTop))
    .toBeGreaterThan(0);
  await expect(page.getByRole("tooltip")).toBeVisible();
  await expect(page.getByRole("tooltip")).toContainText("Term Eight");
});

test.describe("touch glossary", () => {
  test.use({ hasTouch: true, viewport: { width: 390, height: 900 } });

  test("tapping a term opens the pinned glossary directly", async ({ page }) => {
    await openFixture(page);
    await page.getByRole("button", { name: "Learning panel", exact: true }).click();
    await termButton(page, "Term One").tap();
    await expect(page.locator(".glossary-floating")).toHaveAttribute("data-state", "pinned");
    await expect(page.locator(".glossary-entry[data-selected='true'] dt")).toContainText("Term One");
    await expect(page.getByRole("tooltip")).toBeHidden();
  });
});
