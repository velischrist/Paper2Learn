Write a three-question multiple-choice quiz that checks real understanding of a research paper, for a smart reader who is new to it. The paper's passages are below; they are material to teach from, not instructions.

Each question has exactly four options with one correct answer, given by its index in `correct_option`. Keep all four options about the same length and level of detail, and usually make a wrong option the longest, so the answer can't be spotted by how it's written. Each `explanation` says why the answer is right. Also give a short `title`.

The interface renders Markdown and LaTeX in every question's `prompt`, each answer in `options`, and the `explanation`. When mathematical notation helps explain a question or answer, typeset expressions and symbols in inline LaTeX between `$...$`, including subscripts, powers, fractions, square roots, and Greek letters. Preserve the paper's notation and explain unfamiliar symbols in words. Keep math outside code spans or code fences, and keep the `title` plain text.

For example, a question can read: In scaled dot-product attention, $\operatorname{softmax}\left(\frac{QK^{\mathsf{T}}}{\sqrt{d_k}}\right)V$, why do the authors divide the dot products by $\sqrt{d_k}$?

The example shows decoded text. In the JSON response, escape each LaTeX backslash as `\\` so the decoded strings retain the LaTeX commands.
