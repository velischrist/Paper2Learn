import { expect, Page, test } from "@playwright/test";
import { join } from "node:path";

const SAMPLE = join(import.meta.dirname, "sample-paper.pdf");

async function uploadSample(page: Page) {
  await page.goto("/");
  await page.setInputFiles("#paper", SAMPLE);
  await page.getByRole("button", { name: "Create my guide" }).click();
  await expect(page.locator(".teacher")).toBeVisible();
}

/** Change what the browser sees for this session, to simulate a server-side failure. */
async function overrideSession(page: Page, changes: object) {
  await page.route("**/api/sessions/*", async (route) => {
    try {
      const response = await route.fetch();
      const session = await response.json();
      await route.fulfill({ response, json: { ...session, ...changes } });
    } catch {
      // The page reloaded while this request was in flight.
    }
  });
}

async function suggest(page: Page, name: string) {
  const replies = await page.locator(".teacher-message").count();
  await page.getByRole("button", { name, exact: true }).click();
  await expect(page.locator(".teacher-message")).toHaveCount(replies + 1);
}

const tab = (page: Page, name: string) => page.getByRole("tab", { name, exact: true });
const visualFrame = (page: Page) =>
  page.frameLocator('.artifact-pane.active .group-item.active iframe[sandbox="allow-scripts"]');
const paperFrame = (page: Page) => page.locator(".paper iframe");
const activePane = (page: Page) => page.locator(".artifact-pane.active");

test("a learner goes from upload to quiz and feedback", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));

  await uploadSample(page);
  await expect(page.locator(".mock-banner")).toContainText("fake");
  await expect(tab(page, "Guide")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("rect.node").first()).toBeVisible();

  // Glossary: closed until opened, and closes with Escape.
  const glossary = page.locator("#glossary-panel");
  await expect(glossary).toHaveCount(0);
  await page.getByRole("button", { name: "Terms to know" }).click();
  await expect(glossary).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(glossary).toHaveCount(0);

  // Source link.
  await page.locator(".learning .source-link").first().click();
  await expect(page.locator("dialog[open] blockquote")).not.toBeEmpty();
  await page.keyboard.press("Escape");

  // Typed message.
  await page.fill("#chat-input", "What is this about?");
  await page.keyboard.press("Enter");
  await expect(page.locator(".teacher-message").last()).toContainText("What is this about?");

  // A visual opens in the panel, with only a card in the chat.
  await suggest(page, "Show me visually");
  await expect(page.locator(".artifact-card")).toHaveCount(1);
  await expect(tab(page, "Visualizations")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".visual h2")).toHaveText("[MOCK] Slider demo");
  await expect(page.locator(".visual figcaption")).toContainText("Placeholder caption");
  await expect(page.locator(".teacher iframe, .learning iframe")).toHaveCount(0);

  // The visual runs its own script inside the sandbox.
  await visualFrame(page).locator("#mock-slider").fill("7");
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("7");

  await suggest(page, "Quiz me");
  await expect(page.locator(".artifact-card")).toHaveCount(2);
  await expect(tab(page, "Quizzes")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".teacher .quiz, .learning .quiz")).toHaveCount(0);

  // Quiz: right after a retry, wrong twice, and right the first time.
  const questions = page.locator(".artifact-panel .quiz-question");
  const option = (question: number, text: RegExp | string) =>
    questions.nth(question).getByRole("button", { name: text });

  await option(0, "Wrong A").click();
  await expect(questions.nth(0)).toContainText("Not quite");
  await expect(questions.nth(0).locator(".quiz-option.right")).toHaveCount(0);
  await option(0, "Right").click();
  await expect(questions.nth(0)).toContainText("Correct.");

  await option(1, "Wrong A").click();
  await expect(questions.nth(1)).toContainText("Not quite");
  await option(1, "Wrong B").click();
  await expect(questions.nth(1)).toContainText("Not this time.");
  await expect(questions.nth(1).locator(".quiz-option.right")).toHaveText("Right");

  await option(2, "Right").click();
  await expect(page.locator(".quiz-score")).toHaveText("1 of 3 right on the first try.");

  // Feedback is at the end of the guide.
  await tab(page, "Guide").click();
  await page.getByRole("group", { name: "How clear was this?" }).getByLabel("4").check();
  await page.fill("#feedback-comment", "Nice");
  await page.getByRole("button", { name: "Send feedback" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Thanks" })).toBeVisible();

  // Everything comes back after a reload.
  await page.reload();
  await expect(page.locator("#feedback-comment")).toHaveValue("Nice");
  await page.locator(".artifact-card", { hasText: "Quiz" }).click();
  await expect(page.locator(".quiz-score")).toBeVisible();
  await page.locator(".artifact-card", { hasText: "Visual" }).click();
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("3");
  expect(errors).toEqual([]);
});

