import { expect, Page, test } from "@playwright/test";
import { join } from "node:path";

const SAMPLE = join(import.meta.dirname, "sample-paper.pdf");
const divider = (page: Page) => page.getByRole("separator", {
  name: "Resize chat and learning panel",
});
const tab = (page: Page, name: string) => page.getByRole("tab", { name, exact: true });

async function uploadSample(page: Page) {
  await page.goto("/");
  await page.setInputFiles("#paper", SAMPLE);
  await page.getByRole("button", { name: "Create my guide" }).click();
  await expect(divider(page)).toBeVisible();
}

async function widths(page: Page) {
  return page.evaluate(() => {
    const width = (selector: string) =>
      document.querySelector(selector)!.getBoundingClientRect().width;
    return {
      chat: width(".teacher"),
      artifacts: width(".artifact-panel"),
      workspace: width(".workspace"),
    };
  });
}

async function expectBalancedLayout(page: Page) {
  const measured = await widths(page);
  expect(measured.chat).toBeGreaterThanOrEqual(319);
  expect(measured.artifacts).toBeGreaterThanOrEqual(359);
  expect(Math.abs(measured.chat + measured.artifacts - measured.workspace)).toBeLessThan(2);
  expect(await page.evaluate(() =>
    document.documentElement.scrollWidth <= window.innerWidth,
  )).toBe(true);
  const value = Number(await divider(page).getAttribute("aria-valuenow"));
  expect(Math.abs(value - measured.chat / measured.workspace * 100)).toBeLessThanOrEqual(1);
  return measured;
}

async function startDrag(page: Page, y?: number) {
  const box = (await divider(page).boundingBox())!;
  const point = { x: box.x + box.width / 2, y: y ?? box.y + box.height / 2 };
  await page.mouse.move(point.x, point.y);
  await page.mouse.down();
  return point;
}

async function dragBy(page: Page, change: number) {
  const start = await startDrag(page);
  await page.mouse.move(start.x + change, start.y, { steps: 6 });
  await page.mouse.up();
}

test("desktop divider resizes both panes and clamps to readable limits", async ({ page }) => {
  await uploadSample(page);
  await expect(divider(page)).toHaveAttribute("aria-orientation", "vertical");
  await expect(divider(page)).toHaveCSS("cursor", "col-resize");
  const initial = await expectBalancedLayout(page);

  await dragBy(page, 120);
  const changed = await expectBalancedLayout(page);
  expect(changed.chat - initial.chat).toBeCloseTo(120, 0);
  expect(initial.artifacts - changed.artifacts).toBeCloseTo(120, 0);

  let start = await startDrag(page);
  await page.mouse.move(1, start.y, { steps: 8 });
  await page.mouse.up();
  const minimum = await expectBalancedLayout(page);
  expect(minimum.chat).toBeCloseTo(320, 0);
  expect(await divider(page).getAttribute("aria-valuenow"))
    .toBe(await divider(page).getAttribute("aria-valuemin"));

  start = await startDrag(page);
  await page.mouse.move(page.viewportSize()!.width - 1, start.y, { steps: 8 });
  await page.mouse.up();
  const maximum = await expectBalancedLayout(page);
  expect(maximum.artifacts).toBeCloseTo(360, 0);
  expect(await divider(page).getAttribute("aria-valuenow"))
    .toBe(await divider(page).getAttribute("aria-valuemax"));
});

test("keyboard resizing exposes its value and double-click restores the default split", async ({ page }) => {
  await uploadSample(page);
  const initial = await widths(page);
  await divider(page).focus();
  await page.keyboard.press("ArrowRight");
  expect((await widths(page)).chat).toBeGreaterThan(initial.chat);
  await expect(divider(page)).toBeFocused();
  await page.keyboard.press("ArrowLeft");
  expect((await widths(page)).chat).toBeCloseTo(initial.chat, 0);

  await page.keyboard.press("Home");
  expect((await expectBalancedLayout(page)).chat).toBeCloseTo(320, 0);
  await page.keyboard.press("ArrowLeft");
  expect((await widths(page)).chat).toBeCloseTo(320, 0);
  await page.keyboard.press("End");
  expect((await expectBalancedLayout(page)).artifacts).toBeCloseTo(360, 0);
  await page.keyboard.press("ArrowRight");
  expect((await widths(page)).artifacts).toBeCloseTo(360, 0);

  await divider(page).dblclick();
  expect((await widths(page)).chat).toBeCloseTo(initial.chat, 0);
  await page.reload();
  await expect(divider(page)).toBeVisible();
  expect((await expectBalancedLayout(page)).chat).toBeCloseTo(initial.chat, 0);
});

