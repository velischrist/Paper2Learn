import { expect, Page, test } from "@playwright/test";
import { join } from "node:path";

const SAMPLE = join(import.meta.dirname, "sample-paper.pdf");

const ALL_TOOLS = ["visual", "quiz", "equation", "picture", "primer", "linkup"];

/**
 * Upload the sample paper. Most journeys want every tool, so they're all switched on
 * unless `allTools` is false; then the tools are those picked from `background`.
 */
async function uploadSample(page: Page, { background = "", allTools = true } = {}) {
  await page.goto("/");
  await page.setInputFiles("#paper", SAMPLE);
  if (background) await page.fill("#background", background);
  await page.getByRole("button", { name: "Create my guide" }).click();
  await expect(page.locator(".teacher")).toBeVisible();
  if (allTools) {
    const id = new URL(page.url()).searchParams.get("session");
    const response = await page.request.put(`/api/sessions/${id}/preferences`, { data: { tools: ALL_TOOLS } });
    expect(response.ok()).toBe(true);
    await page.reload();
    await expect(page.locator(".teacher")).toBeVisible();
  }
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
  const starts = page.getByRole("group", { name: "Other starting points", exact: true });
  for (const name of ["Show me visually", "Quiz me", "Break down an equation", "Show the big picture", "Teach me what the paper assumes", "Play Linkup"]) {
    await expect(starts.getByRole("button", { name, exact: true })).toBeVisible();
  }
  await page.fill("#chat-input", "What is the main idea?");
  await page.keyboard.press("Enter");
  await expect(page.locator(".teacher-message")).toHaveCount(1);
  await expect(page.locator(".chat-empty")).toBeHidden();
  const trigger = page.getByRole("button", { name: "Learning tools", exact: true });
  await expect(trigger).toHaveAttribute("aria-expanded", "false");
  await trigger.click();
  const menu = page.getByRole("group", { name: "Learning tools", exact: true });
  for (const name of ["Show me visually", "Quiz me", "Break down an equation", "Show the big picture", "Teach me what the paper assumes", "Play Linkup"]) {
    await expect(menu.getByRole("button", { name, exact: true })).toBeEnabled();
  }
  await menu.getByRole("button", { name: "Break down an equation", exact: true }).click();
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
  await expect(page.getByRole("tablist").getByRole("tab")).toHaveCount(8);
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
  await expect(page.getByRole("tablist").getByRole("tab")).toHaveCount(8);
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

test("an equation breakdown opens in its own tab and explains each part", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await uploadSample(page);
  await tab(page, "Equations").click();
  await expect(activePane(page)).toContainText("No equation breakdowns yet");

  await suggest(page, "Break down an equation");
  await expect(tab(page, "Equations")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".artifact-card")).toHaveCount(1);
  await expect(page.locator(".artifact-card")).toContainText("Equation");
  await expect(page.locator(".artifact-heading h2")).toHaveText("[MOCK] Equation breakdown");

  // Hovering a part of the rendered equation explains it.
  const pane = activePane(page);
  const detail = pane.locator(".equation-detail");
  await expect(detail).toContainText("Hover over or tap");
  await pane.locator('.equation-math [data-part="slope"]').first().hover();
  await expect(detail).toContainText("[MOCK] Slope");
  await expect(detail).toContainText("Effect on the result");
  await expect(pane.locator('.equation-math [data-part="slope"].is-active')).toHaveCount(1);

  // The keyboard reaches every part through the list below it.
  const intercept = pane.getByRole("button", { name: "[MOCK] Intercept", exact: true });
  await intercept.focus();
  await expect(intercept).toHaveAttribute("aria-pressed", "true");
  await expect(detail).toContainText("[MOCK] Intercept");

  // The breakdown scopes the next question, like a visual or quiz.
  await expect(page.locator(".chat-context")).toContainText("[MOCK] Equation breakdown");
  const sent = page.waitForRequest(
    (request) => request.method() === "POST" && request.url().endsWith("/messages"),
  );
  await page.fill("#chat-input", "Why is there a slope?");
  await page.keyboard.press("Enter");
  expect((await sent).postDataJSON().context).toMatchObject({ kind: "equation" });
  await expect(page.locator(".teacher-message")).toHaveCount(2);

  // It comes back after a reload.
  await page.reload();
  await tab(page, "Equations").click();
  await expect(page.locator(".artifact-heading h2")).toHaveText("[MOCK] Equation breakdown");
  expect(errors).toEqual([]);
});

