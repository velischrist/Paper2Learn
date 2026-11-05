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

MEASURE = """() => {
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
        page.wait_for_timeout(1000)
        before = page.evaluate(MEASURE)
        page.evaluate(EXERCISE_CONTROLS)
        page.wait_for_timeout(800)
        after = page.evaluate(MEASURE)
        browser.close()

    problems = errors[:MAX_ERRORS]
    if not before["hasGraphic"] and before["textLength"] < 40:
        problems.append("The page looks blank when it first loads.")
    if not after["hasGraphic"] and after["textLength"] < 40:
        problems.append("The page goes blank after its controls are used.")
    if max(before["overflow"], after["overflow"]) > 2:
        problems.append("The page is wider than its 700 pixel panel.")
    return problems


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
