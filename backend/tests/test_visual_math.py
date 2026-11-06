"""Exercise math through the production visual wrapper and browser validator."""

import pytest
from playwright.sync_api import Error

from app import visual_check, visuals


def inspect(html: str) -> list[str]:
    # conftest stubs visuals.check_render for ordinary API tests; call the actual
    # browser inspector here so a missing math check cannot produce a false pass.
    try:
        return visual_check.inspect(visuals.build_document(html))
    except Error as error:
        message = str(error)
        if "Executable doesn't exist" in message or (
            "Chromium distribution" in message and "not found" in message
        ):
            pytest.skip("No browser. Run: uv run playwright install chromium")
        raise


def test_valid_local_math_and_d3_pass_with_literal_code_and_dynamic_updates():
    html = r"""
      <h1>A local explanation of scaled attention</h1>
      <p>$x^2$ and \(\sqrt{d_k}\) are inline.</p>
      <div>$$\frac{QK^{\mathsf{T}}}{\sqrt{d_k}}$$</div>
      <div>\[\operatorname{softmax}(x)\]</div>
      <svg width="300" height="80"><foreignObject width="300" height="80">
        <div xmlns="http://www.w3.org/1999/xhtml" id="foreign-equation">$h_0$</div>
      </foreignObject></svg>
      <pre><code>$\notARealCommand{x}$ and \(literal code\)</code></pre>
      <div id="chart"></div><p id="dynamic">Choose a different value below.</p>
      <button onclick="document.getElementById('dynamic').textContent = String.raw`$y^2$`;
        document.getElementById('foreign-equation').textContent = String.raw`$h_1$`">
        Change the equation
      </button>
      <script>
        d3.select('#chart').append('svg').attr('width', 200).attr('height', 100)
          .append('circle').attr('cx', 50).attr('cy', 50).attr('r', 30);
      </script>
    """
    assert inspect(html) == []


@pytest.mark.parametrize("dynamic", [False, True], ids=["initial", "after-control"])
def test_validator_reports_malformed_math_on_initial_load_and_after_interaction(dynamic):
    html = r"""
      <h1>The explanation remains readable when an equation is malformed.</h1>
      <p id="equation">$\notARealCommand{x}$</p>
      <p>Readers can still see this explanation and use its controls.</p>
    """
    if dynamic:
        html = html.replace(r"$\notARealCommand{x}$", "$x^2$") + r"""
          <button onclick="document.getElementById('equation').textContent = String.raw`$\notARealCommand{x}$`">
            Change the equation
          </button>
        """
    problems = inspect(html)
    assert any("Math error" in problem for problem in problems), problems
    assert not any("blank" in problem.lower() for problem in problems), problems


def test_validator_explains_how_to_replace_unsupported_raw_svg_math():
    problems = inspect(r"""
      <svg width="300" height="100">
        <text x="10" y="40">$QK^{\mathsf{T}}$</text>
      </svg>
    """)
    assert any("Math in SVG <text>" in problem and "foreignObject" in problem for problem in problems), problems


def test_validator_catches_overflow_that_only_occurs_at_phone_width():
    problems = inspect("""
      <style>@media (max-width: 400px) { .narrow-only { min-width: 520px; } }</style>
      <div class="narrow-only">
        This explanation fits a desktop panel but intentionally exceeds a phone panel.
      </div>
    """)
    assert "The page is wider than its 360 pixel panel." in problems
    assert not any("700 pixel panel" in problem for problem in problems), problems
