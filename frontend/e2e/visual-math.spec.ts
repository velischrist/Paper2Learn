import { expect, Page, TestInfo, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { join } from "node:path";

const backend = join(import.meta.dirname, "../../backend");
const iframe = (page: Page) => page.locator('.visual iframe[sandbox="allow-scripts"]');
const visual = (page: Page) => page.frameLocator('.visual iframe[sandbox="allow-scripts"]');

const VISUAL_HTML = String.raw`
<h1>Scaled attention, rendered locally</h1>
<p id="inline-dollar">Key dimension $d_k$.</p>
<p id="inline-parens">Scale \(\sqrt{d_k}\).</p>
<div id="display-dollar">$$\frac{QK^{\mathsf{T}}}{\sqrt{d_k}}$$</div>
<div id="display-brackets">\[\operatorname{softmax}(x)\]</div>
<svg width="300" height="80"><foreignObject width="300" height="80">
  <div xmlns="http://www.w3.org/1999/xhtml" id="foreign-math">$h_0$</div>
</foreignObject></svg>
<pre><code id="literal">$literal$ \(raw code\) $$\notARealCommand{x}$$</code></pre>
<div id="chart"></div>
<label>Value <input id="value" type="range" min="1" max="9" value="3"></label>
<p id="dynamic">Change the value to update the equation.</p>
<output id="isolation"></output><span id="network"></span>
<script>
  const circle = d3.select('#chart').append('svg').attr('width', 180).attr('height', 80)
    .append('circle').attr('id', 'dot').attr('cx', 60).attr('cy', 40).attr('r', 9);
  document.getElementById('value').addEventListener('input', (event) => {
    document.getElementById('dynamic').textContent = '$z^2=' + event.target.value + '$';
    document.getElementById('foreign-math').textContent = '$h_{' + event.target.value + '}$';
    circle.attr('r', Number(event.target.value) * 3);
  });
  const blocked = {};
  for (const [name, action] of [
    ['storage', () => localStorage.setItem('probe', 'value')],
    ['parent', () => parent.document.body.id]
  ]) {
    try { action(); blocked[name] = false; } catch { blocked[name] = true; }
  }
  document.getElementById('isolation').textContent = JSON.stringify(blocked);
  fetch('https://visual-leak.invalid/probe').catch(() => {
    document.getElementById('network').textContent = 'Network blocked';
  });
</script>`;

function wrapped(html: string): { document: string; policy: string } {
  // Exercise the production wrapper without saving artifacts or making model calls.
  return JSON.parse(execFileSync(join(backend, ".venv/bin/python"), ["-c", [
    "import json, sys",
    "from app.visuals import build_document, CONTENT_SECURITY_POLICY",
    "print(json.dumps({'document': build_document(sys.stdin.read()), 'policy': CONTENT_SECURITY_POLICY}))",
  ].join("\n")], {
    cwd: backend, input: html, encoding: "utf8", maxBuffer: 32 * 1024 * 1024,
    env: { ...process.env, OPENROUTER_API_KEY: "test-key", PAPER2LEARN_MOCK_LLM: "true" },
  }));
}

async function openFixture(page: Page, html = VISUAL_HTML, longNode = false) {
  const document = wrapped(html);
  const longEquation = String.raw`\frac{${Array.from({ length: 25 }, (_, index) => `x_{${index}}^2`).join("+")}}{n}`;
  const labels = [
    String.raw`Form $QK^{\mathsf{T}}$`, String.raw`Scale by $\sqrt{d_k}$`,
    longNode ? `Compare $${longEquation}$` : "Compare $x_i$ and $x_j$",
    String.raw`Normalize $\operatorname{softmax}(x)$`, "Mix values $AV$",
  ];
  await page.route("**/api/budget**", (route) => route.fulfill({ json: {
    limit_usd: 5, spent_usd: 0, reserved_usd: 0, remaining_usd: 5,
    blocked: false, call_count: 0, uncertain_calls: 0, mock: true,
    session_id: "visual-math", session_spent_usd: 0, session_reserved_usd: 0, unassigned_spent_usd: 0,
  } }));
  await page.route("**/api/sessions/visual-math", (route) => route.fulfill({ json: {
    id: "visual-math", status: "ready", error: null, mock: true,
    filename: "attention-fixture.pdf", page_count: 1, background: "",
    messages: [], chat_status: "idle", chat_error: null, quizzes: [], feedback: null,
    visuals: [{
      id: "v-math", title: "Scaled attention", message_id: 2, source_ids: [],
      caption: String.raw`**Scaled attention** uses $\operatorname{softmax}(QK^{\mathsf{T}}/\sqrt{d_k})V$.`,
    }],
    guide: {
      paper_title: "Understanding scaled attention",
      summary: [{ text: "Compare scores, normalize their scale, and mix values.", source_ids: [] }],
      glossary: [], learning_objectives: ["Explain the score normalization."], limitations: [],
      argument_nodes: labels.map((label, index) => ({
        id: `n${index + 1}`, label, detail: `Detail for step ${index + 1}: inspect the mathematical operation.`, source_ids: [],
      })),
      argument_edges: [
        { source: "n1", target: "n2", label: "scale $d_k$" },
        { source: "n1", target: "n3", label: "compare $x_i$" },
        { source: "n2", target: "n4", label: String.raw`factor $\frac{1}{\sqrt{d_k}}$` },
        { source: "n3", target: "n4", label: "combine $x_j$" },
        { source: "n4", target: "n5", label: "weight $V$" },
        { source: "n1", target: "n5", label: String.raw`global $QK^{\mathsf{T}}$` },
        { source: "n2", target: "n5", label: "shortcut $AV$" },
      ],
    },
  } }));
  await page.route("**/api/sessions/visual-math/visuals/v-math/frame", (route) => route.fulfill({
    contentType: "text/html", body: document.document,
    headers: { "Content-Security-Policy": document.policy },
  }));
  await page.goto("/?session=visual-math");
  await expect(page.locator(".screen")).toBeVisible();
  return { longEquation };
}

async function showVisual(page: Page) {
  const mobilePanel = page.getByRole("button", { name: "Learning panel", exact: true });
  if (await mobilePanel.isVisible()) await mobilePanel.click();
  await page.getByRole("tab", { name: "Visuals", exact: true }).click();
  await expect(iframe(page)).toBeVisible();
  await visual(page).locator("body").evaluate(async () => {
    await (window as unknown as { paper2learnMathReady: Promise<void> }).paper2learnMathReady;
    await document.fonts.ready;
  });
}

async function screenshot(page: Page, testInfo: TestInfo, name: string) {
  const path = testInfo.outputPath(`${name}.png`);
  await page.screenshot({ path });
  await testInfo.attach(name, { path, contentType: "image/png" });
}

async function expectDiagramFit(page: Page) {
  await expect.poll(() => page.locator(".flowchart > svg").evaluate((svg) => {
    const bounds = svg.getBoundingClientRect();
    const boxes = [...svg.querySelectorAll("rect.node")].map((node) => node.getBoundingClientRect());
    const failures: string[] = [];
    for (const [index, node] of [...svg.querySelectorAll(".argument-node")].entries()) {
      const label = node.querySelector<HTMLElement>(".node-label.flow-label")!;
      const rect = label.getBoundingClientRect();
      const box = boxes[index];
      if (rect.x < box.x - 1 || rect.right > box.right + 1 || rect.y < box.y - 1
          || rect.bottom > box.bottom + 1 || label.scrollHeight > label.clientHeight + 1) {
        failures.push(`node ${index + 1} clips its label`);
      }
    }
    for (const [index, label] of [...svg.querySelectorAll<HTMLElement>(".edge-label.flow-label")].entries()) {
      const rect = label.getBoundingClientRect();
      if (rect.x < bounds.x - 1 || rect.right > bounds.right + 1 || rect.y < bounds.y - 1
          || rect.bottom > bounds.bottom + 1 || label.scrollHeight > label.clientHeight + 1) {
        failures.push(`edge ${index + 1} clips its label`);
      }
      if (boxes.some((box) => Math.min(rect.right, box.right) - Math.max(rect.x, box.x) > 1
          && Math.min(rect.bottom, box.bottom) - Math.max(rect.y, box.y) > 1)) {
        failures.push(`edge ${index + 1} overlaps a node`);
      }
    }
    return failures;
  })).toEqual([]);
}

test("a real visual frame renders all delimiters, updates math and D3 locally, and keeps its sandbox", async ({ page }, testInfo) => {
  const fontRequests: string[] = [];
  const errors: string[] = [];
  page.on("request", (request) => {
    if (request.resourceType() === "font" && /^https?:/.test(request.url())
        && request.frame().url().includes("/visuals/v-math/frame")) fontRequests.push(request.url());
  });
  page.on("pageerror", (error) => errors.push(String(error)));
  await openFixture(page);
  await showVisual(page);
  const frame = visual(page);
  await expect(page.locator(".artifact-description strong")).toHaveText("Scaled attention");
  await expect(page.locator(".artifact-description .katex")).toHaveCount(1);
  await expect(frame.locator(".katex")).toHaveCount(5);
  await expect(frame.locator(".katex-display")).toHaveCount(2);
  await expect(frame.locator('annotation[encoding="application/x-tex"]')).toHaveText([
    "d_k", String.raw`\sqrt{d_k}`, String.raw`\frac{QK^{\mathsf{T}}}{\sqrt{d_k}}`,
    String.raw`\operatorname{softmax}(x)`, "h_0",
  ]);
  await expect(frame.locator("#literal")).toHaveText(String.raw`$literal$ \(raw code\) $$\notARealCommand{x}$$`);
  await expect(frame.locator("#literal .katex")).toHaveCount(0);
  await frame.locator("#value").fill("9");
  await expect(frame.locator("#dynamic .katex")).toHaveCount(1);
  await expect(frame.locator("#dynamic annotation")).toHaveText("z^2=9");
  await expect(frame.locator("foreignObject #foreign-math .katex")).toHaveCount(1);
  await expect(frame.locator("#foreign-math annotation")).toHaveText("h_{9}");
  await expect(frame.locator("#dot")).toHaveAttribute("r", "27");
  await frame.locator("#value").fill("4");
  await expect(frame.locator("#dynamic annotation")).toHaveText("z^2=4");
  await expect(frame.locator("#foreign-math annotation")).toHaveText("h_{4}");
  await expect(frame.locator(".katex")).toHaveCount(6);
  await expect(frame.locator("#isolation")).toHaveText('{"storage":true,"parent":true}');
  await expect(frame.locator("#network")).toHaveText("Network blocked");
  expect(await frame.locator("body").evaluate(() => [...document.fonts].some((font) =>
    font.family.includes("KaTeX") && font.status === "loaded",
  ))).toBe(true);
  await expect(frame.locator(".katex-error")).toHaveCount(0);
  expect(fontRequests).toEqual([]);
  expect(errors).toEqual([]);
  await screenshot(page, testInfo, "visual-local-math");
});

test("wide equations scroll inside a narrow visual and malformed math leaves the explanation readable", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const terms = Array.from({ length: 30 }, (_, index) => `x_{${index}}^2`).join("+");
  await openFixture(page, String.raw`
    <h1>A narrow mathematical explanation</h1>
    <div id="wide">$$\frac{${terms}}{n}$$</div>
    <p id="wide-inline">Inline: $\frac{${terms}}{n}$</p>
    <p id="invalid">$\notARealCommand{x}$</p>
    <p id="after-invalid">The explanation remains readable after an invalid equation.</p>
    <button id="control" onclick="this.textContent='Still works'">Try the control</button>
  `);
  await showVisual(page);
  const frame = visual(page);
  await expect(frame.locator("#wide .katex")).toHaveCount(1);
  await expect(frame.locator("#wide-inline .katex")).toHaveCount(1);
  await expect(frame.locator("#invalid .katex-error")).toContainText(String.raw`\notARealCommand`);
  await expect(frame.locator("#after-invalid")).toBeVisible();
  await frame.getByRole("button", { name: "Try the control" }).click();
  await expect(frame.getByRole("button", { name: "Still works" })).toBeVisible();
  expect(await frame.locator("body").evaluate(() => document.documentElement.scrollWidth - innerWidth))
    .toBeLessThanOrEqual(1);
  for (const selector of ["#wide .katex-display", "#wide-inline .katex"]) {
    const reach = await frame.locator(selector).evaluate((element) => {
      const content = element.querySelector(".katex-html")!;
      element.scrollLeft = 0;
      const left = content.getBoundingClientRect().left - element.getBoundingClientRect().left;
      element.scrollLeft = element.scrollWidth;
      const right = content.getBoundingClientRect().right - element.getBoundingClientRect().right;
      const distance = element.scrollLeft;
      element.scrollLeft = 0;
      return { left, right, distance, overflow: getComputedStyle(element).overflowX };
    });
    expect(reach.overflow, selector).toMatch(/auto|scroll/);
    expect(reach.left, selector).toBeGreaterThanOrEqual(-1);
    expect(reach.right, selector).toBeLessThanOrEqual(1);
    expect(reach.distance, selector).toBeGreaterThan(0);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
  await screenshot(page, testInfo, "visual-mobile-math");
});

test("branch and skip-edge math fits the argument diagram and its nodes remain selectable", async ({ page }, testInfo) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await openFixture(page);
  await page.getByRole("button", { name: "Focus learning panel", exact: true }).click();
  await expect(page.locator(".argument-node .katex")).toHaveCount(6);
  await expect(page.locator(".edge-label.flow-label .katex")).toHaveCount(7);
  await expect(page.locator(".flowchart .katex-error")).toHaveCount(0);
  await expect(page.locator(".argument-node a, .argument-node button, .argument-node input")).toHaveCount(0);
  await expectDiagramFit(page);
  const second = page.getByRole("button", { name: /^Step 2:/ });
  await second.click();
  await expect(second).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".argument-detail")).toContainText("Detail for step 2");
  const fourth = page.getByRole("button", { name: /^Step 4:/ });
  await fourth.focus();
  await page.keyboard.press("Enter");
  await expect(fourth).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".argument-detail")).toContainText("Detail for step 4");
  const fifth = page.getByRole("button", { name: /^Step 5:/ });
  await fifth.focus();
  await page.keyboard.press("Space");
  await expect(fifth).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".argument-detail")).toContainText("Detail for step 5");
  expect(errors).toEqual([]);
  await page.locator(".flowchart").scrollIntoViewIfNeeded();
  await screenshot(page, testInfo, "argument-math-branches");
});

test("long node equations remain readable and selectable in the mobile diagram", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const { longEquation } = await openFixture(page, VISUAL_HTML, true);
  await page.getByRole("button", { name: "Learning panel", exact: true }).click();
  const node = page.getByRole("button", { name: /^Step 3:/ });
  await expect(node.locator(".katex")).toHaveCount(1);
  await expect(node.locator("annotation")).toHaveText(longEquation);
  await expectDiagramFit(page);
  expect(await node.locator(".node-label.flow-label").evaluate((element) =>
    [element, ...element.querySelectorAll("*")].some((child) =>
      child.scrollWidth > child.clientWidth + 2 && /auto|scroll/.test(getComputedStyle(child).overflowX)),
  )).toBe(true);
  await node.click();
  await expect(node).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".argument-detail")).toContainText("Detail for step 3");
  await node.focus();
  await page.keyboard.press("Enter");
  await expect(node).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
  await expect(page.locator(".flowchart .katex-error")).toHaveCount(0);
  await screenshot(page, testInfo, "argument-mobile-math");
});
