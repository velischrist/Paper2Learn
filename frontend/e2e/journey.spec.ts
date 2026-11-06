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
  const suggestion = page.getByRole("button", { name, exact: true });
  if (await suggestion.isVisible()) {
    await suggestion.click();
  } else {
    await page.getByRole("button", { name: "Learning tools", exact: true }).click();
    await page.getByRole("group", { name: "Learning tools", exact: true })
      .getByRole("button", { name, exact: true }).click();
  }
  await expect(page.locator(".teacher-message")).toHaveCount(replies + 1);
}

const tab = (page: Page, name: string) => page.getByRole("tab", { name, exact: true });
const visualFrame = (page: Page) =>
  page.frameLocator('.artifact-pane.active .group-item.active iframe[sandbox="allow-scripts"]');
const paperFrame = (page: Page) => page.locator(".paper iframe");
const activePane = (page: Page) => page.locator(".artifact-pane.active");

async function chooseVisual(page: Page, id: string) {
  const menu = page.getByRole("menu", { name: "Browse visuals", exact: true });
  if (!await menu.isVisible()) await page.getByRole("button", { name: "Browse visuals", exact: true }).click();
  await menu.locator(`[role="menuitemradio"][data-visual-id="${id}"]`).click();
}

type MessageContext = { kind: "visual" | "quiz" | "argument"; id: string };
type MessagePayload = { content: string; request_id: string; context: MessageContext | null };

async function readSession(page: Page) {
  const id = new URL(page.url()).searchParams.get("session");
  const response = await page.request.get(`/api/sessions/${id}`);
  expect(response.ok()).toBe(true);
  return response.json();
}

async function sendTyped(page: Page, content: string): Promise<MessagePayload> {
  const replies = await page.locator(".teacher-message").count();
  const sent = page.waitForRequest((request) =>
    request.method() === "POST" && request.url().endsWith("/messages"),
  );
  await page.fill("#chat-input", content);
  await page.keyboard.press("Enter");
  const request = await sent;
  await expect(page.locator(".teacher-message")).toHaveCount(replies + 1);
  return request.postDataJSON();
}

test("a learner goes from upload to quiz and feedback", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));

  await uploadSample(page);
  await expect(page.locator(".mock-banner")).toContainText("fake");
  await expect(tab(page, "Guide")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("rect.node").first()).toBeVisible();

  // Glossary: closed until opened, and closes with Escape.
  const glossary = page.locator("#glossary-panel");
  await expect(glossary).toBeHidden();
  await page.getByRole("button", { name: "Glossary", exact: true }).click();
  await expect(glossary).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(glossary).toBeHidden();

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
  await expect(tab(page, "Visuals")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".artifact-heading h2")).toHaveText("[MOCK] Slider demo");
  await expect(page.locator(".visual figcaption")).toHaveCount(0);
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
  await page.locator("summary").filter({ hasText: "Share feedback" }).click();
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

test("glossary previews keep focus and can be pinned while chatting", async ({ page }) => {
  await uploadSample(page);
  const trigger = page.getByRole("button", { name: "Glossary", exact: true });
  const glossary = page.getByRole("dialog", { name: "Glossary", exact: true });
  const composer = page.locator("#chat-input");
  await composer.fill("A question I am still writing");
  await trigger.hover();
  await expect(glossary).toBeVisible();
  await expect(composer).toBeFocused();

  // Moving from the trigger into the floating panel must not dismiss its content.
  await glossary.hover();
  await expect(glossary.locator("dt").filter({ hasText: "Mock term 1" })).toBeVisible();
  await expect(composer).toBeFocused();
  await composer.hover();
  await expect(glossary).toBeHidden();

  await trigger.click();
  await expect(glossary).toBeVisible();
  await expect(trigger).toHaveAttribute("aria-pressed", "true");
  await composer.click();
  await composer.press("End");
  await composer.pressSequentially(" before sending");
  await expect(glossary).toBeVisible();
  await expect(composer).toHaveValue("A question I am still writing before sending");

  await page.keyboard.press("Escape");
  await expect(glossary).toBeHidden();
  await expect(trigger).toBeFocused();
  await expect(trigger).toHaveAttribute("aria-pressed", "false");
});