test("every line of a stacked equation can be hovered, the last one included", async ({ page }) => {
  // Several equations on their own lines, like the d-pixel and its mask.
  await page.route("**/api/sessions/*", async (route) => {
    try {
      const response = await route.fetch();
      const session = await response.json();
      for (const artifact of session.artifacts ?? []) {
        if (artifact.kind !== "equation") continue;
        artifact.data.latex = String.raw`\begin{gathered} \htmlData{part=output}{y} = \htmlData{part=slope}{m}\,\htmlData{part=input}{x} \\ \htmlData{part=intercept}{b} \in \{0,1\}^{T} \end{gathered}`;
      }
      await route.fulfill({ response, json: session });
    } catch {
      // The page reloaded while this request was in flight.
    }
  });
  await uploadSample(page);
  await suggest(page, "Break down an equation");
  const pane = activePane(page);
  const detail = pane.locator(".equation-detail");
  // Hovering checks that the part itself receives the pointer, not something over it.
  await pane.locator('.equation-math [data-part="intercept"]').hover({ timeout: 5000 });
  await expect(detail).toContainText("[MOCK] Intercept");
  await pane.locator('.equation-math [data-part="slope"]').hover({ timeout: 5000 });
  await expect(detail).toContainText("[MOCK] Slope");
});

test("choosing an equation part from its list brings the equation back into view", async ({ page }) => {
  await uploadSample(page);
  await suggest(page, "Break down an equation");
  const pane = activePane(page);
  const scroller = pane.locator(".group-item.active");
  await scroller.evaluate((element) => {
    (element.querySelector(".equation") as HTMLElement).style.paddingBottom = "2000px";
    element.scrollTop = element.scrollHeight;
  });
  const slope = pane.locator('.equation-math [data-part="slope"]').first();
  await expect(slope).not.toBeInViewport();
  await pane.getByRole("button", { name: /Slope/ }).click();
  await expect(slope).toBeInViewport();
  await expect(slope).toHaveClass(/is-active/);
});

test("a big picture opens in its own tab, and exploring it spotlights each piece", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await uploadSample(page);
  await tab(page, "Big picture").click();
  await expect(activePane(page)).toContainText("No big pictures yet");

  await suggest(page, "Show the big picture");
  await expect(tab(page, "Big picture")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".artifact-card")).toHaveCount(1);
  await expect(page.locator(".artifact-card")).toContainText("Big picture");
  await expect(page.locator(".artifact-heading h2")).toHaveText("[MOCK] Big picture");

  // The painting is served by the backend and loads.
  const pane = activePane(page);
  const painting = pane.locator(".picture-frame img");
  await expect(painting).toBeVisible();
  await expect.poll(() => painting.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(1600);
  await expect(pane.locator(".picture-hotspot")).toHaveCount(3);

  // Hovering an object spotlights it and explains its role.
  const detail = pane.locator(".picture-detail");
  await expect(detail).toContainText("Hover over or tap");
  await pane.locator('.picture-hotspot[data-part="method"]').hover();
  await expect(detail).toContainText("[MOCK] Method");
  await expect(detail).toContainText("In the painting: the green square");
  await expect(detail).toContainText("Role in the big picture");
  await expect(pane.locator(".picture-spotlight")).toBeVisible();

  // The keyboard reaches every piece through the list below it.
  const result = pane.getByRole("button", { name: "[MOCK] Result", exact: true });
  await result.focus();
  await expect(result).toHaveAttribute("aria-pressed", "true");
  await expect(detail).toContainText("[MOCK] Result");

  // The picture scopes the next question, like a visual or quiz.
  await expect(page.locator(".chat-context")).toContainText("[MOCK] Big picture");
  const sent = page.waitForRequest(
    (request) => request.method() === "POST" && request.url().endsWith("/messages"),
  );
  await page.fill("#chat-input", "Why does the method matter?");
  await page.keyboard.press("Enter");
  expect((await sent).postDataJSON().context).toMatchObject({ kind: "picture" });
  await expect(page.locator(".teacher-message")).toHaveCount(2);

  // It comes back after a reload.
  await page.reload();
  await tab(page, "Big picture").click();
  await expect(page.locator(".artifact-heading h2")).toHaveText("[MOCK] Big picture");
  await expect(activePane(page).locator(".picture-frame img")).toBeVisible();
  expect(errors).toEqual([]);
});

