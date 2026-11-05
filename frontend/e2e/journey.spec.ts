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

test("a learner goes from upload to quiz and feedback", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));

  await uploadSample(page);
  await expect(page.locator(".mock-banner")).toContainText("fake");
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

  // Suggestions.
  await suggest(page, "Show me visually");
  await expect(page.locator(".learning .visual table")).toBeVisible();
  await expect(page.locator(".visual-link")).toHaveCount(1);
  await suggest(page, "Quiz me");
  await expect(page.locator(".learning .quiz")).toHaveCount(0);

  // Quiz: right after a retry, wrong twice, and right the first time.
  const questions = page.locator(".teacher .quiz-question");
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

  // Feedback.
  await page.getByRole("group", { name: "How clear was this?" }).getByLabel("4").check();
  await page.fill("#feedback-comment", "Nice");
  await page.getByRole("button", { name: "Send feedback" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Thanks" })).toBeVisible();

  // Everything comes back after a reload.
  await page.reload();
  await expect(page.locator(".quiz-score")).toBeVisible();
  await expect(page.locator(".learning .visual")).toHaveCount(1);
  await expect(page.locator("#feedback-comment")).toHaveValue("Nice");
  expect(errors).toEqual([]);
});

test("the page stacks on a phone without sideways scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await uploadSample(page);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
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