test("an inline term opens its definition and returns focus on Escape", async ({ page }) => {
  await uploadSample(page);
  await page.fill("#chat-input", "Could you explain Mock term 3?");
  await page.keyboard.press("Enter");
  const term = page.locator(".teacher-message").getByRole("button", {
    name: "Define Mock term 3", exact: true,
  });
  await expect(term).toBeVisible();
  await term.click();
  const glossary = page.getByRole("dialog", { name: "Glossary", exact: true });
  await expect(glossary).toBeVisible();
  const definition = glossary.locator(".glossary-entry[data-selected='true']");
  await expect(definition.locator("dt")).toContainText("Mock term 3");
  await expect(definition.locator("dt")).toBeInViewport();
  await expect(definition.locator("dt")).toBeFocused();
  await expect(definition.locator("dd")).toContainText("[MOCK] Placeholder definition.");
  await page.keyboard.press("Escape");
  await expect(glossary).toBeHidden();
  await expect(term).toBeFocused();
});

test("the argument shows the selected step using pointer and keyboard", async ({ page }) => {
  await uploadSample(page);
  const detail = page.locator(".argument-detail");
  const second = page.getByRole("button", { name: "Step 2: Mock proposed approach", exact: true });
  await second.click();
  await expect(second).toHaveAttribute("aria-pressed", "true");
  await expect(detail).toContainText("Mock proposed approach");
  await expect(detail).toContainText("[MOCK] Placeholder step.");
  await expect(detail.locator(".source-link").first()).toBeVisible();

  const third = page.getByRole("button", { name: "Step 3: Mock first experiment", exact: true });
  await third.focus();
  await third.press("Enter");
  await expect(third).toHaveAttribute("aria-pressed", "true");
  await expect(second).toHaveAttribute("aria-pressed", "false");
  await expect(detail).toContainText("Mock first experiment");

  const fourth = page.getByRole("button", { name: "Step 4: Mock second experiment", exact: true });
  await fourth.focus();
  await fourth.press("Space");
  await expect(fourth).toHaveAttribute("aria-pressed", "true");
  await expect(detail).toContainText("Mock second experiment");
});

