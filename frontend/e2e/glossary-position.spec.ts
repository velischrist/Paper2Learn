import { expect, Locator, Page, test } from "@playwright/test";

type Corner = "top-left" | "top-right" | "bottom-left" | "bottom-right";
const corners: Corner[] = ["top-left", "bottom-left", "bottom-right", "top-right"];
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

async function expectCorner(page: Page, corner: Corner, boundary = learningArea(page)) {
  await expect(floating(page)).toHaveAttribute("data-corner", corner);
  await expectInside(toggle(page), boundary);
  await expect.poll(async () => {
    const outer = (await boundary.boundingBox())!;
    const button = (await toggle(page).boundingBox())!;
    const horizontal = corner.endsWith("left") ? button.x - outer.x
      : outer.x + outer.width - button.x - button.width;
    const vertical = corner.startsWith("top") ? button.y - outer.y
      : outer.y + outer.height - button.y - button.height;
    const horizontalInset = corner.endsWith("left") ? 8 : 24;
    return Math.max(Math.abs(horizontal - horizontalInset), Math.abs(vertical - 8));
  }).toBeLessThan(2);
}

async function expectInwardPopup(page: Page, corner: Corner, boundary = learningArea(page)) {
  await expectInside(panel(page), boundary);
  await expect(panel(page)).toHaveAttribute("data-placement", corner.startsWith("top") ? "below" : "above");
  const button = (await toggle(page).boundingBox())!;
  const popup = (await panel(page).boundingBox())!;
  if (corner.startsWith("top")) expect(popup.y).toBeGreaterThanOrEqual(button.y + button.height);
  else expect(popup.y + popup.height).toBeLessThanOrEqual(button.y + 1);
  const alignment = corner.endsWith("left") ? popup.x - button.x
    : popup.x + popup.width - button.x - button.width;
  expect(Math.abs(alignment)).toBeLessThan(2);
}

async function startDrag(page: Page) {
  const button = (await toggle(page).boundingBox())!;
  const start = { x: button.x + button.width / 2, y: button.y + button.height / 2 };
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  return start;
}

async function cornerTarget(boundary: Locator, corner: Corner) {
  const box = (await boundary.boundingBox())!;
  // Release inside the quadrant, away from its edge, so this checks snapping.
  return {
    x: box.x + box.width * (corner.endsWith("left") ? 0.2 : 0.8),
    y: box.y + box.height * (corner.startsWith("top") ? 0.2 : 0.8),
  };
}

async function dragToCorner(page: Page, corner: Corner, boundary = learningArea(page)) {
  const target = await cornerTarget(boundary, corner);
  await startDrag(page);
  await page.mouse.move(target.x, target.y, { steps: 8 });
  await page.mouse.up();
  await expectCorner(page, corner, boundary);
}

test("the button snaps to the learning panel's four corners and the popup opens inward", async ({ page }, testInfo) => {
  await openFixture(page);
  await expect(page.getByRole("button", { name: "Move glossary", exact: true })).toHaveCount(0);
  await expectCorner(page, "top-right");
  const tabs = (await page.getByRole("tablist", { name: "Learning panel" }).boundingBox())!;
  expect((await toggle(page).boundingBox())!.y).toBeGreaterThanOrEqual(tabs.y + tabs.height);

  for (const corner of corners) {
    await dragToCorner(page, corner);
    await expect(floating(page)).toHaveAttribute("data-state", "closed");
    await expect(panel(page)).toBeHidden();
    await toggle(page).click();
    await expect(floating(page)).toHaveAttribute("data-state", "pinned");
    await expectInwardPopup(page, corner);
    const screenshot = testInfo.outputPath(`glossary-${corner}.png`);
    await page.screenshot({ path: screenshot });
    await testInfo.attach(`Opened glossary: ${corner}`, { path: screenshot, contentType: "image/png" });
    await toggle(page).click();
    await expect(panel(page)).toBeHidden();
  }
});

