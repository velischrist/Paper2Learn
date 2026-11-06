import { expect, Page, test } from "@playwright/test";
import { join } from "node:path";

async function showMessages(page: Page, teacher: string, user = "A question about this paper.") {
  await page.goto("/");
  await page.setInputFiles("#paper", join(import.meta.dirname, "sample-paper.pdf"));
  await page.getByRole("button", { name: "Create my guide", exact: true }).click();
  await expect(page.locator(".teacher")).toBeVisible();
  const id = new URL(page.url()).searchParams.get("session");
  const path = `/api/sessions/${id}`;
  const session = await (await page.request.get(path)).json();
  await page.route(`**${path}`, (route) => route.fulfill({
    json: {
      ...session, chat_status: "idle",
      messages: [
        { id: 1, role: "user", content: user, context: null },
        { id: 2, role: "teacher", content: teacher, context: null },
      ],
    },
  }));
  await page.reload();
  await expect(page.locator(".teacher-message")).toBeVisible();
}

test("messages render Markdown and equations while prose keeps terms and sources", async ({ page }) => {
  await showMessages(page, String.raw`## A concise explanation

**Mock term 1** connects to *evidence* [p1-1].

1. First observation
2. Second observation with \(a_i^2 + b_i^2 = c_i^2\).

| Quantity | Meaning |
| --- | --- |
| $d_k$ | Key dimension |

$$
\operatorname{Attention}(Q,K,V)=\operatorname{softmax}\left(\frac{QK^\top}{\sqrt{d_k}}\right)V
$$

\[E = mc^2\]

[Original paper](https://example.org/paper)`, "**My question:** why is $x^2$ useful?");
  const teacher = page.locator(".teacher-message");
  await expect(page.locator(".message.user strong")).toHaveText("My question:");
  await expect(page.locator(".message.user .katex")).toHaveCount(1);
  await expect(teacher.getByRole("heading", { name: "A concise explanation" })).toBeVisible();
  await expect(teacher.locator("strong")).toContainText("Mock term 1");
  await expect(teacher.locator("em")).toHaveText("evidence");
  await expect(teacher.locator("ol li")).toHaveCount(2);
  await expect(teacher.locator("table")).toHaveCount(1);
  await expect(teacher.locator(".katex")).toHaveCount(4);
  await expect(teacher.locator(".katex-display")).toHaveCount(2);
  await expect(teacher.getByRole("link", { name: "Original paper" }))
    .toHaveAttribute("rel", "noopener noreferrer");
  const term = teacher.getByRole("button", { name: "Define Mock term 1", exact: true });
  await expect(term).toBeVisible();
  await term.hover();
  await expect(page.getByRole("tooltip")).toBeVisible();
  await expect(term).toBeVisible();
  await page.locator("#chat-input").hover();
  await teacher.locator(".source-link").click();
  await expect(page.locator("dialog[open] blockquote")).not.toBeEmpty();
});

test("code and links keep literal delimiters and never gain nested source or term buttons", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", { value: {
      writeText: async (text: string) => { (window as unknown as { copiedCode: string }).copiedCode = text; },
    } });
  });
  const code = String.raw`literal = r"\(x\) $5 [p1-1] Mock term 1"
print("<img src=x onerror=alert(1)>")`;
  await showMessages(page, [
    "Prose Mock term 1 [p1-1].", "", "```python", code, "```", "",
    String.raw`Inline: \`Mock term 1 [p1-1] $y$ \(z\)\`.`, "",
    "[**Mock term 1** [p1-1]](https://example.org/doc)", "",
    "```math", String.raw`$literal$ \[not an equation\]`, "```",
  ].join("\n").replaceAll("\\`", "`"));
  const teacher = page.locator(".teacher-message");
  await expect(teacher.locator(".markdown-code pre").first()).toHaveText(`${code}\n`);
  await expect(teacher.locator(".markdown-code-bar").first()).toContainText("python");
  await expect(teacher.locator(".katex")).toHaveCount(0);
  await expect(teacher.locator(".source-link")).toHaveCount(1);
  await expect(teacher.getByRole("button", { name: "Define Mock term 1", exact: true })).toHaveCount(1);
  await expect(teacher.locator("a button, pre button, code button")).toHaveCount(0);
  await teacher.getByRole("button", { name: "Copy code", exact: true }).first().click();
  expect(await page.evaluate(() => (window as unknown as { copiedCode: string }).copiedCode)).toBe(code);
});

test("hostile HTML, active URLs and TeX extensions stay inert without fetching images", async ({ page }) => {
  const requests: string[] = [];
  const errors: string[] = [];
  page.on("request", (request) => { if (request.url().startsWith("https://evil.invalid")) requests.push(request.url()); });
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.route("https://evil.invalid/**", (route) => route.abort());
  await showMessages(page, String.raw`<script>window.formattingAttack = true</script>

<img src="https://evil.invalid/pixel" onerror="window.formattingAttack = true">

<iframe src="https://evil.invalid/frame"></iframe>

![Remote image](https://evil.invalid/image)

[Unsafe script](javascript:alert(1)) [Unsafe data](data:text/html,attack) [Internal API](/api/sessions/private)

$\href{https://evil.invalid/leak}{click}$

$\includegraphics{https://evil.invalid/tex-image}$

$\htmlClass{injected}{x}$

$\def\loop{\loop}\loop$

The explanation continues after invalid math.`);
  const teacher = page.locator(".teacher-message");
  await expect(teacher).toContainText("The explanation continues after invalid math.");
  await expect(teacher.locator("script, iframe, img, .injected")).toHaveCount(0);
  await expect(teacher.getByRole("link", { name: /Unsafe|Internal API/ })).toHaveCount(0);
  await expect(teacher.locator(".katex a, .katex img")).toHaveCount(0);
  await expect(teacher.getByRole("link", { name: "Image: Remote image" }))
    .toHaveAttribute("href", "https://evil.invalid/image");
  expect(await page.evaluate(() => (window as unknown as { formattingAttack?: boolean }).formattingAttack))
    .toBeUndefined();
  expect(requests).toEqual([]);
  expect(errors).toEqual([]);
});

test("wide code, tables and inline or display equations stay within a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const equation = Array.from({ length: 30 }, (_, index) => `x_{${index}}^2`).join(" + ");
  await showMessages(page, [
    `An inline equation: $\\frac{${equation}}{n}$.`, "", "$$", equation, "$$", "",
    "```text", "long_line_".repeat(60), "```", "",
    "| " + Array.from({ length: 12 }, (_, index) => `Column ${index}`).join(" | ") + " |",
    "| " + Array.from({ length: 12 }, () => "---").join(" | ") + " |",
    "| " + Array.from({ length: 12 }, () => "A value").join(" | ") + " |",
  ].join("\n"));
  const teacher = page.locator(".teacher-message");
  await expect(teacher.locator(".katex")).toHaveCount(2);
  await expect(teacher.locator(".markdown-code")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  for (const selector of [".katex-display", "p > .katex", ".markdown-code pre", ".markdown-table"]) {
    const overflow = await teacher.locator(selector).first().evaluate((element) => ({
      width: element.getBoundingClientRect().width,
      scrolls: element.scrollWidth > element.clientWidth,
      scrollWidth: element.scrollWidth,
      clientWidth: element.clientWidth,
      overflowX: getComputedStyle(element).overflowX,
    }));
    expect(overflow.width, selector).toBeLessThanOrEqual(390);
    expect(overflow.scrolls, `${selector}: ${JSON.stringify(overflow)}`).toBe(true);
  }
});
