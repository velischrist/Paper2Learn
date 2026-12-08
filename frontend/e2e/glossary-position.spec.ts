import { expect, Locator, Page, test } from "@playwright/test";

type Point = { x: number; y: number };
// The button keeps this far inside the area it moves in (useGlossaryPosition.ts).
const INSET = { left: 8, top: 8, right: 24, bottom: 8 };
const toggle = (page: Page) => page.getByRole("button", { name: "Glossary", exact: true });
const panel = (page: Page) => page.getByRole("dialog", { name: "Glossary", exact: true });
const floating = (page: Page) => page.locator(".glossary-floating");
const learningArea = (page: Page) => page.locator(".artifact-panel .artifact-panes");

async function openFixture(page: Page) {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/api/budget**", (route) => route.fulfill({
    json: {
      limit_usd: 5, spent_usd: 0, reserved_usd: 0, remaining_usd: 5,
      blocked: false, call_count: 0, uncertain_calls: 0, mock: true,
      session_id: "glossary-position", session_spent_usd: 0, session_reserved_usd: 0,
      unassigned_spent_usd: 0,
    },
  }));
  await page.route("**/api/sessions/glossary-position", (route) => route.fulfill({
    json: {
      id: "glossary-position", status: "ready", error: null, mock: true,
      filename: "glossary-position.pdf", page_count: 1, background: "",
      messages: [], chat_status: "idle", chat_error: null,
      visuals: [], quizzes: [], feedback: null,
      guide: {
        paper_title: "How observations become evidence",
        summary: [{ text: "Evidence connects the observations to the paper's conclusion.", source_ids: [] }],
        glossary: ["Evidence", "Method", "Observation", "Comparison", "Result", "Conclusion"].map((term) => ({
          term, definition: `${term} helps readers connect the research question to its findings. `.repeat(8),
          origin: "background", source_ids: [],
        })),
        argument_nodes: [{ id: "n1", label: "Connect the evidence", detail: "Compare the observations.", source_ids: [] }],
        argument_edges: [], learning_objectives: ["Explain the main claim."], limitations: [],
      },
    },
  }));
  await page.goto("/?session=glossary-position");
  await expect(toggle(page)).toBeVisible();
}

async function expectInside(element: Locator, boundary: Locator) {
  await expect.poll(async () => {
    const outer = (await boundary.boundingBox())!;
    const inner = (await element.boundingBox())!;
    return Math.max(outer.x - inner.x, outer.y - inner.y,
      inner.x + inner.width - outer.x - outer.width,
      inner.y + inner.height - outer.y - outer.height);
  }).toBeLessThanOrEqual(1);
}

/** Where the button's centre can go: the area, less the insets and half the button. */
async function range(page: Page, boundary: Locator) {
  const box = (await boundary.boundingBox())!;
  const button = (await toggle(page).boundingBox())!;
  return {
    minX: box.x + INSET.left + button.width / 2,
    maxX: box.x + box.width - INSET.right - button.width / 2,
    minY: box.y + INSET.top + button.height / 2,
    maxY: box.y + box.height - INSET.bottom - button.height / 2,
  };
}

async function center(page: Page): Promise<Point> {
  const button = (await toggle(page).boundingBox())!;
  return { x: button.x + button.width / 2, y: button.y + button.height / 2 };
}

/** The button's place as fractions of its range: what is saved and kept on resize. */
async function fraction(page: Page, boundary = learningArea(page)): Promise<Point> {
  const r = await range(page, boundary);
  const c = await center(page);
  return { x: (c.x - r.minX) / (r.maxX - r.minX), y: (c.y - r.minY) / (r.maxY - r.minY) };
}

async function expectAt(page: Page, expected: Point, boundary = learningArea(page)) {
  await expectInside(toggle(page), boundary);
  await expect.poll(async () => {
    const c = await center(page);
    return Math.max(Math.abs(c.x - expected.x), Math.abs(c.y - expected.y));
  }).toBeLessThan(2);
}

async function expectFraction(page: Page, expected: Point, boundary = learningArea(page)) {
  await expectInside(toggle(page), boundary);
  await expect.poll(async () => {
    const f = await fraction(page, boundary);
    return Math.max(Math.abs(f.x - expected.x), Math.abs(f.y - expected.y));
  }).toBeLessThan(0.02);
}

const expectHome = (page: Page, boundary = learningArea(page)) => expectFraction(page, { x: 1, y: 0 }, boundary);