test("a pinned glossary stays open and preserves the reader's scroll when moved", async ({ page }) => {
  await openFixture(page);
  await dragToCorner(page, "top-left");
  await toggle(page).click();
  await expectInwardPopup(page, "top-left");
  const beforeHeight = (await panel(page).boundingBox())!.height;
  const scrollTop = await panel(page).evaluate((element) => {
    element.scrollTop = element.scrollHeight;
    return element.scrollTop;
  });
  expect(scrollTop).toBeGreaterThan(0);
  const lastDefinition = panel(page).locator(".glossary-entry dd").last();
  await expect(lastDefinition).toBeInViewport({ ratio: 0.95 });
  for (const corner of ["top-right", "bottom-right", "bottom-left"] as Corner[]) {
    await dragToCorner(page, corner);
    await expect(floating(page)).toHaveAttribute("data-state", "pinned");
    await expectInwardPopup(page, corner);
    expect((await panel(page).boundingBox())!.height).toBeCloseTo(beforeHeight, 0);
    expect(await panel(page).evaluate((element) => element.scrollTop)).toBeCloseTo(scrollTop, 0);
    await expect(lastDefinition).toBeInViewport({ ratio: 0.95 });
  }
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
  await expectCorner(page, "top-right");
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

test("hover resumes directly after snapping away but waits for reentry when released over the button", async ({ page }) => {
  await openFixture(page);
  await dragToCorner(page, "top-left");
  await expect(floating(page)).toHaveAttribute("data-state", "closed");
  // The release point is in the quadrant, outside the newly snapped button.
  // No intermediate pointer exit should be needed before this first hover.
  await toggle(page).hover();
  await expect(floating(page)).toHaveAttribute("data-state", "preview");
  await expect(toggle(page)).toHaveAttribute("aria-pressed", "false");
  await page.mouse.move(5, 5);
  await expect(panel(page)).toBeHidden();

  // Make a real drag that returns to its original corner: release is now inside
  // the final button, so it must not accidentally schedule a hover preview.
  const start = await startDrag(page);
  await page.mouse.move(start.x + 80, start.y + 80, { steps: 4 });
  await expect(floating(page)).toHaveAttribute("data-dragging", "true");
  await page.mouse.move(start.x, start.y, { steps: 4 });
  await page.mouse.up();
  await expectCorner(page, "top-left");
  await page.waitForTimeout(260); // Longer than the preview delay after release.
  await expect(floating(page)).toHaveAttribute("data-state", "closed");
  await expect(panel(page)).toBeHidden();
  await page.mouse.move(5, 5);
  await toggle(page).hover();
  await expect(floating(page)).toHaveAttribute("data-state", "preview");
  await expect(toggle(page)).toHaveAttribute("aria-pressed", "false");
});

test("arrow keys select corner edges and Home resets to the default", async ({ page }) => {
  await openFixture(page);
  await toggle(page).focus();
  for (const [key, corner] of [
    ["ArrowLeft", "top-left"], ["ArrowDown", "bottom-left"],
    ["ArrowRight", "bottom-right"], ["ArrowUp", "top-right"],
    ["ArrowLeft", "top-left"], ["Home", "top-right"],
  ] as [string, Corner][]) {
    await page.keyboard.press(key);
    await expectCorner(page, corner);
    await expect(toggle(page)).toBeFocused();
    await expect(panel(page)).toBeHidden();
  }
  await page.reload();
  await expect(toggle(page)).toBeVisible();
  await expectCorner(page, "top-right");
});

test("the chosen corner survives closing the glossary and reloading", async ({ page }) => {
  await openFixture(page);
  await dragToCorner(page, "bottom-left");
  await toggle(page).click();
  await expectInwardPopup(page, "bottom-left");
  await page.keyboard.press("Escape");
  await expect(panel(page)).toBeHidden();
  await expectCorner(page, "bottom-left");
  await page.reload();
  await expect(toggle(page)).toBeVisible();
  await expectCorner(page, "bottom-left");
  await toggle(page).click();
  await expectInwardPopup(page, "bottom-left");
});

test("the same corner follows pane resizing, focus, closed-panel fallback, and mobile views", async ({ page }) => {
  await openFixture(page);
  await dragToCorner(page, "bottom-left");
  await toggle(page).click();
  const previousX = (await toggle(page).boundingBox())!.x;
  await page.getByRole("separator", { name: "Resize chat and learning panel" }).focus();
  await page.keyboard.press("ArrowRight");
  await expectCorner(page, "bottom-left");
  expect((await toggle(page).boundingBox())!.x).toBeGreaterThan(previousX);
  await expectInwardPopup(page, "bottom-left");
  await page.getByRole("button", { name: "Focus learning panel", exact: true }).click();
  await expectCorner(page, "bottom-left");
  await expectInwardPopup(page, "bottom-left");
  await page.getByRole("button", { name: "Close learning panel", exact: true }).click();
  await expectCorner(page, "bottom-left", page.locator(".workspace"));
  await expectInwardPopup(page, "bottom-left", page.locator(".workspace"));
  await page.getByRole("button", { name: "Open learning panel", exact: true }).click();
  await expectCorner(page, "bottom-left");
  await expectInwardPopup(page, "bottom-left");

  await page.setViewportSize({ width: 390, height: 740 });
  await expectCorner(page, "bottom-left");
  await expectInwardPopup(page, "bottom-left");
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await expectCorner(page, "bottom-left", page.locator(".workspace"));
  await expectInwardPopup(page, "bottom-left", page.locator(".workspace"));
  await page.getByRole("button", { name: "Learning panel", exact: true }).click();
  await page.setViewportSize({ width: 740, height: 360 });
  await expectCorner(page, "bottom-left");
  await expectInwardPopup(page, "bottom-left");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(740);
  await toggle(page).click();
  await expect(panel(page)).toBeHidden();
});

test("pointer cancellation, blur, and Escape restore the corner and release dragging", async ({ page }) => {
  await openFixture(page);
  for (const reason of ["pointercancel", "blur"] as const) {
    await toggle(page).evaluate((element) => {
      element.addEventListener("pointerdown", (event) => {
        element.setAttribute("data-test-pointer-id", String((event as PointerEvent).pointerId));
      }, { once: true });
    });
    const target = await cornerTarget(learningArea(page), "bottom-left");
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
    await expectCorner(page, "top-right");
    await expect(page.locator(".glossary-move-shield")).toHaveCount(0);
    await expect(page.locator("body")).not.toHaveClass(/glossary-moving/);
    await page.mouse.move(target.x + 30, target.y + 20);
    await page.mouse.up();
    await expectCorner(page, "top-right");
    await expect(floating(page)).toHaveAttribute("data-state", "closed");
  }
  await toggle(page).click();
  const target = await cornerTarget(learningArea(page), "bottom-left");
  await startDrag(page);
  await page.mouse.move(target.x, target.y, { steps: 5 });
  await page.keyboard.press("Escape");
  await expectCorner(page, "top-right");
  await expect(page.locator(".glossary-move-shield")).toHaveCount(0);
  await expect(floating(page)).toHaveAttribute("data-state", "pinned");
  await page.mouse.up();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toBeHidden();
  await dragToCorner(page, "bottom-left");
  await toggle(page).click();
  await expectInwardPopup(page, "bottom-left");
});

test.describe("touch glossary movement", () => {
  test.use({ hasTouch: true, viewport: { width: 390, height: 740 } });

  test("a native touch drag snaps without toggling, while a tap opens and closes", async ({ page, context, browserName }) => {
    test.skip(browserName !== "chromium", "Native touch input uses Chromium's DevTools protocol.");
    await openFixture(page);
    const workspace = page.locator(".workspace");
    await expectCorner(page, "top-right", workspace);
    const button = (await toggle(page).boundingBox())!;
    const start = { x: button.x + button.width / 2, y: button.y + button.height / 2 };
    const target = await cornerTarget(workspace, "bottom-left");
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
    await expectCorner(page, "bottom-left", workspace);
    await expect(floating(page)).toHaveAttribute("data-state", "closed");
    await expect(page.locator(".glossary-move-shield")).toHaveCount(0);
    await toggle(page).tap();
    await expect(floating(page)).toHaveAttribute("data-state", "pinned");
    await expectInwardPopup(page, "bottom-left", workspace);
    await toggle(page).tap();
    await expect(panel(page)).toBeHidden();
  });
});