test("learning tools move into the menu after the first message", async ({ page }) => {
  await uploadSample(page);
  await expect(page.getByRole("button", { name: "Walk me through the main idea", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Explain more simply", exact: true })).toBeHidden();
  await page.fill("#chat-input", "What is the main idea?");
  await page.keyboard.press("Enter");
  await expect(page.locator(".teacher-message")).toHaveCount(1);
  await expect(page.locator(".chat-empty")).toBeHidden();
  const trigger = page.getByRole("button", { name: "Learning tools", exact: true });
  await expect(trigger).toHaveAttribute("aria-expanded", "false");
  await trigger.click();
  const menu = page.getByRole("group", { name: "Learning tools", exact: true });
  for (const name of ["Show me visually", "Quiz me", "Explain more simply"]) {
    await expect(menu.getByRole("button", { name, exact: true })).toBeEnabled();
  }
  await menu.getByRole("button", { name: "Explain more simply", exact: true }).click();
  await expect(page.locator(".teacher-message")).toHaveCount(2);
  await expect(menu).toBeHidden();
  await expect(trigger).toHaveAttribute("aria-expanded", "false");
});

test("the welcome uses this paper and the main-idea walkthrough asks about the whole paper", async ({ page }) => {
  await uploadSample(page);
  const session = await readSession(page);
  const paperTitle = "Coral recovery after heat stress";
  const mainIdea = "Coral colonies recover faster when nearby reefs retain diverse symbiotic algae.";
  await overrideSession(page, {
    guide: {
      ...session.guide,
      paper_title: paperTitle,
      summary: [{ text: mainIdea, source_ids: [] }, ...session.guide.summary.slice(1)],
    },
  });
  await page.reload();
  const welcome = page.locator(".chat-empty");
  await expect(welcome).toContainText(paperTitle);
  await expect(welcome).toContainText(mainIdea);
  await expect(welcome).not.toContainText(/attention|transformer/i);
  await expect(page.locator(".chat-context")).toBeHidden();

  // This primary action always starts from the whole paper, even after a step is selected.
  await page.getByRole("button", { name: "Step 2: Mock proposed approach", exact: true }).click();
  await expect(page.locator(".chat-context")).toContainText("Mock proposed approach");
  const sent = page.waitForRequest((request) =>
    request.method() === "POST" && request.url().endsWith("/messages"),
  );
  await page.getByRole("button", { name: "Walk me through the main idea", exact: true }).click();
  const payload = (await sent).postDataJSON() as MessagePayload;
  expect(payload.context).toBeNull();
  expect(payload.content).toContain("main idea");
  await expect(page.locator(".teacher-message")).toHaveCount(1);
  await expect(welcome).toBeHidden();
});

test("chat follows the chosen visual, clears scope, and restores the server's caption", async ({ page }) => {
  await uploadSample(page);
  await suggest(page, "Show me visually");
  await suggest(page, "Show me visually");
  const session = await readSession(page);
  const [older, newer] = session.visuals;
  const clientTitle = "A temporary title shown only in this browser";
  await overrideSession(page, {
    visuals: session.visuals.map((visual: { id: string }) =>
      visual.id === older.id ? { ...visual, title: clientTitle } : visual,
    ),
  });
  await page.reload();
  await tab(page, "Visuals").click();
  await chooseVisual(page, older.id);
  await expect(page.locator(".chat-context")).toContainText(clientTitle);

  const olderRequest = await sendTyped(page, "Explain this detail.");
  expect(olderRequest.context).toEqual({ kind: "visual", id: older.id });
  const olderMessage = page.locator(".message.user").filter({ hasText: "Explain this detail." });
  await expect(olderMessage.locator(".message-context")).toContainText(older.title);
  await expect(olderMessage.locator(".message-context")).not.toContainText(clientTitle);

  await chooseVisual(page, newer.id);
  const newerRequest = await sendTyped(page, "What matters most here?");
  expect(newerRequest.context).toEqual({ kind: "visual", id: newer.id });

  await page.getByRole("button", { name: "Ask about the whole paper", exact: true }).click();
  await expect(page.locator(".chat-context")).toBeHidden();
  const wholePaper = await sendTyped(page, "Give me the big picture.");
  expect(wholePaper.context).toBeNull();
  await page.reload();
  await expect(olderMessage.locator(".message-context")).toContainText(older.title);
  await expect(olderMessage.locator(".message-context")).not.toContainText(clientTitle);
  await expect(page.locator(".message.user").filter({ hasText: "Give me the big picture." })
    .locator(".message-context")).toHaveCount(0);
});

test("guide steps and quizzes provide their own chat scope", async ({ page }) => {
  await uploadSample(page);
  await expect(page.locator(".chat-context")).toBeHidden();
  await page.getByRole("button", { name: "Step 3: Mock first experiment", exact: true }).click();
  const argument = await sendTyped(page, "Explain this step.");
  expect(argument.context).toEqual({ kind: "argument", id: "n3" });
  await expect(page.locator(".message.user").last().locator(".message-context"))
    .toContainText("Mock first experiment");

  await suggest(page, "Quiz me");
  const session = await readSession(page);
  const quiz = session.quizzes.at(-1);
  await expect(page.locator(".chat-context")).toContainText(quiz.title);
  const quizRequest = await sendTyped(page, "Why does this answer work?");
  expect(quizRequest.context).toEqual({ kind: "quiz", id: quiz.id });
  await expect(page.locator(".message.user").last().locator(".message-context"))
    .toContainText(quiz.title);

  await tab(page, "Guide").click();
  await expect(page.locator(".chat-context")).toContainText("Mock first experiment");
  await tab(page, "Paper").click();
  await expect(page.locator(".chat-context")).toBeHidden();
});

test("a phone preserves artifact and guide selections when returning to chat", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await uploadSample(page);
  await suggest(page, "Show me visually");
  const session = await readSession(page);
  const visual = session.visuals[0];
  await page.locator(".artifact-card").click();
  await expect(page.locator(".artifact-panel")).toBeVisible();
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await expect(page.locator(".chat-context")).toContainText(visual.title);
  const visualRequest = await sendTyped(page, "Explain this detail.");
  expect(visualRequest.context).toEqual({ kind: "visual", id: visual.id });

  await page.getByRole("button", { name: "Learning panel", exact: true }).click();
  await tab(page, "Guide").click();
  await page.getByRole("button", { name: "Step 2: Mock proposed approach", exact: true }).click();
  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await expect(page.locator(".chat-context")).toContainText("Mock proposed approach");
  const argumentRequest = await sendTyped(page, "Explain this step.");
  expect(argumentRequest.context).toEqual({ kind: "argument", id: "n2" });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth))
    .toBeLessThanOrEqual(0);
});