/** The popup stays inside, opens toward the side with more room, and lines up with the button. */
async function expectInwardPopup(page: Page, boundary = learningArea(page)) {
  await expectInside(panel(page), boundary);
  const box = (await boundary.boundingBox())!;
  const button = (await toggle(page).boundingBox())!;
  const popup = (await panel(page).boundingBox())!;
  const below = box.y + box.height - (button.y + button.height) >= button.y - box.y;
  await expect(panel(page)).toHaveAttribute("data-placement", below ? "below" : "above");
  if (below) expect(popup.y).toBeGreaterThanOrEqual(button.y + button.height);
  else expect(popup.y + popup.height).toBeLessThanOrEqual(button.y + 1);
  // Lined up with the button's near edge, unless that would leave the area.
  const r = await range(page, boundary);
  const aligned = button.x + button.width / 2 < (r.minX + r.maxX) / 2 ? button.x
    : button.x + button.width - popup.width;
  const expected = Math.min(Math.max(aligned, box.x + INSET.left), box.x + box.width - INSET.right - popup.width);
  expect(Math.abs(popup.x - expected)).toBeLessThan(2);
}

async function startDrag(page: Page) {
  const start = await center(page);
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  return start;
}

/** A point at these fractions of the area, such as { x: 0.25, y: 0.75 }. */
async function spot(boundary: Locator, at: Point): Promise<Point> {
  const box = (await boundary.boundingBox())!;
  return { x: box.x + box.width * at.x, y: box.y + box.height * at.y };
}

/** Drag the button so its centre is released at a point, which is where it stays. */
async function dropAt(page: Page, at: Point, boundary = learningArea(page)) {
  const target = await spot(boundary, at);
  await startDrag(page);
  await page.mouse.move(target.x, target.y, { steps: 8 });
  await page.mouse.up();
  const r = await range(page, boundary);
  const landed = {
    x: Math.min(Math.max(target.x, r.minX), r.maxX),
    y: Math.min(Math.max(target.y, r.minY), r.maxY),
  };
  await expectAt(page, landed, boundary);
  return landed;
}

test("the button can be dropped anywhere in the learning panel and the popup opens inward", async ({ page }, testInfo) => {
  await openFixture(page);
  await expect(page.getByRole("button", { name: "Move glossary", exact: true })).toHaveCount(0);
  await expectHome(page);
  const tabs = (await page.getByRole("tablist", { name: "Learning panel" }).boundingBox())!;
  expect((await toggle(page).boundingBox())!.y).toBeGreaterThanOrEqual(tabs.y + tabs.height);

  const spots: Point[] = [{ x: 0.2, y: 0.2 }, { x: 0.3, y: 0.8 }, { x: 0.75, y: 0.7 }, { x: 0.6, y: 0.45 }, { x: 0.3, y: 0.55 }];
  for (const [index, at] of spots.entries()) {
    await dropAt(page, at);
    await expect(floating(page)).toHaveAttribute("data-state", "closed");
    await expect(panel(page)).toBeHidden();
    await page.mouse.move(5, 5);
    await toggle(page).click();
    await expect(floating(page)).toHaveAttribute("data-state", "pinned");
    await expectInwardPopup(page);
    const screenshot = testInfo.outputPath(`glossary-${index}.png`);
    await page.screenshot({ path: screenshot });
    await testInfo.attach(`Opened glossary at ${at.x}, ${at.y}`, { path: screenshot, contentType: "image/png" });
    await toggle(page).click();
    await expect(panel(page)).toBeHidden();
  }
  // Dropping past an edge keeps the button inside.
  await dropAt(page, { x: 0.99, y: 0.99 });
  await expectFraction(page, { x: 1, y: 1 });
});

test("a pinned glossary stays open and preserves the reader's scroll when moved", async ({ page }) => {
  await openFixture(page);
  await dropAt(page, { x: 0, y: 0 });
  await toggle(page).click();
  await expectInwardPopup(page);
  const beforeHeight = (await panel(page).boundingBox())!.height;
  const scrollTop = await panel(page).evaluate((element) => {
    element.scrollTop = element.scrollHeight;
    return element.scrollTop;
  });
  expect(scrollTop).toBeGreaterThan(0);
  const lastDefinition = panel(page).locator(".glossary-entry dd").last();
  await expect(lastDefinition).toBeInViewport({ ratio: 0.95 });
  // Along the edges the popup has the whole panel's height, so nothing is lost.
  for (const at of [{ x: 1, y: 0 }, { x: 1, y: 1 }, { x: 0, y: 1 }, { x: 0.5, y: 0 }]) {
    await dropAt(page, at);
    await expect(floating(page)).toHaveAttribute("data-state", "pinned");
    await expectInwardPopup(page);
    expect((await panel(page).boundingBox())!.height).toBeCloseTo(beforeHeight, 0);
    expect(await panel(page).evaluate((element) => element.scrollTop)).toBeCloseTo(scrollTop, 0);
    await expect(lastDefinition).toBeInViewport({ ratio: 0.95 });
  }
  // In the middle the popup is shorter but still opens fully inside, and stays scrollable.
  await dropAt(page, { x: 0.5, y: 0.42 }); // Off centre: at the exact centre both sides tie.
  await expectInwardPopup(page);
  expect((await panel(page).boundingBox())!.height).toBeLessThan(beforeHeight);
  await toggle(page).click();
  await expect(panel(page)).toBeHidden();
});

