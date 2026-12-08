"""Bounded browser smoke checks in the app sandbox; no aesthetic judgments."""

import json
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import Error, TimeoutError, sync_playwright

from app.visual_check import PAGE_URL, SETTLE, launch
from app.visuals import CONTENT_SECURITY_POLICY, build_document

from . import ROOT

MEASURE = Path(__file__).with_name("browser_measure.js").read_text()
WIDTHS = (700, 360)
MAX_ACTIONS = 12  # Per width; coverage/truncation is always recorded.
WORKER_TIMEOUT = 120
CHECK_NAMES = ("load", "scripts", "nonblank", "overflow", "math", "controls")
CONTROL_SELECTOR = 'button,input[type=range],input[type=checkbox],input[type=radio],select'
SEED_SCRIPT = """(() => { let seed = 20261205; Math.random = () => {
  seed = (Math.imul(1664525, seed) + 1013904223) >>> 0; return seed / 4294967296;
}; })();"""


def measure_problems(result: dict, width: int, stage: str) -> list[str]:
    problems = []
    if not result["hasGraphic"] and result["textLength"] == 0 and not result.get("contentUncertain"):
        problems.append(f"Blank output at {width}px ({stage}).")
    if result["overflow"] > 2:
        problems.append(f"Horizontal overflow at {width}px ({stage}).")
    problems.extend(f"Math error: {error}" for error in result["mathErrors"])
    if result["svgMath"]:
        problems.append("Unrendered math in SVG text.")
    return problems


def unavailable(reason: str) -> dict:
    return {"status": "not_evaluated", "problems": [reason], "screenshots": [],
            "checks": {key: "not_evaluated" for key in CHECK_NAMES}}


