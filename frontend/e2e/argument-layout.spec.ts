import { expect, Locator, Page, TestInfo, test } from "@playwright/test";

const labels = [
  "Ask the research question", "Define the proposed method", "Compare the observations",
  "Check the alternative explanation", "Examine the full evidence", "Draw the conclusion",
];
const detail = (page: Page) => page.getByRole("region", { name: "Selected argument step" });
const node = (page: Page, step: number) => page.getByRole("button", { name: `Step ${step}: ${labels[step - 1]}`, exact: true });

async function openFixture(page: Page, reducedMotion: "reduce" | "no-preference" = "reduce") {
  await page.emulateMedia({ reducedMotion });
  await page.route("**/api/budget**", (route) => route.fulfill({ json: {
    limit_usd: 5, spent_usd: 0, reserved_usd: 0, remaining_usd: 5,
    blocked: false, call_count: 0, uncertain_calls: 0, mock: true,
    session_id: "argument-layout", session_spent_usd: 0, session_reserved_usd: 0, unassigned_spent_usd: 0,
  } }));
  await page.route("**/api/sessions/argument-layout", (route) => route.fulfill({ json: {
    id: "argument-layout", status: "ready", error: null, mock: true,
    filename: "evidence-fixture.pdf", page_count: 1, background: "",
    messages: [], chat_status: "idle", chat_error: null, visuals: [], quizzes: [], feedback: null,
    guide: {
      paper_title: "From a research question to a conclusion",
      summary: [{
        text: "The researchers compare observations with predictions to test an explanation. ".repeat(7),
        source_ids: [],
      }],
      glossary: [{ term: "Evidence", definition: "Observations used to assess a proposed explanation.", origin: "background", source_ids: [] }],
      argument_nodes: labels.map((label, index) => ({
        id: `n${index + 1}`, label,
        detail: `**Opening point for step ${index + 1}.** Evidence connects this step to the paper's central claim. `
          + (index === 4 ? "Compare the measurements with the prediction, then examine whether an alternative explanation accounts for the pattern. ".repeat(45) : "Check how it supports the next step."),
        source_ids: ["p1-1"],
      })),
      argument_edges: labels.slice(1).map((_, index) => ({
        source: `n${index + 1}`, target: `n${index + 2}`, label: "supports",
      })),
      learning_objectives: ["Explain the argument and its supporting evidence."], limitations: [],
    },
  } }));
  await page.route("**/api/sessions/argument-layout/sources/p1-1", (route) => route.fulfill({ json: {
    id: "p1-1", page: 1, text: "The controlled comparison supports the proposed explanation.",
  } }));
  await page.goto("/?session=argument-layout");
  await expect(page.locator(".screen")).toBeVisible();
  const panelButton = page.getByRole("button", { name: "Learning panel", exact: true });
  if (await panelButton.isVisible()) await panelButton.click();
  await expect(page.locator(".flowchart")).toBeVisible();
  await expect(detail(page)).toHaveCount(0);
}

/** Check actual clipping by every scrolling ancestor, not just CSS visibility. */
async function expectFullyInView(element: Locator) {
  await expect.poll(() => element.evaluate((target) => {
    const box = target.getBoundingClientRect();
    let left = 0, top = 0, right = innerWidth, bottom = innerHeight;
    for (let ancestor = target.parentElement; ancestor; ancestor = ancestor.parentElement) {
      const style = getComputedStyle(ancestor);
      const bounds = ancestor.getBoundingClientRect();
      if (/auto|scroll|hidden|clip/.test(style.overflowX)) {
        left = Math.max(left, bounds.left + ancestor.clientLeft);
        right = Math.min(right, bounds.left + ancestor.clientLeft + ancestor.clientWidth);
      }
      if (/auto|scroll|hidden|clip/.test(style.overflowY)) {
        top = Math.max(top, bounds.top + ancestor.clientTop);
        bottom = Math.min(bottom, bounds.top + ancestor.clientTop + ancestor.clientHeight);
      }
    }
    return box.width && box.height
      ? Math.max(left - box.left, top - box.top, box.right - right, box.bottom - bottom)
      : Infinity;
  })).toBeLessThanOrEqual(2);
}