test("hover, a click with small pointer jitter, Enter, and Space retain their open and close behavior", async ({ page }) => {
  await openFixture(page);
  await page.locator("#chat-input").fill("Keep this question while I read");
  await toggle(page).hover();
  await expect(floating(page)).toHaveAttribute("data-state", "preview");
  await expect(page.locator("#chat-input")).toBeFocused();
  await page.mouse.move(5, 5);
  await expect(panel(page)).toBeHidden();

  const start = await startDrag(page);
  await page.mouse.move(start.x + 2, start.y + 1);
  await page.mouse.up();
  await expect(floating(page)).toHaveAttribute("data-state", "pinned");
  await expectHome(page);
  await expect(page.locator(".glossary-move-shield")).toHaveCount(0);
  await toggle(page).focus();
  await page.keyboard.press("Enter");
  await expect(panel(page)).toBeHidden();
  await page.keyboard.press("Space");
  await expect(floating(page)).toHaveAttribute("data-state", "pinned");
  await page.keyboard.press("Space");
  await expect(panel(page)).toBeHidden();
  await expect(page.locator("#chat-input")).toHaveValue("Keep this question while I read");
});

test("after a drop under the pointer, hover waits until the pointer leaves and comes back", async ({ page }) => {
  await openFixture(page);
  await dropAt(page, { x: 0.3, y: 0.3 });
  // The button landed under the pointer; releasing must not open a preview.
  await page.waitForTimeout(260); // Longer than the preview delay.
  await expect(floating(page)).toHaveAttribute("data-state", "closed");
  await expect(panel(page)).toBeHidden();
  await page.mouse.move(5, 5);
  await toggle(page).hover();
  await expect(floating(page)).toHaveAttribute("data-state", "preview");
  await expect(toggle(page)).toHaveAttribute("aria-pressed", "false");
});

test("arrow keys nudge the button, Shift moves it further, and Home resets to the default", async ({ page }) => {
  await openFixture(page);
  await toggle(page).focus();
  const home = await center(page);
  for (const [key, dx, dy] of [
    ["ArrowLeft", -24, 0], ["ArrowDown", -24, 24], ["Shift+ArrowDown", -24, 120],
    ["Shift+ArrowLeft", -120, 120], ["ArrowUp", -120, 96],
  ] as [string, number, number][]) {
    await page.keyboard.press(key);
    await expectAt(page, { x: home.x + dx, y: home.y + dy });
    await expect(toggle(page)).toBeFocused();
    await expect(panel(page)).toBeHidden();
  }
  // Moving past an edge stops at it.
  await page.keyboard.press("Shift+ArrowRight");
  await page.keyboard.press("Shift+ArrowRight");
  await expectAt(page, { x: home.x, y: home.y + 96 });
  await page.keyboard.press("Home");
  await expectHome(page);
  await page.reload();
  await expect(toggle(page)).toBeVisible();
  await expectHome(page);
});

test("the chosen place survives closing the glossary and reloading", async ({ page }) => {
  await openFixture(page);
  await dropAt(page, { x: 0.35, y: 0.7 });
  const saved = await fraction(page);
  await toggle(page).click();
  await expectInwardPopup(page);
  await page.keyboard.press("Escape");
  await expect(panel(page)).toBeHidden();
  await expectFraction(page, saved);
  await page.reload();
  await expect(toggle(page)).toBeVisible();
  await expectFraction(page, saved);
  await toggle(page).click();
  await expectInwardPopup(page);
});

test("an older saved corner still loads", async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.removeItem("paper2learn.glossary.position");
    localStorage.setItem("paper2learn.glossary.corner", "bottom-left");
  });
  await openFixture(page);
  await expectFraction(page, { x: 0, y: 1 });
});