test("Find it asks for each piece by its clue and keeps score", async ({ page }) => {
  await uploadSample(page);
  await suggest(page, "Show the big picture");
  const pane = activePane(page);
  await pane.getByRole("button", { name: "Find it", exact: true }).click();
  const game = pane.locator(".picture-game");
  await expect(game).toContainText("Clue 1 of 3");
  await expect(pane.locator(".picture-parts")).toHaveCount(0); // It would give answers away.

  // The mock clues name their shapes, so the test can play: "[MOCK] Find the blue circle."
  const objects: Record<string, string> = { "blue circle": "input", "green square": "method", "orange triangle": "result" };
  for (let round = 1; round <= 3; round += 1) {
    const clue = await game.locator(".picture-clue").innerText();
    const answer = Object.entries(objects).find(([shape]) => clue.includes(shape))![1];
    if (round === 1) {
      // A wrong guess resets the streak and says what was tapped.
      const wrong = Object.values(objects).find((id) => id !== answer)!;
      await pane.locator(`.picture-hotspot[data-part="${wrong}"]`).click();
      await expect(game).toContainText("Not that one");
    }
    await pane.locator(`.picture-hotspot[data-part="${answer}"]`).click();
    await expect(game).toContainText("Found it!");
    await expect(pane.locator(".picture-spotlight")).toBeVisible();
    await game.getByRole("button", { name: round < 3 ? "Next clue" : "See your score" }).click();
  }
  await expect(game).toContainText("You found all 3!");
  await expect(game).toContainText("2 on the first try. Best streak: 2.");
  await game.getByRole("button", { name: "Play again" }).click();
  await expect(game).toContainText("Clue 1 of 3");
});

test("a small object inside a larger one wins the tap, and has room to be tapped", async ({ page }) => {
  // An arch with a tiny figure under it, like ResNet's craftsman under the belt.
  await page.route("**/api/sessions/*", async (route) => {
    try {
      const response = await route.fetch();
      const session = await response.json();
      for (const artifact of session.artifacts ?? []) {
        if (artifact.kind !== "picture") continue;
        const [arch, figure] = artifact.data.parts;
        arch.box = { left: 0.2, top: 0.1, width: 0.5, height: 0.8 };
        figure.box = { left: 0.42, top: 0.5, width: 0.02, height: 0.04 };
      }
      await route.fulfill({ response, json: session });
    } catch {
      // The page reloaded while this request was in flight.
    }
  });
  await uploadSample(page);
  await suggest(page, "Show the big picture");
  const pane = activePane(page);
  const figure = pane.locator('.picture-hotspot[data-part="method"]');
  const frame = await pane.locator(".picture-frame").boundingBox();
  const box = (await figure.boundingBox())!;
  expect(box.width).toBeGreaterThanOrEqual(frame!.width * 0.08 - 1);
  expect(box.height).toBeGreaterThanOrEqual(frame!.height * 0.12 - 1);

  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect(pane.locator(".picture-detail")).toContainText("[MOCK] Method");
  // Outside the figure but inside the arch picks the arch.
  await page.mouse.click(frame!.x + frame!.width * 0.25, frame!.y + frame!.height * 0.2);
  await expect(pane.locator(".picture-detail")).toContainText("[MOCK] Input");
});