def inspect(html: str, directory: Path) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    problems, screenshots, measurements, interactions = [], [], [], []
    checks = {key: "not_evaluated" for key in CHECK_NAMES}
    coverage = []
    errors = []
    browser_version = None
    try:
        with sync_playwright() as playwright:
            try:
                browser = launch(playwright)
                browser_version = browser.version
            except Error:
                return unavailable("Browser unavailable or could not launch; check Chromium/Chrome installation and process permissions.")
            try:
                page = browser.new_page(viewport={"width": 700, "height": 800})
                page.add_init_script(SEED_SCRIPT)
                page.on("pageerror", lambda error: errors.append(f"Script error: {error}"))
                page.on("console", lambda message: errors.append(f"Console error: {message.text}") if message.type == "error" else None)
                document = build_document(html)

                def serve(route):
                    if route.request.url == PAGE_URL:
                        route.fulfill(body=document, content_type="text/html", headers={"Content-Security-Policy": CONTENT_SECURITY_POLICY})
                    else:
                        route.abort()
                page.route("**/*", serve)

                def record(width, stage, delay=100):
                    if not page.evaluate(SETTLE, delay):
                        problems.append(f"Math/fonts did not settle at {width}px ({stage}).")
                        checks["math"] = "fail"
                    measured = page.evaluate(MEASURE)
                    measurements.append({"width": width, "stage": stage, **measured})
                    problems.extend(measure_problems(measured, width, stage))
                    name = f"{width}-{stage}.png"
                    page.screenshot(path=str(directory / name), full_page=True, timeout=5000)
                    screenshots.append(name)
                    return measured

                for width in WIDTHS:
                    page.set_viewport_size({"width": width, "height": 800})
                    page.goto(PAGE_URL, timeout=10_000)
                    checks["load"] = "pass"
                    record(width, "initial", 300)
                    # Discover initial controls, then check EVERY exercised state.
                    # New controls/repeated next steps are outside this bounded scan.
                    descriptors = page.locator(CONTROL_SELECTOR).evaluate_all("els => els.map((el,index) => ({index,tag:el.tagName.toLowerCase(),type:el.type,label:(el.innerText||el.getAttribute('aria-label')||el.name||el.id||'').slice(0,100)}))")
                    actions = []
                    for control in descriptors:
                        modes = ("min", "max") if control["type"] == "range" else ("first", "last") if control["tag"] == "select" else ("click",)
                        actions.extend((control, mode) for mode in modes)
                    coverage.append({"width": width, "discovered_controls": len(descriptors), "planned_actions": len(actions),
                                     "action_limit": MAX_ACTIONS, "truncated": len(actions) > MAX_ACTIONS})
                    for number, (control, mode) in enumerate(actions[:MAX_ACTIONS], 1):
                        event = {"width": width, **control, "action": mode}
                        target = page.locator(CONTROL_SELECTOR).nth(control["index"])
                        if target.count() == 0 or not target.is_visible() or not target.is_enabled():
                            interactions.append({**event, "status": "skipped", "reason": "Control absent, hidden, or disabled in this state."})
                            continue
                        before = page.locator("body").inner_html()
                        error_count = len(errors)
                        try:
                            if mode in {"min", "max"}:
                                target.evaluate("(el,mode) => { el.value = el[mode] || (mode==='min'?'0':'100'); el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true})); }", mode)
                            elif mode in {"first", "last"}:
                                target.evaluate("(el,mode) => { el.selectedIndex = mode==='first'?0:el.options.length-1; el.dispatchEvent(new Event('change',{bubbles:true})); }", mode)
                            else:
                                target.click(timeout=1500)
                            record(width, f"action-{number:02d}")
                            event.update(status="exercised", observable_dom_change=before != page.locator("body").inner_html(),
                                         script_errors=errors[error_count:])
                        except TimeoutError:
                            event.update(status="not_evaluated", reason="Control could not be exercised within the action timeout.")
                        interactions.append(event)
                    record(width, "controls")
            finally:
                browser.close()
    except TimeoutError:
        problems.append("Visual timed out during loading, interaction, or screenshot capture.")
        checks["load"] = "fail"
    except Error as exc:
        # An automation/browser failure is not evidence the artifact is broken.
        problems.append(f"Browser evaluation unavailable: {exc}")
        checks["load"] = "not_evaluated"
    problems.extend(errors)
    if measurements:
        checks["scripts"] = "fail" if errors else "pass"
        checks["nonblank"] = "fail" if any(not m["hasGraphic"] and not m["textLength"] and not m.get("contentUncertain") for m in measurements) else "not_evaluated" if any(m.get("contentUncertain") for m in measurements) else "pass"
        checks["overflow"] = "fail" if any(m["overflow"] > 2 for m in measurements) else "pass"
        if checks["math"] != "fail":
            checks["math"] = "fail" if any(m["mathErrors"] or m["svgMath"] for m in measurements) else "pass" if any(m.get("mathPresent") for m in measurements) else "not_applicable"
        checks["controls"] = "not_applicable" if not interactions else "fail" if any(e.get("script_errors") for e in interactions) else "not_evaluated" if any(e["status"] != "exercised" for e in interactions) or any(c["truncated"] for c in coverage) else "pass"
    # Partial interaction coverage is diagnostic, never a claim every control works.
    required = [checks[k] for k in ("load", "scripts", "nonblank", "overflow", "math")]
    status = "fail" if "fail" in required else "not_evaluated" if "not_evaluated" in required else "pass"
    return {"status": status, "checks": checks, "problems": list(dict.fromkeys(problems)),
            "screenshots": screenshots, "measurements": measurements, "interactions": interactions,
            "coverage": coverage, "browser_seed": 20261205, "browser_version": browser_version}


def check_render(html: str, directory: Path) -> dict:
    try:
        response = subprocess.run(
            [sys.executable, "-m", "evals.render", str(directory.resolve())], input=html,
            text=True, capture_output=True, cwd=ROOT, timeout=WORKER_TIMEOUT,
        )
        if response.returncode:
            return unavailable("Browser worker failed.")
        return json.loads(response.stdout)
    except subprocess.TimeoutExpired:
        return {"status": "fail", "problems": [f"Visual exceeded the {WORKER_TIMEOUT}-second browser limit."], "screenshots": [], "checks": {"load": "fail"}}
    except (ValueError, OSError):
        return unavailable("Browser worker unavailable or returned invalid output.")


if __name__ == "__main__":
    print(json.dumps(inspect(sys.stdin.read(), Path(sys.argv[1]))))