test("the same relative place follows pane resizing, focus, closed-panel fallback, and mobile views", async ({ page }) => {
  await openFixture(page);
  await dropAt(page, { x: 0.3, y: 0.7 });
  const saved = await fraction(page);
  await toggle(page).click();
  const previousX = (await toggle(page).boundingBox())!.x;
  await page.getByRole("separator", { name: "Resize chat and learning panel" }).focus();
  await page.keyboard.press("ArrowRight");
  await expectFraction(page, saved);
  expect((await toggle(page).boundingBox())!.x).toBeGreaterThan(previousX);
  await expectInwardPopup(page);
  await page.getByRole("button", { name: "Focus learning panel", exact: true }).click();
  await expectFraction(page, saved);
  await expectInwardPopup(page);
  await page.getByRole("button", { name: "Close learning panel", exact: true }).click();
  await expectFraction(page, saved, page.locator(".workspace"));
  await expectInwardPopup(page, page.locator(".workspace"));
  await page.getByRole("button", { name: "Open learning panel", exact: true }).click();
  await expectFraction(page, saved);
  await expectInwardPopup(page);

  await page.setViewportSize({ width: 390, height: 740 });
  await expectFraction(page, saved);
  await expectInwardPopup(page);
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await expectFraction(page, saved, page.locator(".workspace"));
  await expectInwardPopup(page, page.locator(".workspace"));
  await page.getByRole("button", { name: "Learning panel", exact: true }).click();
  await page.setViewportSize({ width: 740, height: 360 });
  await expectFraction(page, saved);
  await expectInwardPopup(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(740);
  await toggle(page).click();
  await expect(panel(page)).toBeHidden();
});

test("pointer cancellation, blur, and Escape put the button back and release dragging", async ({ page }) => {
  await openFixture(page);
  for (const reason of ["pointercancel", "blur"] as const) {
    await toggle(page).evaluate((element) => {
      element.addEventListener("pointerdown", (event) => {
        element.setAttribute("data-test-pointer-id", String((event as PointerEvent).pointerId));
      }, { once: true });
    });
    const target = await spot(learningArea(page), { x: 0.25, y: 0.75 });
    await startDrag(page);
    await page.mouse.move(target.x, target.y, { steps: 6 });
    await expect(floating(page)).toHaveAttribute("data-dragging", "true");
    if (reason === "pointercancel") {
      await toggle(page).evaluate((element) => element.dispatchEvent(new PointerEvent("pointercancel", {
        pointerId: Number(element.getAttribute("data-test-pointer-id")), pointerType: "mouse", bubbles: true,
      })));
    } else {
      await page.evaluate(() => window.dispatchEvent(new Event("blur")));
    }
    await expectHome(page);
    await expect(page.locator(".glossary-move-shield")).toHaveCount(0);
    await expect(page.locator("body")).not.toHaveClass(/glossary-moving/);
    await page.mouse.move(target.x + 30, target.y + 20);
    await page.mouse.up();
    await expectHome(page);
    await expect(floating(page)).toHaveAttribute("data-state", "closed");
  }
  await toggle(page).click();
  const target = await spot(learningArea(page), { x: 0.25, y: 0.75 });
  await startDrag(page);
  await page.mouse.move(target.x, target.y, { steps: 5 });
  await page.keyboard.press("Escape");
  await expectHome(page);
  await expect(page.locator(".glossary-move-shield")).toHaveCount(0);
  await expect(floating(page)).toHaveAttribute("data-state", "pinned");
  await page.mouse.up();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toBeHidden();
  await dropAt(page, { x: 0.25, y: 0.75 });
  await page.mouse.move(5, 5);
  await toggle(page).click();
  await expectInwardPopup(page);
});

test.describe("touch glossary movement", () => {
  test.use({ hasTouch: true, viewport: { width: 390, height: 740 } });

  test("a native touch drag moves it without toggling, while a tap opens and closes", async ({ page, context, browserName }) => {
    test.skip(browserName !== "chromium", "Native touch input uses Chromium's DevTools protocol.");
    await openFixture(page);
    const workspace = page.locator(".workspace");
    await expectHome(page, workspace);
    const start = await center(page);
    const target = await spot(workspace, { x: 0.3, y: 0.7 });
    await toggle(page).evaluate((element) => {
      element.addEventListener("pointerdown", (event) => {
        element.setAttribute("data-test-pointer-id", String((event as PointerEvent).pointerId));
      }, { once: true });
    });
    const touch = await context.newCDPSession(page);
    await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ ...start, id: 1 }] });
    for (let step = 1; step <= 5; step++) {
      await touch.send("Input.dispatchTouchEvent", {
        type: "touchMove", touchPoints: [{
          x: start.x + (target.x - start.x) * step / 5,
          y: start.y + (target.y - start.y) * step / 5, id: 1,
        }],
      });
    }
    await expect(floating(page)).toHaveAttribute("data-dragging", "true");
    expect(await toggle(page).evaluate((element) =>
      element.hasPointerCapture(Number(element.getAttribute("data-test-pointer-id"))),
    )).toBe(true);
    await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    await touch.detach();
    await expectAt(page, target, workspace);
    await expect(floating(page)).toHaveAttribute("data-state", "closed");
    await expect(page.locator(".glossary-move-shield")).toHaveCount(0);
    await toggle(page).tap();
    await expect(floating(page)).toHaveAttribute("data-state", "pinned");
    await expectInwardPopup(page, workspace);
    await toggle(page).tap();
    await expect(panel(page)).toBeHidden();
  });
});
