"""Free integration checks in a real browser. Unavailable browsers are explicit skips."""

import pytest

from evals.render import check_render


GOOD = '<svg width="200" height="100"><circle cx="50" cy="50" r="40" fill="blue"/></svg>'


@pytest.fixture(scope="module")
def browser_ready(tmp_path_factory):
    result = check_render(GOOD, tmp_path_factory.mktemp("browser-probe"))
    if result["status"] == "not_evaluated":
        pytest.skip("Browser unavailable in this environment")
    assert result["status"] == "pass", result


@pytest.mark.parametrize("code, expected", [
    ("", "Blank output"),
    (GOOD + "<script>throw new Error('test boom')</script>", "test boom"),
    (GOOD + '<div style="width:2000px">Overflow</div>', "Horizontal overflow"),
    (GOOD + '<button onclick="missingFunction()">Click</button>', "missingFunction"),
])
def test_render_failure(browser_ready, tmp_path, code, expected):
    result = check_render(code, tmp_path)
    assert result["status"] == "fail"
    assert expected in " ".join(result["problems"])


def test_four_screenshots_and_no_network(browser_ready, tmp_path):
    result = check_render(GOOD, tmp_path / "good")
    assert result["status"] == "pass"
    assert set(result["screenshots"]) == {"700-initial.png", "700-controls.png", "360-initial.png", "360-controls.png"}
    assert all((tmp_path / "good" / name).stat().st_size > 0 for name in result["screenshots"])
    blocked = check_render(GOOD + "<script>fetch('https://example.invalid')</script>", tmp_path / "blocked")
    assert blocked["status"] == "fail"
    assert "Content Security Policy" in " ".join(blocked["problems"])


@pytest.mark.parametrize("html", [
    '<svg width="200" height="100"><defs><rect width="200" height="100"/></defs></svg>',
    '<svg width="200" height="100" style="opacity:0"><rect width="200" height="100"/></svg>',
    '<div style="visibility:hidden">This hidden explanatory paragraph should never make a blank page pass.</div>',
    '<canvas width="200" height="100"></canvas>',
])
def test_invisible_or_undrawn_content_is_blank(browser_ready, tmp_path, html):
    result = check_render(html, tmp_path)
    assert result["checks"]["nonblank"] == "fail", result


@pytest.mark.parametrize("html", ['<p>Q → K → V</p>', '<div style="width:100px;height:60px;background:blue"></div>'])
def test_short_or_css_visual_not_rejected_for_word_count(browser_ready, tmp_path, html):
    result = check_render(html, tmp_path)
    assert result["status"] == "pass", result
    assert result["checks"]["math"] == result["checks"]["controls"] == "not_applicable"


def test_intermediate_bad_tab_cannot_be_hidden_by_later_reset(browser_ready, tmp_path):
    html = GOOD + '''<div id="content" style="height:20px">Tab content</div>
    <button onclick="document.querySelector('#content').style.width='2000px'">Bad tab</button>
    <button onclick="document.querySelector('#content').style.width='10px'">Reset tab</button>'''
    result = check_render(html, tmp_path)
    assert result["status"] == "fail"
    assert result["checks"]["overflow"] == "fail"
    assert all(m["overflow"] <= 2 for m in result["measurements"] if m["stage"] == "controls")
    assert any(m["overflow"] > 2 for m in result["measurements"] if m["stage"] == "action-01")
    assert len(result["interactions"]) == 4
    assert "360-action-01.png" in result["screenshots"]


def test_range_minimum_error_and_math_failures(browser_ready, tmp_path):
    html = GOOD + '''<input type="range" min="0" max="10" value="5"
        oninput="if(this.value==='0')throw new Error('minimum fails')">'''
    result = check_render(html, tmp_path / "range")
    assert result["checks"]["scripts"] == "fail"
    assert {e["action"] for e in result["interactions"]} == {"min", "max"}
    result = check_render(GOOD + '<p>$\\notARealMathCommand{x}$</p>', tmp_path / "math")
    assert result["checks"]["math"] == "fail"


def test_partial_control_coverage_is_reported(browser_ready, tmp_path):
    html = GOOD + ''.join(f'<button>Button {i}</button>' for i in range(15))
    result = check_render(html, tmp_path)
    assert result["status"] == "pass"  # Only a bounded render smoke pass.
    assert result["checks"]["controls"] == "not_evaluated"
    assert all(c["truncated"] for c in result["coverage"])
    assert len(result["interactions"]) == 24
    assert all(e["observable_dom_change"] is False for e in result["interactions"])


def test_oracle_visual_real_verifier_math_and_all_controls(browser_ready, tmp_path):
    from evals import worker
    from evals.common import read
    from evals.tests.test_oracle import oracle_spec
    spec = oracle_spec("visual")
    generated = worker.generate(spec, "oracle", tmp_path / "agent")
    rewards = worker.verify(spec, generated, tmp_path / "verifier")
    details = read(tmp_path / "verifier/evaluation.json")
    assert rewards["oracle_pass"] == 1, details
    assert rewards["render_math_pass"] == rewards["render_controls_pass"] == 1
    assert len(details["render"]["interactions"]) == 16
    assert all(m["mathPresent"] for m in details["render"]["measurements"])
    assert len(details["render"]["screenshots"]) == 20
    assert rewards["generation_calls"] == rewards["judge_calls"] == 0
