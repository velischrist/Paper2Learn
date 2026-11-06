import { expect, test } from "@playwright/test";
import { join } from "node:path";

test("a long walkthrough opens at its beginning even with follow-up actions below it", async ({ page }) => {
  await page.goto("/");
  await page.setInputFiles("#paper", join(import.meta.dirname, "sample-paper.pdf"));
  await page.getByRole("button", { name: "Create my guide" }).click();
  await expect(page.locator(".teacher")).toBeVisible();
  const id = new URL(page.url()).searchParams.get("session");
  const session = await (await page.request.get(`/api/sessions/${id}`)).json();
  session.messages = [
    { id: 1, role: "user", content: "Walk me through the main idea of this paper.", context: null },
    { id: 2, role: "teacher", content: "# Main idea\n\n" +
      "A detailed explanation of the problem and the paper's central mechanism.\n\n".repeat(40), context: null },
  ];
  await page.route(`**/api/sessions/${id}`, (route) => route.fulfill({ json: session }));
  await page.reload();
  await expect(page.getByRole("group", { name: "Explore the main idea" })).toHaveCount(1);
  await expect(page.locator(".teacher-message").getByRole("heading", { name: "Main idea" }))
    .toBeInViewport();
});

test("guide and quiz equations render without breaking answer buttons", async ({ page }, testInfo) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.goto("/");
  await page.setInputFiles("#paper", join(import.meta.dirname, "sample-paper.pdf"));
  await page.getByRole("button", { name: "Create my guide" }).click();
  await expect(page.locator(".teacher")).toBeVisible();
  const id = new URL(page.url()).searchParams.get("session");
  const created = await page.request.post(`/api/sessions/${id}/messages`, {
    data: { content: "Quiz me", request_id: "reading-format-fixture", context: null },
  });
  expect(created.ok()).toBeTruthy();
  await expect.poll(async () => {
    const response = await page.request.get(`/api/sessions/${id}`);
    return (await response.json()).quizzes.length;
  }).toBe(1);

  const session = await (await page.request.get(`/api/sessions/${id}`)).json();
  session.guide.summary[0].text = "**Scaled attention** uses $QK^T / \\sqrt{d_k}$.";
  session.guide.argument_nodes[0].detail = "Normalize with \\(\\operatorname{softmax}(x)\\).";
  session.guide.learning_objectives[0] = "Understand $d_k$.";
  const [first, second] = session.quizzes[0].questions;
  first.prompt = String.raw`In scaled dot-product attention, $\operatorname{softmax}\left(\frac{QK^{\mathsf{T}}}{\sqrt{d_k}}\right)V$, why divide the scores by $\sqrt{d_k}$ before applying softmax?`;
  first.options[0] = "**Normalize** with $\\sqrt{d_k}$";
  first.finished = true;
  first.correct_option = 0;
  first.attempts = [{ selected: 0, correct: true }];
  first.explanation = "The **variance** depends on \\(d_k\\).";
  second.options[0] = "Use $x^2$ and [a reference](https://example.com).";
  await page.route(`**/api/sessions/${id}`, (route) => route.fulfill({ json: session }));
  await page.reload();
  await expect(page.locator(".guide-summary strong").first()).toHaveText("Scaled attention");
  await expect(page.locator(".guide-summary .katex")).toHaveCount(1);
  await page.getByRole("button", { name: /^Step 1:/ }).click();
  await expect(page.locator(".argument-detail .katex")).toHaveCount(1);
  await page.getByText("Learning goals", { exact: false }).first().click();
  await expect(page.locator(".guide-extras .katex")).toHaveCount(1);

  await page.getByRole("tab", { name: "Quizzes", exact: true }).click();
  await expect(page.locator(".quiz-prompt .katex")).toHaveCount(2);
  await expect(page.locator('.quiz-prompt annotation[encoding="application/x-tex"]')).toHaveText([
    String.raw`\operatorname{softmax}\left(\frac{QK^{\mathsf{T}}}{\sqrt{d_k}}\right)V`,
    String.raw`\sqrt{d_k}`,
  ]);
  await expect(page.locator(".quiz-feedback .katex")).toHaveCount(1);
  await expect(page.locator(".quiz-option .katex")).toHaveCount(2);
  await expect(page.locator(".quiz-option strong").first()).toHaveText("Normalize");
  await expect(page.locator(".quiz-option a, .quiz-option button, .quiz-option input")).toHaveCount(0);
  await expect(page.locator(".katex-error")).toHaveCount(0);

  const screenshot = testInfo.outputPath("attention-quiz-math.png");
  await page.locator(".artifact-panel").screenshot({ path: screenshot });
  await testInfo.attach("Attention quiz equations", { path: screenshot, contentType: "image/png" });
  const unanswered = page.locator(".quiz-question").nth(1);
  await unanswered.locator(".quiz-option").first().click();
  await expect(unanswered.locator(".quiz-feedback")).toBeVisible();
  await expect(unanswered.locator(".quiz-option").first()).toBeDisabled();
  await expect(page.locator(".quiz .error")).toHaveCount(0);
  expect(errors).toEqual([]);
});