test("switching tabs keeps a visual, the PDF, and the scroll position", async ({ page }) => {
  await uploadSample(page);
  const frameLoads: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/frame")) frameLoads.push(request.url());
  });

  await activePane(page).evaluate((pane) => (pane.scrollTop = 300));
  await tab(page, "Paper").click();
  await paperFrame(page).evaluate((frame) => (frame.dataset.kept = "yes"));
  await suggest(page, "Show me visually");
  await visualFrame(page).locator("#mock-slider").fill("7");

  await tab(page, "Guide").click();
  await expect(page.locator(".visual")).toBeHidden();
  expect(await activePane(page).evaluate((pane) => pane.scrollTop)).toBe(300);

  await tab(page, "Paper").click();
  await expect(paperFrame(page)).toHaveAttribute("data-kept", "yes");

  await tab(page, "Visualizations").click();
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("7");
  expect(frameLoads).toHaveLength(1);

  // The arrow keys move between tabs.
  await tab(page, "Visualizations").focus();
  await page.keyboard.press("ArrowLeft");
  await expect(tab(page, "Paper")).toHaveAttribute("aria-selected", "true");
  await expect(tab(page, "Paper")).toBeFocused();
});

test("the panel closes, the chat fills the width, and it reopens intact", async ({ page }) => {
  await uploadSample(page);
  await suggest(page, "Show me visually");
  await visualFrame(page).locator("#mock-slider").fill("7");
  const panel = page.locator(".artifact-panel");
  const chatWidth = async () => (await page.locator(".teacher").boundingBox())!.width;
  const beside = await chatWidth();
  expect(beside).toBeLessThan(800);

  await page.getByRole("button", { name: "Close artifacts" }).click();
  await expect(panel).toBeHidden();
  await expect(page.getByRole("button", { name: "Open artifacts" })).toBeFocused();
  expect(await chatWidth()).toBe(1280);

  await page.getByRole("button", { name: "Open artifacts" }).click();
  await expect(panel).toBeVisible();
  expect(await chatWidth()).toBe(beside);
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("7");

  // A card reopens a closed panel, and so does a new artifact.
  await page.getByRole("button", { name: "Close artifacts" }).click();
  await page.locator(".artifact-card").click();
  await expect(panel).toBeVisible();
  await page.getByRole("button", { name: "Close artifacts" }).click();
  await suggest(page, "Quiz me");
  await expect(page.locator(".artifact-panel .quiz")).toBeVisible();
});

