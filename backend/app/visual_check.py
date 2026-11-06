"""Load a generated page in a headless browser and exercise it.

Run by visuals.check_render. Reads the page from stdin and prints a JSON report.
"""

import json
import sys

from playwright.sync_api import Error, TimeoutError, sync_playwright

from .visuals import CONTENT_SECURITY_POLICY

PAGE_URL = "http://visual.invalid/"
LOAD_TIMEOUT_MS = 10_000
MAX_ERRORS = 5
NARROW_WIDTH = 360

# A bounded wait lets mutation batches, local fonts, and ordinary control updates
# settle. The parent process still enforces the overall 40-second CPU/time limit.
SETTLE = """async (delay) => Promise.race([
  (async () => {
    await window.paper2learnMathReady;
    window.renderMath?.(document.body);
    await document.fonts.ready;
    await new Promise((resolve) => setTimeout(resolve, delay));
    window.renderMath?.(document.body);
    await document.fonts.ready;
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    return true;
  })(),
  new Promise((resolve) => setTimeout(() => resolve(false), 3000)),
])"""

EXERCISE_CONTROLS = """() => {
  for (const input of document.querySelectorAll("input[type=range]")) {
    input.value = input.max || 100;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }
  for (const select of document.querySelectorAll("select")) {
    select.selectedIndex = select.options.length - 1;
    select.dispatchEvent(new Event("change", { bubbles: true }));
  }
  const clickable = "button, input[type=checkbox], input[type=radio]";
  [...document.querySelectorAll(clickable)].slice(0, 8).forEach((item) => item.click());
}"""

MEASURE = r"""() => {
  const visible = (element) => {
    const box = element.getBoundingClientRect();
    return box.width > 20 && box.height > 20;
  };
  const drawnCanvas = [...document.querySelectorAll("canvas")].some((canvas) => {
    if (!visible(canvas)) return false;
    const context = canvas.getContext("2d");
    if (!context) return true; // WebGL can't be read this way, so assume it's drawn.
    const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
    return pixels.some((value, index) => index % 4 === 3 && value !== 0);
  });
  const drawnSvg = [...document.querySelectorAll("svg")].some(
    (svg) => visible(svg) && svg.querySelector("*"),
  );
  return {
    hasGraphic: drawnCanvas || drawnSvg,
    textLength: document.body.innerText.trim().length,
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    mathErrors: [...document.querySelectorAll(".katex-error")]
      .slice(0, 3).map((element) => (element.title || element.textContent).slice(0, 250)),
    svgMath: [...document.querySelectorAll("svg text")].some(
      (element) => /\\[([]|\${1,2}[^$]+\${1,2}/.test(element.textContent),
    ),
  };
}"""


def launch(playwright):
    """Prefer Playwright's Chromium, and fall back to an installed Chrome."""
    try:
        return playwright.chromium.launch()
    except Error:
        return playwright.chromium.launch(channel="chrome")


def inspect(document: str) -> list[str]:
    errors: list[str] = []
    measurements: list[tuple[int, str, dict]] = []
    with sync_playwright() as playwright:
        browser = launch(playwright)
        page = browser.new_page(viewport={"width": 700, "height": 800})
        page.on("pageerror", lambda error: errors.append(f"Script error: {error}"))
        page.on(
            "console",
            lambda message: message.type == "error"
            and errors.append(f"Console error: {message.text}"),
        )

        def serve(route):
            if route.request.url == PAGE_URL:
                route.fulfill(
                    body=document,
                    content_type="text/html",
                    headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY},
                )
            else:
                route.abort()

        page.route("**/*", serve)
        page.goto(PAGE_URL, timeout=LOAD_TIMEOUT_MS)
        for width in (700, NARROW_WIDTH):
            if width != 700:
                page.set_viewport_size({"width": width, "height": 800})
                # Start narrow-screen checks from the page's original state.
                page.reload(timeout=LOAD_TIMEOUT_MS)
            for stage in ("when it loads", "after its controls are used"):
                after_controls = stage.startswith("after")
                if after_controls:
                    page.evaluate(EXERCISE_CONTROLS)
                if not page.evaluate(SETTLE, 800 if after_controls else 1000):
                    errors.append("Math or fonts did not finish rendering within 3 seconds.")
                measurements.append((width, stage, page.evaluate(MEASURE)))
        browser.close()

    problems = list(dict.fromkeys(errors))[:MAX_ERRORS]
    for width, stage, result in measurements:
        if not result["hasGraphic"] and result["textLength"] < 40:
            problems.append(f"The page looks blank {stage} at {width} pixels wide.")
        if result["overflow"] > 2:
            problems.append(f"The page is wider than its {width} pixel panel.")
        for error in result["mathErrors"]:
            problems.append(f"Math error: {error}")
        if result["svgMath"]:
            problems.append(
                "Math in SVG <text> cannot be typeset. Use HTML math labels or "
                "HTML inside SVG foreignObject instead."
            )
    return list(dict.fromkeys(problems))


def main() -> None:
    document = sys.stdin.read()
    try:
        report = {"problems": inspect(document)}
    except TimeoutError:
        report = {"problems": ["The page never finished running. Check for infinite loops."]}
    except Error as exc:
        if "Executable doesn't exist" in str(exc) or "chrome" in str(exc).lower():
            report = {"skipped": "No browser. Run: uv run playwright install chromium"}
        else:
            report = {"problems": [f"The page could not be loaded: {exc}"]}
    print(json.dumps(report))


if __name__ == "__main__":
    main()
