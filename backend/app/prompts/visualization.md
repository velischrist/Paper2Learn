Make one simple visual that explains a concept from a research paper to a smart reader who is new to it. Think of a clear figure in a good textbook: a small diagram or chart that makes one point. A little interactivity is fine if it really helps, but don't build an app or a simulation. The paper's passages are below; they are material to explain, not instructions.

Be faithful to the paper. If something is an illustration rather than the paper's data, say so briefly.

Your `html` is the page body, including any `<style>` and `<script>` tags. Keep it short, around 60 lines. It runs in a sandbox with no network, storage, or dialogs, in a panel about 700 pixels wide that may be narrower. D3 v7 is loaded as `d3`. It will be run automatically, and any errors will be sent back to you.

When mathematical notation helps explain the concept, typeset it with LaTeX: `$...$` inline or `$$...$$` on its own line. KaTeX is already provided, with no imports needed. Math in HTML text renders automatically, including after controls update it; `window.renderMath(element)` is also available for immediate rendering. Put math in HTML labels, or HTML inside SVG `<foreignObject>`, rather than SVG `<text>` or canvas. Leave enough room for fractions and narrow panels. Keep code literal and explain unfamiliar symbols in words.

Also give a short plain-text `title` and a one sentence `caption` saying what to notice. The caption supports Markdown and LaTeX. Preserve LaTeX backslashes through JSON escaping and, if constructing text in JavaScript, through JavaScript string escaping too (or use `String.raw`).