test("the Paper tab shows the PDF and opens at a source's page", async ({ page }) => {
  await uploadSample(page);
  await tab(page, "Paper").click();
  await expect(paperFrame(page)).toHaveAttribute("src", /\/paper#page=1$/);
  const src = await paperFrame(page).getAttribute("src");
  const response = await page.request.get(src!);
  expect(response.headers()["content-type"]).toBe("application/pdf");

  await tab(page, "Guide").click();
  await page.locator(".learning li .source-link").last().click();
  await page.getByRole("button", { name: "Open page 2 in Paper" }).click();
  await expect(page.locator("dialog[open]")).toHaveCount(0);
  await expect(tab(page, "Paper")).toHaveAttribute("aria-selected", "true");
  await expect(paperFrame(page)).toHaveAttribute("src", /\/paper#page=2$/);
});

test("the chat and the panel scroll on their own in a fixed page", async ({ page }) => {
  await uploadSample(page);
  await page.setViewportSize({ width: 1280, height: 500 });
  for (const text of ["First question", "Second question", "Third question"]) {
    await page.locator(".suggestions button:enabled").first().waitFor();
    await page.fill("#chat-input", text);
    await page.keyboard.press("Enter");
    await expect(page.locator(".teacher-message").last()).toContainText(text);
  }

  const log = page.locator(".chat-log");
  const canScroll = (element: HTMLElement) => element.scrollHeight > element.clientHeight;
  expect(await log.evaluate(canScroll)).toBe(true);
  expect(await activePane(page).evaluate(canScroll)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBe(500);

  const chatTop = await log.evaluate((element) => element.scrollTop);
  await activePane(page).evaluate((pane) => (pane.scrollTop = 200));
  expect(await log.evaluate((element) => element.scrollTop)).toBe(chatTop);
});

test("visuals share one tab, and chat cards pick the right one", async ({ page }) => {
  await uploadSample(page);
  await expect(page.getByRole("tablist").getByRole("tab")).toHaveCount(4);
  await tab(page, "Visualizations").click();
  await expect(activePane(page)).toContainText("No visualizations yet");
  await tab(page, "Quizzes").click();
  await expect(activePane(page)).toContainText("No quizzes yet");

  await suggest(page, "Show me visually");
  await expect(page.getByLabel("Choose a visualization")).toHaveCount(0);
  await visualFrame(page).locator("#mock-slider").fill("7");

  await suggest(page, "Show me visually");
  await expect(page.getByRole("tablist").getByRole("tab")).toHaveCount(4);
  const picker = page.getByLabel("Choose a visualization");
  await expect(picker.locator("option")).toHaveCount(2);
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("3"); // The new one.

  // The first chat card brings back the first visual, with its state intact.
  await tab(page, "Guide").click();
  await page.locator(".artifact-card").first().click();
  await expect(tab(page, "Visualizations")).toHaveAttribute("aria-selected", "true");
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("7");
  await expect(page.locator(".artifact-card").first()).toHaveClass(/shown/);
  await expect(page.locator(".artifact-card").last()).not.toHaveClass(/shown/);

  // So does the picker.
  await picker.selectOption({ index: 0 });
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("3");
});

test("many visuals fit in the picker without breaking the layout", async ({ page }) => {
  await uploadSample(page);
  const visuals = Array.from({ length: 14 }, (_, index) => ({
    id: `v${index}`,
    title: `A long visual title that needs to be cut short, number ${index}`,
    caption: "Caption",
    source_ids: [],
    message_id: index,
  }));
  await overrideSession(page, { visuals });
  await page.reload();
  await tab(page, "Visualizations").click();

  await expect(page.getByLabel("Choose a visualization").locator("option")).toHaveCount(14);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(1280);
  await expect(page.getByRole("button", { name: "Close artifacts" })).toBeInViewport();
});

test("a phone shows one view at a time", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await uploadSample(page);
  const noSidewaysScroll = async () =>
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
    ).toBeLessThanOrEqual(0);
  const chat = page.locator(".teacher");
  const panel = page.locator(".artifact-panel");
  const view = (name: string) => page.getByRole("button", { name, exact: true });

  await expect(chat).toBeVisible();
  await expect(panel).toBeHidden();
  await noSidewaysScroll();

  await view("Artifacts").click();
  await expect(panel).toBeVisible();
  await expect(chat).toBeHidden();
  await expect(page.locator("rect.node").first()).toBeVisible();
  await noSidewaysScroll();

  // A new artifact doesn't take the learner away from the reply.
  await view("Chat").click();
  await suggest(page, "Show me visually");
  await expect(chat).toBeVisible();
  await expect(panel).toBeHidden();

  // Tapping its card does.
  await page.locator(".artifact-card").click();
  await expect(panel).toBeVisible();
  await expect(chat).toBeHidden();
  await visualFrame(page).locator("#mock-slider").fill("7");

  await view("Chat").click();
  await view("Artifacts").click();
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("7");
  await noSidewaysScroll();
});

test("an unusable upload explains why", async ({ page }) => {
  await page.goto("/");
  await page.setInputFiles("#paper", {
    name: "notes.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("not really a pdf"),
  });
  await page.getByRole("button", { name: "Create my guide" }).click();
  await expect(page.getByRole("alert")).toContainText("not a PDF");
});

test("a failed guide offers a retry", async ({ page }) => {
  await uploadSample(page);
  await overrideSession(page, { status: "failed", error: "Simulated failure.", guide: null });
  await page.reload();

  await expect(page.getByRole("alert")).toContainText("Simulated failure.");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("a lost message keeps the draft, and sending again works", async ({ page }) => {
  await uploadSample(page);
  await page.route("**/messages", (route) => route.abort());
  await page.fill("#chat-input", "Please keep this draft");
  await page.keyboard.press("Enter");
  await expect(page.locator(".chat-form .error")).toBeVisible();
  await expect(page.locator("#chat-input")).toHaveValue("Please keep this draft");

  await page.unroute("**/messages");
  await page.keyboard.press("Enter");
  await expect(page.locator(".teacher-message").last()).toContainText("Please keep this draft");
  await expect(page.locator("#chat-input")).toHaveValue("");
});

test("a failed reply shows an error, offers a retry, and keeps the guide", async ({ page }) => {
  await uploadSample(page);
  await page.fill("#chat-input", "Hello");
  await page.keyboard.press("Enter");
  await expect(page.locator(".teacher-message")).toHaveCount(1);

  await overrideSession(page, {
    chat_status: "failed",
    chat_error: "Simulated teacher failure.",
  });
  await page.reload();
  await expect(page.locator(".chat-error")).toContainText("Simulated teacher failure.");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  await expect(page.locator(".learning h1")).toBeVisible();
});

test("an unknown session is explained", async ({ page }) => {
  await page.goto("/?session=doesnotexist");
  await expect(page.getByRole("alert")).toContainText("no longer exists");
});