test("on a phone a big picture fits the screen", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await uploadSample(page);
  await suggest(page, "Show the big picture");
  await page.locator(".artifact-card").click();
  const pane = activePane(page);
  await expect(page.locator(".artifact-heading h2")).toHaveText("[MOCK] Big picture");
  await expect(pane.locator(".picture-frame img")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await pane.getByRole("button", { name: "[MOCK] Result", exact: true }).click();
  await expect(pane.locator(".picture-spotlight")).toBeInViewport();
});

test("a primer opens in its own tab as a short chapter with answers to reveal", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await uploadSample(page);
  await tab(page, "Primers").click();
  await expect(activePane(page)).toContainText("No primers yet");

  await suggest(page, "Teach me what the paper assumes");
  await expect(tab(page, "Primers")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".artifact-card")).toContainText("Primer");
  await expect(page.locator(".artifact-heading h2")).toHaveText("[MOCK] Primer");

  const pane = activePane(page);
  await expect(pane.locator(".primer-badge")).toHaveText("Background, not from this paper");
  await expect(pane.locator(".primer-why")).toContainText("Why you need it");
  await expect(pane.getByRole("heading", { name: "[MOCK] How it works" })).toBeVisible();
  await expect(pane.getByRole("region", { name: "Worked example" }).locator("li")).toHaveCount(2);
  await expect(pane.locator(".primer-takeaways li")).toHaveCount(3);
  await expect(pane.locator(".primer-example .katex")).toHaveCount(1);

  // Answers stay hidden until asked for, by mouse or keyboard.
  const first = pane.locator(".primer-check").first();
  await expect(first.getByText("[MOCK] First answer.")).toBeHidden();
  await first.locator("summary").click();
  await expect(first.getByText("[MOCK] First answer.")).toBeVisible();
  const second = pane.locator(".primer-check").nth(1);
  await second.locator("summary").focus();
  await page.keyboard.press("Enter");
  await expect(second.getByText("[MOCK] Second answer.")).toBeVisible();

  // The primer scopes the next question, like a visual or quiz.
  await expect(page.locator(".chat-context")).toContainText("[MOCK] Primer");
  const sent = page.waitForRequest(
    (request) => request.method() === "POST" && request.url().endsWith("/messages"),
  );
  await page.fill("#chat-input", "Can you say more about step two?");
  await page.keyboard.press("Enter");
  expect((await sent).postDataJSON().context).toMatchObject({ kind: "primer" });
  expect(errors).toEqual([]);
});

test("all eight tabs stay reachable at the narrowest panel and on a phone", async ({ page }) => {
  for (const width of [1024, 390]) {
    await page.setViewportSize({ width, height: 800 });
    await uploadSample(page);
    if (width === 390) await page.getByRole("button", { name: "Learning panel", exact: true }).click();
    const tabs = page.getByRole("tablist").getByRole("tab");
    await expect(tabs).toHaveCount(8);
    // The page itself never scrolls sideways; the tab bar may scroll inside itself.
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    await tab(page, "Primers").click();
    await expect(tab(page, "Primers")).toBeInViewport();
    await expect(activePane(page)).toContainText("No primers yet");
  }
});

const tile = (page: Page, name: string) =>
  activePane(page).locator(".linkup-grid").getByRole("button", { name, exact: true });

async function pick(page: Page, names: string[]) {
  const deselect = activePane(page).getByRole("button", { name: "Deselect", exact: true });
  if (await deselect.isEnabled()) await deselect.click();
  for (const name of names) await tile(page, name).click();
  await activePane(page).getByRole("button", { name: "Submit", exact: true }).click();
}