test("resending a lost response keeps its original context despite a new selection", async ({ page }) => {
  await uploadSample(page);
  await suggest(page, "Show me visually");
  await suggest(page, "Show me visually");
  const session = await readSession(page);
  const [older, newer] = session.visuals;
  const originalTitle = "The original selected figure";
  const laterTitle = "The figure selected while sending";
  await overrideSession(page, {
    visuals: session.visuals.map((visual: { id: string }) => ({
      ...visual,
      title: visual.id === older.id ? originalTitle : laterTitle,
    })),
  });
  await page.reload();
  await tab(page, "Visuals").click();
  await chooseVisual(page, older.id);
  const requests: MessagePayload[] = [];
  let releaseFirst!: () => void;
  const firstRequest = new Promise<void>((resolve) => { releaseFirst = resolve; });
  await page.route("**/messages", async (route) => {
    requests.push(route.request().postDataJSON());
    if (requests.length === 1) {
      await firstRequest;
      // The server accepted the message, but its response never reaches the browser.
      await route.fetch();
      await route.abort();
    } else {
      await route.continue();
    }
  });
  const content = "Please explain this detail.";
  await page.fill("#chat-input", content);
  await page.keyboard.press("Enter");
  await expect.poll(() => requests.length).toBe(1);
  await expect(page.locator("#chat-input")).not.toBeEditable();
  await expect(page.getByRole("button", { name: "Ask about the whole paper", exact: true }))
    .toBeDisabled();
  await chooseVisual(page, newer.id);
  await expect(page.locator(".chat-context")).toContainText(originalTitle);
  releaseFirst();
  await expect(page.locator(".chat-form .error")).toBeVisible();
  await expect(page.locator("#chat-input")).toBeEditable();
  await expect(page.locator("#chat-input")).toHaveValue(content);
  await expect(page.locator(".chat-context")).toContainText(originalTitle);
  await expect(page.locator(".chat-context")).not.toContainText(laterTitle);
  await page.getByRole("button", { name: "Learning tools", exact: true }).click();
  await expect(page.getByRole("group", { name: "Learning tools", exact: true })
    .getByRole("button", { name: "Show me visually", exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "Learning tools", exact: true }).click();
  await page.locator("#chat-input").focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".teacher-message").last()).toContainText(content);
  expect(requests).toHaveLength(2);
  expect(requests[0].context).toEqual({ kind: "visual", id: older.id });
  expect(requests[1]).toEqual(requests[0]);
  const restored = await readSession(page);
  const accepted = restored.messages.filter((message: { role: string; content: string }) =>
    message.role === "user" && message.content === content,
  );
  expect(accepted).toHaveLength(1);
  expect(accepted[0].context).toMatchObject({ kind: "visual", id: older.id, label: older.title });
  await page.unroute("**/messages");
  const next = await sendTyped(page, "Now explain the other one.");
  expect(next.context).toEqual({ kind: "visual", id: newer.id });
  expect(next.request_id).not.toBe(requests[0].request_id);
});