test("dragging across a running visual preserves the iframe, selected tab, and chat draft", async ({ page }) => {
  await uploadSample(page);
  const frameLoads: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/frame")) frameLoads.push(request.url());
  });
  await page.getByRole("button", { name: "Show me visually", exact: true }).click();
  await expect(tab(page, "Visuals")).toHaveAttribute("aria-selected", "true");
  const iframe = page.locator('.artifact-pane.active .group-item.active iframe[sandbox="allow-scripts"]');
  const frame = page.frameLocator('.artifact-pane.active .group-item.active iframe[sandbox="allow-scripts"]');
  await frame.locator("#mock-slider").fill("7");
  await page.locator("#chat-input").fill("Keep this unfinished question");
  const initial = await widths(page);
  const frameBox = (await iframe.boundingBox())!;
  // Cross the iframe while holding the drag. Its document must not swallow pointerup.
  const start = await startDrag(page, frameBox.y + Math.min(80, frameBox.height / 2));
  await page.mouse.move(frameBox.x + frameBox.width - 20, start.y, { steps: 12 });
  await expect(page.locator(".workspace-resize-shield")).toBeVisible();
  await expect(frame.locator("#mock-output")).toHaveText("7");
  await page.mouse.up();
  await expect(page.locator(".workspace-resize-shield")).toHaveCount(0);
  expect((await expectBalancedLayout(page)).chat).toBeGreaterThan(initial.chat + 100);
  await expect(tab(page, "Visuals")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("#chat-input")).toHaveValue("Keep this unfinished question");
  await expect(frame.locator("#mock-output")).toHaveText("7");
  expect(frameLoads).toHaveLength(1);
  // The interaction shield must be gone so the same iframe remains usable.
  await frame.locator("#mock-slider").fill("8");
  await expect(frame.locator("#mock-output")).toHaveText("8");
});

test("chosen widths return after artifact focus, closing the panel, and reloading", async ({ page }) => {
  await uploadSample(page);
  await dragBy(page, 120);
  const chosen = await widths(page);
  await page.getByRole("button", { name: "Focus learning panel", exact: true }).click();
  await expect(divider(page)).toBeHidden();
  expect((await widths(page)).artifacts).toBeCloseTo(chosen.workspace, 0);
  await page.getByRole("button", { name: "Exit focus", exact: true }).click();
  await expect(divider(page)).toBeVisible();
  expect((await widths(page)).chat).toBeCloseTo(chosen.chat, 0);

  await page.getByRole("button", { name: "Close learning panel", exact: true }).click();
  await expect(divider(page)).toBeHidden();
  expect((await widths(page)).chat).toBeCloseTo(chosen.workspace, 0);
  await page.getByRole("button", { name: "Open learning panel", exact: true }).click();
  await expect(divider(page)).toBeVisible();
  expect((await widths(page)).chat).toBeCloseTo(chosen.chat, 0);

  await page.reload();
  await expect(divider(page)).toBeVisible();
  expect((await expectBalancedLayout(page)).chat).toBeCloseTo(chosen.chat, 0);
});

test("narrowing reclamps both panes, mobile hides the divider, and growing restores the choice", async ({ page }) => {
  await uploadSample(page);
  await divider(page).focus();
  await page.keyboard.press("Home");
  const chosen = await widths(page);
  await page.setViewportSize({ width: 900, height: 850 });
  await expect.poll(async () => (await widths(page)).chat).toBeCloseTo(320, 0);
  await expectBalancedLayout(page);

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(divider(page)).toBeHidden();
  await expect(page.locator(".artifact-panel")).toBeVisible();
  expect((await widths(page)).artifacts).toBeCloseTo(390, 0);
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await expect(page.locator(".teacher")).toBeVisible();
  await expect(divider(page)).toBeHidden();
  expect((await widths(page)).chat).toBeCloseTo(390, 0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);

  await page.setViewportSize({ width: 1280, height: 850 });
  await page.getByRole("button", { name: "Open learning panel", exact: true }).click();
  await expect(divider(page)).toBeVisible();
  await expect.poll(async () => (await widths(page)).chat).toBeCloseTo(chosen.chat, 0);
  await expectBalancedLayout(page);
});

test("pointer cancellation and window blur abort drags without leaving an input shield", async ({ page }) => {
  await uploadSample(page);
  for (const reason of ["pointercancel", "blur"] as const) {
    const before = await widths(page);
    await divider(page).evaluate((element) => {
      element.addEventListener("pointerdown", (event) => {
        element.setAttribute("data-test-pointer-id", String((event as PointerEvent).pointerId));
      }, { once: true });
    });
    const start = await startDrag(page);
    await page.mouse.move(start.x + 100, start.y, { steps: 5 });
    expect((await widths(page)).chat).toBeGreaterThan(before.chat + 90);
    if (reason === "pointercancel") {
      await divider(page).evaluate((element) => {
        element.dispatchEvent(new PointerEvent("pointercancel", {
          pointerId: Number(element.getAttribute("data-test-pointer-id")),
          pointerType: "mouse",
          bubbles: true,
        }));
      });
    } else {
      await page.evaluate(() => window.dispatchEvent(new Event("blur")));
    }
    await expect(page.locator(".workspace-resize-shield")).toHaveCount(0);
    await expect(page.locator(".workspace")).not.toHaveClass(/is-resizing/);
    expect((await widths(page)).chat).toBeCloseTo(before.chat, 0);
    await page.mouse.move(start.x + 180, start.y);
    expect((await widths(page)).chat).toBeCloseTo(before.chat, 0);
    await page.mouse.up();
    // Cancellation must not poison the next drag or leave pointer capture behind.
    await dragBy(page, 40);
    expect((await widths(page)).chat).toBeCloseTo(before.chat + 40, 0);
  }
  await expectBalancedLayout(page);
});