test("Linkup is played by finding three groups and the three outsiders", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await uploadSample(page);
  await suggest(page, "Play Linkup");
  await expect(tab(page, "Linkup")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".artifact-heading h2")).toHaveText("[MOCK] Linkup");
  const pane = activePane(page);
  await expect(pane.locator(".linkup-tile")).toHaveCount(12);
  await expect(pane.locator(".linkup-topic")).toHaveText("Topic: [MOCK] The whole paper");
  const message = pane.locator(".linkup-message");
  const mistakes = pane.locator(".linkup-mistakes");
  await expect(mistakes).toHaveAttribute("aria-label", "4 mistakes left");

  // Submit is only possible with three tiles.
  await tile(page, "Apple").click();
  await expect(pane.getByRole("button", { name: "Submit", exact: true })).toBeDisabled();

  // Two of the three right is a near miss, and costs a mistake.
  await tile(page, "Pear").click();
  await tile(page, "Red").click();
  await pane.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(message).toHaveText("Two of three are right.");
  await expect(mistakes).toHaveAttribute("aria-label", "3 mistakes left");
  // The same guess again is free.
  await pane.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(message).toHaveText("You already tried those three.");
  await expect(mistakes).toHaveAttribute("aria-label", "3 mistakes left");
  // Outsiders count as a group, so two of them plus a paper term is a near miss too.
  await pick(page, ["Tuesday", "Piano", "Apple"]);
  await expect(message).toHaveText("Two of three are right.");
  await expect(mistakes).toHaveAttribute("aria-label", "2 mistakes left");

  // Each group found locks in with its concept and a reason.
  await pick(page, ["Apple", "Pear", "Plum"]);
  await expect(message).toHaveText("Found it: [MOCK] Fruit.");
  await expect(pane.locator(".linkup-solved")).toContainText("Warm-up");
  await pane.locator(".linkup-solved summary").first().click();
  await expect(pane.locator(".linkup-solved")).toContainText("[MOCK] Placeholder");
  await pick(page, ["Tuesday", "Piano", "Cloud"]);
  await expect(message).toContainText("Close reader!");
  const outsiders = pane.locator(".linkup-outsiders");
  await expect(outsiders).toContainText("Not in this paper");
  await outsiders.locator("summary").click();
  await expect(outsiders).toContainText("Tuesday looks like [MOCK] Fruit, but [MOCK] It isn't in this paper.");
  // The third group found completes the fourth: its tiles can only go together.
  await pick(page, ["Red", "Blue", "Green"]);
  await expect(message).toHaveText("Found it: [MOCK] Colors. The last three make [MOCK] Animals.");
  await expect(pane.locator(".linkup-solved > li")).toHaveCount(4);
  await expect(pane.locator(".linkup-solved > li.is-missed")).toHaveCount(0);
  const end = pane.locator(".linkup-end");
  await expect(end).toContainText("Solved!");
  await expect(end).toContainText("4 of 4 groups found with 2 mistakes. You found the outsiders.");
  await expect(pane.locator(".linkup-grid")).toHaveCount(0);

  await end.getByRole("button", { name: "Play again" }).click();
  await expect(pane.locator(".linkup-tile")).toHaveCount(12);
  await expect(mistakes).toHaveAttribute("aria-label", "4 mistakes left");
  expect(errors).toEqual([]);
});

test("when the outsiders are left last, they complete themselves", async ({ page }) => {
  await uploadSample(page);
  await suggest(page, "Play Linkup");
  for (const group of [["Apple", "Pear", "Plum"], ["Red", "Blue", "Green"], ["Cat", "Dog", "Cow"]]) await pick(page, group);
  const pane = activePane(page);
  await expect(pane.locator(".linkup-message")).toHaveText("Found it: [MOCK] Animals. The last three are the outsiders.");
  await expect(pane.locator(".linkup-end")).toContainText("4 of 4 groups found with 0 mistakes. You found the outsiders.");
});