test("switching tabs keeps a visual, the PDF, and the scroll position", async ({ page }) => {
  await uploadSample(page);
  const frameLoads: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/frame")) frameLoads.push(request.url());
  });

  await activePane(page).evaluate((pane) => (pane.scrollTop = 300));
  const guideScrollTop = await activePane(page).evaluate((pane) => pane.scrollTop);
  expect(guideScrollTop).toBeGreaterThan(0);
  await tab(page, "Paper").click();
  await paperFrame(page).evaluate((frame) => (frame.dataset.kept = "yes"));
  await suggest(page, "Show me visually");
  await visualFrame(page).locator("#mock-slider").fill("7");

  await tab(page, "Guide").click();
  await expect(page.locator(".visual")).toBeHidden();
  expect(await activePane(page).evaluate((pane) => pane.scrollTop)).toBe(guideScrollTop);

  await tab(page, "Paper").click();
  await expect(paperFrame(page)).toHaveAttribute("data-kept", "yes");

  await tab(page, "Visuals").click();
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("7");
  expect(frameLoads).toHaveLength(1);

  // The arrow keys move between tabs.
  await tab(page, "Visuals").focus();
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

  await page.getByRole("button", { name: "Close learning panel" }).click();
  await expect(panel).toBeHidden();
  await expect(page.getByRole("button", { name: "Open learning panel" })).toBeFocused();
  expect(await chatWidth()).toBe(1280);

  await page.getByRole("button", { name: "Open learning panel" }).click();
  await expect(panel).toBeVisible();
  expect(await chatWidth()).toBe(beside);
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("7");

  // A card reopens a closed panel, and so does a new artifact.
  await page.getByRole("button", { name: "Close learning panel" }).click();
  await page.locator(".artifact-card").click();
  await expect(panel).toBeVisible();
  await page.getByRole("button", { name: "Close learning panel" }).click();
  await suggest(page, "Quiz me");
  await expect(page.locator(".artifact-panel .quiz")).toBeVisible();
});

test("focusing an artifact keeps its iframe, scroll position, and chat draft", async ({ page }) => {
  await uploadSample(page);
  await page.setViewportSize({ width: 1280, height: 500 });
  const frameLoads: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/frame")) frameLoads.push(request.url());
  });
  await suggest(page, "Show me visually");
  await visualFrame(page).locator("#mock-slider").fill("7");
  await page.fill("#chat-input", "Keep this question while I inspect the figure");
  await tab(page, "Guide").click();
  const pane = activePane(page);
  await pane.evaluate((element) => (element.scrollTop = 100));
  const scrollTop = await pane.evaluate((element) => element.scrollTop);
  expect(scrollTop).toBeGreaterThan(0);

  await page.getByRole("button", { name: "Focus learning panel", exact: true }).click();
  await expect(page.locator(".teacher")).toBeHidden();
  await expect(page.locator(".artifact-panel")).toBeVisible();
  expect((await page.locator(".artifact-panel").boundingBox())!.width).toBe(1280);
  expect(await pane.evaluate((element) => element.scrollTop)).toBe(scrollTop);
  await tab(page, "Visuals").click();
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("7");
  await tab(page, "Guide").click();
  expect(await pane.evaluate((element) => element.scrollTop)).toBe(scrollTop);

  await page.getByRole("button", { name: "Exit focus", exact: true }).click();
  await expect(page.locator(".teacher")).toBeVisible();
  await expect(page.locator("#chat-input")).toHaveValue(
    "Keep this question while I inspect the figure",
  );
  expect(await pane.evaluate((element) => element.scrollTop)).toBe(scrollTop);
  await tab(page, "Visuals").click();
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("7");
  expect(frameLoads).toHaveLength(1);
});

