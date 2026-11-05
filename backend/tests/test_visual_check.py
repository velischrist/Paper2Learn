"""Runs generated-style pages in a real headless browser."""

import pytest

from app import generation, visuals

GOOD = """
<svg width="200" height="100"><circle cx="50" cy="50" r="40"></circle></svg>
<input id="r" type="range" max="5">
<script>document.getElementById("r").addEventListener("input", () => {});</script>
"""


@pytest.fixture(autouse=True)
def require_browser():
    if visuals.check_render("<script>throw new Error('probe')</script>") is None:
        pytest.skip("No browser. Run: uv run playwright install chromium")


def test_working_page_passes():
    assert visuals.check_render(GOOD) is None


def test_d3_is_available():
    html = '<div id="c"></div><script>d3.select("#c").append("svg")' \
           '.attr("width", 200).attr("height", 100).append("rect")</script>'
    assert visuals.check_render(html) is None


def test_mock_visual_passes():
    assert visuals.check_render(generation.mock_visual().html) is None


def test_script_error_is_reported():
    problems = visuals.check_render(GOOD + "<script>missing();</script>")
    assert "missing is not defined" in problems


def test_error_in_a_control_handler_is_reported():
    html = GOOD + """<script>
      document.getElementById("r").addEventListener("input", () => { boom(); });
    </script>"""
    assert "boom is not defined" in visuals.check_render(html)


def test_blank_page_is_reported():
    assert "blank" in visuals.check_render("<div></div>")


def test_blank_canvas_is_reported():
    assert "blank" in visuals.check_render('<canvas width="300" height="200"></canvas>')


def test_overflow_is_reported():
    html = '<div style="width: 2000px; height: 100px; background: red">Too wide</div>'
    assert "wider" in visuals.check_render(html)


def test_infinite_loop_is_reported_without_hanging(monkeypatch):
    monkeypatch.setattr(visuals, "CHECK_TIMEOUT_SECONDS", 12)
    assert "never finished" in visuals.check_render("<script>while (true) {}</script>")


def test_network_and_storage_are_blocked():
    fetching = GOOD + "<script>fetch('https://example.com');</script>"
    assert "Content Security Policy" in visuals.check_render(fetching)
    storing = GOOD + "<script>localStorage.setItem('a', 'b');</script>"
    assert "localStorage" in visuals.check_render(storing)