test("running out of mistakes in Linkup reveals every group, and the keyboard can play", async ({ page }) => {
  await uploadSample(page);
  await suggest(page, "Play Linkup");
  const pane = activePane(page);
  await pick(page, ["Apple", "Pear", "Plum"]);
  // Four different wrong guesses, made from the keyboard.
  for (const guess of [["Red", "Cat", "Tuesday"], ["Blue", "Dog", "Piano"], ["Green", "Cow", "Cloud"], ["Red", "Dog", "Cloud"]]) {
    const deselect = pane.getByRole("button", { name: "Deselect", exact: true });
    if (await deselect.isEnabled()) {
      await deselect.focus();
      await page.keyboard.press("Enter");
    }
    for (const name of guess) {
      await tile(page, name).focus();
      await page.keyboard.press("Enter");
    }
    await pane.getByRole("button", { name: "Submit", exact: true }).focus();
    await page.keyboard.press("Enter");
  }
  const end = pane.locator(".linkup-end");
  await expect(end).toContainText("Out of mistakes");
  await expect(end).toContainText("1 of 4 groups found with 4 mistakes.");
  await expect(pane.locator(".linkup-solved > li")).toHaveCount(4);
  await expect(pane.locator(".linkup-solved > li.is-missed")).toHaveCount(3);
  await expect(pane.locator(".linkup-outsiders")).toContainText("Tuesday · Piano · Cloud");
});

test("a Linkup board fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await uploadSample(page);
  await suggest(page, "Play Linkup");
  await page.locator(".artifact-card").click();
  await expect(activePane(page).locator(".linkup-tile")).toHaveCount(12);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  const box = await tile(page, "Tuesday").boundingBox();
  expect(box!.width).toBeGreaterThan(60);
});

// Tools and color picked from the learner's background (backend/app/personalize.py).
// Mock mode uses the keyword rules, so these are predictable.

const startingPoints = (page: Page) =>
  page.getByRole("group", { name: "Other starting points", exact: true }).getByRole("button");
const panelTabs = (page: Page) => page.getByRole("tablist").getByRole("tab");
const customize = (page: Page) => page.getByRole("dialog", { name: "Your learning tools", exact: true });
const accent = (page: Page) =>
  page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--accent").trim());

test("without a background the learner starts with Visuals and Quizzes", async ({ page }) => {
  await uploadSample(page, { allTools: false });
  await expect(startingPoints(page)).toHaveText(["Show me visually", "Quiz me"]);
  await expect(panelTabs(page)).toHaveText(["Guide", "Paper", "Visuals", "Quizzes"]);
  // The welcome is centered.
  const chat = (await page.locator(".chat-empty").boundingBox())!;
  const eyebrow = (await page.locator(".chat-empty .eyebrow").boundingBox())!;
  expect(Math.abs(eyebrow.x + eyebrow.width / 2 - (chat.x + chat.width / 2))).toBeLessThan(2);
  await expect(page.locator(".picked-tools")).toHaveText("Picked for you · Change");
  expect(await accent(page)).toBe("#2f5d8a");
});

test("a background that asks for math starts with Equations, in the color it names", async ({ page }) => {
  await uploadSample(page, { background: "Economist. I love math. Favorite color: green", allTools: false });
  await expect(startingPoints(page)).toHaveText(["Break down an equation", "Show me visually"]);
  await expect(panelTabs(page)).toHaveText(["Guide", "Paper", "Visuals", "Equations"]);
  expect(await accent(page)).toBe("#386834");

  await page.getByRole("button", { name: "Change", exact: true }).click();
  await expect(customize(page).locator(".theme-note")).toHaveText("Green was chosen for you: You mentioned this color.");
});