test("the Paper tab shows the PDF and opens at a source's page", async ({ page }) => {
  await uploadSample(page);
  await tab(page, "Paper").click();
  await expect(paperFrame(page)).toHaveAttribute("src", /\/paper#page=1$/);
  const src = await paperFrame(page).getAttribute("src");
  const response = await page.request.get(src!);
  expect(response.headers()["content-type"]).toBe("application/pdf");

  await tab(page, "Guide").click();
  await page.locator("summary").filter({ hasText: "Limitations" }).click();
  await page.locator(".learning details[open] .source-link").last().click();
  await page.getByRole("button", { name: "Open page 2 in Paper" }).click();
  await expect(page.locator("dialog[open]")).toHaveCount(0);
  await expect(tab(page, "Paper")).toHaveAttribute("aria-selected", "true");
  await expect(paperFrame(page)).toHaveAttribute("src", /\/paper#page=2$/);
});

test("the chat and the panel scroll on their own in a fixed page", async ({ page }) => {
  await uploadSample(page);
  await page.setViewportSize({ width: 1280, height: 500 });
  for (const text of ["First question", "Second question", "Third question"]) {
    await page.fill("#chat-input", text);
    await expect(page.getByRole("button", { name: "Send", exact: true })).toBeEnabled();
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
  await tab(page, "Visuals").click();
  await expect(activePane(page)).toContainText("No visualizations yet");
  await tab(page, "Quizzes").click();
  await expect(activePane(page)).toContainText("No quizzes yet");

  await suggest(page, "Show me visually");
  await expect(page.getByRole("button", { name: "Browse visuals", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Previous visual", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Next visual", exact: true })).toHaveCount(0);
  await expect(page.locator(".artifact-heading h2")).toHaveText("[MOCK] Slider demo");
  await visualFrame(page).locator("#mock-slider").fill("7");

  await suggest(page, "Show me visually");
  await expect(page.getByRole("tablist").getByRole("tab")).toHaveCount(4);
  const menu = page.getByRole("menu", { name: "Browse visuals", exact: true });
  await page.getByRole("button", { name: "Browse visuals", exact: true }).click();
  await expect(menu.getByRole("menuitemradio")).toHaveCount(2);
  await page.keyboard.press("Escape");
  await expect(page.locator(".artifact-heading h2")).toHaveText("[MOCK] Slider demo");
  await expect(activePane(page).getByText("Visual 2 of 2", { exact: true })).toBeVisible();
  await expect(page.locator(".group-item.active h2")).toHaveCount(0);
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("3"); // The new one.

  // The first chat card brings back the first visual, with its state intact.
  await tab(page, "Guide").click();
  await page.locator(".artifact-card").first().click();
  await expect(tab(page, "Visuals")).toHaveAttribute("aria-selected", "true");
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("7");
  await expect(page.locator(".artifact-card").first()).toHaveClass(/shown/);
  await expect(page.locator(".artifact-card").last()).not.toHaveClass(/shown/);

  // So does the visual browser, using stable IDs even when titles repeat.
  const session = await readSession(page);
  await chooseVisual(page, session.visuals.at(-1).id);
  await expect(visualFrame(page).locator("#mock-output")).toHaveText("3");
});

test("many visuals fit in the browser without breaking the layout", async ({ page }) => {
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
  await tab(page, "Visuals").click();

  await page.getByRole("button", { name: "Browse visuals", exact: true }).click();
  await expect(page.getByRole("menu", { name: "Browse visuals", exact: true }).getByRole("menuitemradio"))
    .toHaveCount(14);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(1280);
  await expect(page.getByRole("button", { name: "Close learning panel" })).toBeInViewport();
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

  await view("Learning panel").click();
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
  await view("Learning panel").click();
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