async function expectSelectedPopup(page: Page, step: number, opening = true) {
  await expect(detail(page)).toHaveCount(1);
  await expect(detail(page)).toHaveAttribute("data-positioned", "true");
  await expect(node(page, step)).toHaveAttribute("aria-pressed", "true");
  await expect(node(page, step)).toHaveAttribute("aria-expanded", "true");
  await expect(detail(page).getByRole("heading", { name: labels[step - 1], exact: true })).toBeVisible();
  await expectFullyInView(node(page, step));
  await expectFullyInView(detail(page));
  await expectFullyInView(detail(page).getByRole("heading", { name: labels[step - 1], exact: true }));
  await expect.poll(() => detail(page).evaluate((popup) => {
    const card = popup.getBoundingClientRect();
    const pane = document.querySelector<HTMLElement>("#pane-guide")!;
    const bounds = pane.getBoundingClientRect();
    return Math.max(bounds.left + pane.clientLeft - card.left,
      bounds.top + pane.clientTop - card.top,
      card.right - bounds.left - pane.clientLeft - pane.clientWidth,
      card.bottom - bounds.top - pane.clientTop - pane.clientHeight);
  })).toBeLessThanOrEqual(2);
  if (opening) {
    await expectFullyInView(detail(page).getByText(`Opening point for step ${step}.`, { exact: true }));
    if (step !== 5) {
      await expectFullyInView(detail(page).locator(".argument-popover-content > p").last());
      expect(await detail(page).evaluate((popup) => popup.scrollHeight - popup.clientHeight))
        .toBeLessThanOrEqual(1);
    }
  }
}

async function expectNaturalMap(page: Page) {
  const dimensions = await page.locator(".flowchart").evaluate((chart) => ({
    verticalOverflow: chart.scrollHeight - chart.clientHeight,
    width: chart.getBoundingClientRect().width,
    availableWidth: chart.closest(".guide-argument")!.getBoundingClientRect().width,
    height: chart.getBoundingClientRect().height,
    paneHeight: document.querySelector("#pane-guide")!.clientHeight,
  }));
  expect(dimensions.verticalOverflow).toBeLessThanOrEqual(1);
  expect(Math.abs(dimensions.width - dimensions.availableWidth)).toBeLessThan(2);
  expect(dimensions.height).toBeGreaterThan(dimensions.paneHeight);
}

async function capture(page: Page, testInfo: TestInfo, name: string) {
  const path = testInfo.outputPath(`${name}.png`);
  await page.screenshot({ path });
  await testInfo.attach(name, { path, contentType: "image/png" });
}

test("a natural map opens one fading popup beside the selected node with pointer and keyboard controls", async ({ page }, testInfo) => {
  await openFixture(page, "no-preference");
  await page.getByRole("button", { name: "Focus learning panel", exact: true }).click();
  await expectNaturalMap(page);
  const initial = (await page.locator(".flowchart").boundingBox())!;
  for (const step of [1, 3, 6]) {
    await node(page, step).click();
    await expectSelectedPopup(page, step);
    await expect(detail(page)).toHaveAttribute("data-placement", "right");
    const anchor = (await node(page, step).boundingBox())!;
    expect((await detail(page).boundingBox())!.x).toBeGreaterThanOrEqual(anchor.x + anchor.width);
    await expect(detail(page)).toHaveCSS("animation-name", "argument-popover-appear");
    expect(await detail(page).evaluate((element) => parseFloat(getComputedStyle(element).animationDuration)))
      .toBeGreaterThan(0);
  }
  const after = (await page.locator(".flowchart").boundingBox())!;
  expect(after.width).toBeCloseTo(initial.width, 0);
  expect(after.height).toBeCloseTo(initial.height, 0);
  await capture(page, testInfo, "argument-popup-desktop");
  await node(page, 6).click();
  await expect(detail(page)).toHaveCount(0);
  await node(page, 3).focus();
  await page.keyboard.press("Enter");
  await expectSelectedPopup(page, 3);
  await page.keyboard.press("Enter");
  await expect(detail(page)).toHaveCount(0);
  await page.keyboard.press("Space");
  await expectSelectedPopup(page, 3);
  await detail(page).getByRole("button", { name: "Close step explanation", exact: true }).click();
  await expect(detail(page)).toHaveCount(0);
  await expect(node(page, 3)).toBeFocused();
  await node(page, 1).click();
  await expectSelectedPopup(page, 1);
  await page.getByRole("tab", { name: "Guide", exact: true }).click();
  await expect(detail(page)).toHaveCount(0);
  await expectNaturalMap(page);
});