test("hiding a tab keeps what was made there, and Undo brings it back", async ({ page }) => {
  await uploadSample(page, { allTools: false });
  await suggest(page, "Show me visually");
  await expect(tab(page, "Visuals")).toHaveAttribute("aria-selected", "true");

  // Tabs have no hide button; Delete on the focused tab hides it.
  await expect(page.getByRole("tablist").getByRole("button")).toHaveCount(0);
  await tab(page, "Visuals").focus();
  await page.keyboard.press("Delete");
  await expect(tab(page, "Visuals")).toHaveCount(0);
  await expect(tab(page, "Guide")).toHaveAttribute("aria-selected", "true");
  const notice = page.locator(".panel-notice");
  await expect(notice).toContainText("Visuals hidden. What you made there is kept.");

  await notice.getByRole("button", { name: "Undo", exact: true }).click();
  await tab(page, "Visuals").click();
  await expect(activePane(page)).not.toContainText("No visualizations yet");
  await expect(notice).toBeHidden();

  // Focus stays in the tab list.
  await tab(page, "Quizzes").click();
  await page.keyboard.press("Delete");
  await expect(tab(page, "Quizzes")).toHaveCount(0);
  await expect(page.locator('[role="tab"]:focus')).toHaveCount(1);
  expect((await readSession(page)).preferences.tools).toEqual(["visual"]);

  // A card from a hidden tool asks the learner instead of adding the tool.
  await tab(page, "Visuals").click();
  await page.keyboard.press("Delete");
  await page.locator(".teacher-message .artifact-card").first().click();
  const dialog = customize(page);
  await expect(dialog.getByRole("status")).toHaveText("Visuals is hidden. Tick it to see what you made with it.");
  await expect(tab(page, "Visuals")).toHaveCount(0);
  await dialog.getByRole("checkbox", { name: /^Visuals/ }).check();
  await expect(tab(page, "Visuals")).toBeVisible();
});

test("tools can be changed in the dialog, and asking for a hidden one doesn't add it", async ({ page }) => {
  await uploadSample(page, { allTools: false });
  await page.getByRole("button", { name: "Change", exact: true }).click();
  const dialog = customize(page);
  await expect(dialog.getByRole("checkbox")).toHaveCount(6);
  await expect(dialog.locator(".tool-option", { hasText: "Visuals" })).toContainText("Picked for you");

  await dialog.getByRole("checkbox", { name: /^Linkup/ }).check();
  await dialog.getByRole("checkbox", { name: /^Quizzes/ }).uncheck();
  await expect(tab(page, "Linkup")).toBeVisible();
  await expect(tab(page, "Quizzes")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Done", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(startingPoints(page)).toHaveText(["Show me visually", "Play Linkup"]);
  await expect(page.locator(".picked-tools")).toHaveText("Your tools · Change");

  await sendTyped(page, "Quiz me on the main result");
  await expect(tab(page, "Quizzes")).toHaveCount(0);
  const session = await readSession(page);
  expect(session.quizzes).toEqual([]);
  expect(session.preferences.tools).toEqual(["visual", "linkup"]);
  await page.getByRole("button", { name: "Learning tools", exact: true }).click();
  const menu = page.getByRole("group", { name: "Learning tools", exact: true });
  await expect(menu.getByRole("button")).toHaveText(["Show me visually", "Play Linkup", "Choose tools and color…"]);
  await menu.getByRole("button", { name: "Choose tools and color…", exact: true }).click();
  await expect(customize(page)).toBeVisible();
});

test("the color can be changed and stays after a reload", async ({ page }) => {
  await uploadSample(page, { allTools: false });
  await page.getByRole("button", { name: "Choose tools and color", exact: true }).click();
  await customize(page).getByRole("radio", { name: "Plum", exact: true }).check();
  await expect.poll(() => accent(page)).toBe("#6d3c77");
  expect(await page.evaluate(() =>
    getComputedStyle(document.documentElement).getPropertyValue("--contrast-bg").trim())).toBe("#e9f2db");
  await page.keyboard.press("Escape");
  await expect(customize(page)).toBeHidden();

  await page.reload();
  await expect(page.locator(".teacher")).toBeVisible();
  expect(await accent(page)).toBe("#6d3c77");
  expect((await readSession(page)).preferences.changes).toBe(1);

  await page.getByRole("button", { name: "Paper2Learn", exact: true }).click();
  expect(await accent(page)).toBe("#2f5d8a"); // The home page stays blue.
});

test("choosing tools fits a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 700 });
  await uploadSample(page, { allTools: false });
  await page.getByRole("button", { name: "Choose tools and color", exact: true }).click();
  const dialog = customize(page);
  const box = (await dialog.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  expect(box.y + box.height).toBeLessThanOrEqual(700);
  await dialog.getByRole("button", { name: "Done", exact: true }).scrollIntoViewIfNeeded();
  await dialog.getByRole("button", { name: "Done", exact: true }).click();

  await expect(customize(page)).toBeHidden();
});