test("narrow and mobile popups remain bounded through selection and resizing without a second map scroller", async ({ page }, testInfo) => {
  await openFixture(page);
  await page.getByRole("separator", { name: "Resize chat and learning panel" }).focus();
  await page.keyboard.press("End");
  for (const step of [1, 3, 6]) {
    await node(page, step).click();
    await expectSelectedPopup(page, step);
  }
  await expectNaturalMap(page);
  await page.setViewportSize({ width: 390, height: 844 });
  // Resize may dismiss an anchor that moved offscreen; an explicit selection reopens it.
  if (await detail(page).count()) await page.keyboard.press("Escape");
  for (const step of [1, 3, 6]) {
    await node(page, step).click();
    await expectSelectedPopup(page, step);
    await expect(detail(page)).toHaveAttribute("data-placement", /below|above/);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
  await capture(page, testInfo, "argument-popup-mobile");
  await page.setViewportSize({ width: 430, height: 844 });
  await expectSelectedPopup(page, 6);
  await page.setViewportSize({ width: 740, height: 420 });
  if (await detail(page).count()) await page.keyboard.press("Escape");
  for (const step of [1, 3, 6]) {
    await node(page, step).focus();
    await page.keyboard.press("Enter");
    await expectSelectedPopup(page, step, false);
  }
  await expectNaturalMap(page);
  await capture(page, testInfo, "argument-popup-landscape");
});

test("a long popup preserves glossary and source interactions, dismisses on Escape, and respects reduced motion", async ({ page }) => {
  await openFixture(page);
  await page.getByRole("button", { name: "Focus learning panel", exact: true }).click();
  await node(page, 5).click();
  await expectSelectedPopup(page, 5);
  await expect(detail(page)).toHaveCSS("animation-name", "none");
  const term = detail(page).getByRole("button", { name: "Define Evidence", exact: true });
  await term.hover();
  await expect(page.getByRole("tooltip")).toContainText("Observations used to assess");
  await term.click();
  await expect(page.getByRole("dialog", { name: "Glossary", exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(detail(page)).toHaveCount(1);
  await expect(term).toBeFocused();

  const scrolls = await page.evaluate(() => ({
    map: document.querySelector(".flowchart")!.scrollTop,
    pane: document.querySelector("#pane-guide")!.scrollTop,
  }));
  await detail(page).hover();
  await page.mouse.wheel(0, 650);
  await expect.poll(() => detail(page).evaluate((element) => element.scrollTop)).toBeGreaterThan(100);
  expect(await page.locator(".flowchart").evaluate((element) => element.scrollTop)).toBe(scrolls.map);
  expect(await page.locator("#pane-guide").evaluate((element) => element.scrollTop)).toBe(scrolls.pane);
  await detail(page).getByRole("button", { name: "Show source passage on page 1", exact: true }).click();
  await expect(page.locator("dialog[open] blockquote")).toHaveText("The controlled comparison supports the proposed explanation.");
  await page.keyboard.press("Escape");
  await expect(detail(page)).toHaveCount(1);
  await expect(node(page, 5)).toHaveAttribute("aria-pressed", "true");
  expect(await page.locator(".flowchart").evaluate((element) => element.scrollTop)).toBe(scrolls.map);
  await page.keyboard.press("Escape");
  await expect(detail(page)).toHaveCount(0);
  await expect(node(page, 5)).toBeFocused();
  await node(page, 1).focus();
  await page.keyboard.press("Space");
  await expectSelectedPopup(page, 1);
  await expect.poll(() => detail(page).evaluate((element) => element.scrollTop)).toBe(0);
});
