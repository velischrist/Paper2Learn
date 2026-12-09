# What this benchmark measures

This is a fully automated benchmark of **quiz quality, visualization scientific correctness, and artifact reliability**. It compares the Paper2Learn generators and a single-call baseline on identical paper passages, background, objective, model, and output contract. Harbor runs the jobs and collects results. No human ratings are required.

Start with the exact judge instructions: [quiz rubric](rubrics/quiz.txt) and [visual rubric](rubrics/visual.txt). The benchmark objectives are in [datasets/pilot/cases.json](datasets/pilot/cases.json). They are broad learning requests: generators choose useful concepts, examples, and teaching approaches rather than covering a prescribed list of subtopics. Quiz learning value is judged within that broad request, not against an unstated content checklist; visual judging remains scientific correctness only. Output schemas and runtime constraints still apply. Changing these requests requires a fresh task export; earlier artifacts generated from detailed objectives are not matched comparisons with the simplified cases.

## Programmatic checks: can the artifact be used?

| Check | Useful conclusion | What it cannot establish |
| --- | --- | --- |
| Quiz shape | Three questions, each with four nonempty distinct options, a genuine integer key 0–3, and nonempty prompt/explanation | The key is scientifically correct |
| Quiz duplicates | Questions/options do not repeat after Unicode, whitespace, and case normalization | Semantically equivalent paraphrases are distinct |
| Optional citations | Supplied passage IDs exist | The passage supports the claim; citations are not mandatory |
| Visual shape | Title, caption, and HTML are present | The visual explains anything accurately |
| Browser load/scripts | The artifact loads in the app sandbox without observed script/console errors | Every possible execution path works |
| Nonblank output | Observable text or drawn content exists; empty canvases, hidden text, and unused SVG definitions do not count | Content is useful, readable, or aesthetically pleasing |
| Horizontal overflow | Document content stays within 700 px and 360 px, with a 2 px tolerance | Labels never overlap, or internal clipped/scrolling regions are usable |
| Math | The checked states have no observed KaTeX errors or raw LaTeX in SVG text | Equations are scientifically correct |
| Controls | Bounded actions are attempted and their intermediate states checked | Clicking a control produces the scientifically intended change |

The quiz contract and browser measurements belong to `evals/`, independently of the agent's acceptance validators. The browser still uses the application's document wrapper, bundled libraries, and CSP so it tests the actual supported runtime.

At each width, the browser records an initial screenshot, each exercised state, and a final screenshot. It clicks initially discovered buttons/checkboxes/radios, visits range minima/maxima and select first/last options, with at most **12 actions per width**. Each state is checked before the next action: a reset cannot hide an intermediate failure. The scan does not exhaust dynamic controls, repeated steps, animations, or all slider values. DOM changes are diagnostic only; a canvas can change without changing its DOM, and an irrelevant DOM change does not prove correct behavior.

Each browser check reports `pass`, `fail`, `not_evaluated`, or `not_applicable`. Missing browsers and unreadable canvas-only content are not passes. No math/controls means not applicable. Hidden/disabled controls, action timeouts, and truncated scans leave control coverage incomplete. **Overall render pass means the bounded load/script/content/overflow/math checks passed; it does not certify all controls.** Inspect the separate control status and coverage. The browser version and fixed `Math.random` seed are recorded; this is not a guarantee of identical animation timing or cross-platform pixels.

## LLM judgments: quiz quality and visualization correctness

| Artifact | Dimension | Question being judged |
| --- | --- | --- |
| Quiz, per question | Correctness | Does the keyed answer and its explanation agree with the paper? |
| Quiz, per question | Unambiguity | Is exactly one option defensibly correct under the stated conditions? |
| Quiz, per question | Learning value | Does it test meaningful understanding of this objective for this reader? |
| Quiz, per question | Distractor quality | Do wrong options represent plausible misconceptions without giveaways? |
| Visual | Scientific correctness | Are claims, relationships, equations, numbers, and code-defined transformations faithful? |

Scores are **1 seriously flawed, 2 substantial weaknesses, 3 adequate with minor issues, 4 strong**, with specific anchors for every dimension in the rubric files. Quiz dimensions are averaged over three questions. Keep dimensions separate; there is no arbitrary weighted overall quality score. These ordinal means are descriptive summaries, not calibrated measures of learning.

The judge sees the paper, objective/background, optional reference notes, and artifact, without system/model metadata. Content is marked untrusted. Reference notes supplement the paper; they are not a complete oracle. The visual judge is text-only: it cannot grade rendered readability, aesthetics, accessibility, or actual interaction responsiveness.

The rubrics permit concise questions, compact static figures, and faithful simplifications. They do not reward length, interactivity, or extra features. **The visualization judge scores scientific correctness only.** Objective alignment, coverage, explanatory clarity, and pedagogical usefulness are not scored. The objective/background remain context, not hidden grading criteria. Missing explanation affects correctness only when it creates a misleading scientific claim.

An accurate but unhelpful or off-topic visual may score well. Report this as scientific correctness, not overall visualization quality or learning effectiveness. If a visual contains no assessable scientific claims, the judge should abstain rather than award full credit for their absence. The quiz's four dimensions and all automated checks are unchanged.

Every deduction must identify an exact artifact excerpt and explain a concrete defect. Scores 1–2 require a major issue; 3 permits minor issues; 4 has no asserted defects. Factual ratings require exact quotes from identified paper passages, and factual deductions must cite that evidence. `judge.py` verifies those quotes actually occur in the supplied sources/artifact. An unsupported quote, unknown citation, inconsistent severity/score, or malformed response invalidates the judgment. If evidence is insufficient, the judge can abstain with `score=null`; the artifact then has no aggregate judge score and remains in reliability counts. Raw replies are retained for diagnosis.

**Quote validation is not proof that the reasoning is correct.** A judge can quote a real passage and draw a wrong conclusion. Free tests verify the scoring contract, evidence plumbing, and handling of failures; mocked replies do not establish the live judge's accuracy. The rubric asks the judge to check all answer alternatives, numerical comparisons, denominators, and contradictions, but that is not an independent arithmetic or scientific oracle. No paid judge calibration has been performed for this revised protocol.

## Measuring an agent improvement

1. Freeze the cases, extracted papers, reader backgrounds, objectives, reference notes, generator model/settings, judge model, and evaluator fingerprint. Change only the agent implementation for the comparison. Keep the same browser runtime where possible.
2. Report generation success and structural/render success over **all attempted cases**, including failures and budget blocks. Report browser availability and control coverage separately. A generation failure is not a low factual rating; it is a reliability failure.
3. Report each judge dimension with its evaluated sample count. Compare the same case across runs only when both outputs have valid judgments and matched observed generator models. List incomplete pairs, judge abstentions/invalid replies, and fallbacks. A render failure may still have a valid text-content judgment; present both, never call it a usable visual based on content alone.
4. Report generation and judge costs separately, plus calls and latency. Repairs/fallbacks count toward the pipeline's expense. Preserve uncertain costs rather than treating them as zero.
5. Treat a one-generation-per-system benchmark as a regression signal. It cannot establish statistical significance or broad superiority. More repetitions and held-out objectives would be needed to distinguish consistent improvement from sampling variation and tuning to these cases.

The expanded benchmark has eight papers and sixteen objectives: five CS papers and three biology papers. Two objectives from the same paper are correlated, so sixteen cases are not sixteen independent papers. Report both domain-specific results and a macro-average over papers, with individual paper results visible. The biology reader backgrounds specify relevant undergraduate prerequisites; they do not assume CS familiarity. This is a purposive coverage sample, not a representative sample of either discipline.

For stronger evidence, freeze the expanded inputs and run repeated generations for both systems using Harbor's `n_attempts`, then repeat blinded grading to measure judge variability. Compare matched cases within each repeat, and use paper-level clustering for uncertainty estimates. Keep development cases (including the inspected Attention quiz) separate from held-out evaluation claims. Adding five papers improves coverage but does not alone make the benchmark statistically conclusive. Do not pool historical scores from different evaluator protocols or generator fingerprints as if they were repeated measurements of the same system.

Harbor's `score_*` rewards use zero when no eligible judgment exists. That is **not** a 0/4 rating. Divide their aggregate mean by the eligibility mean to obtain an eligible-only mean, and always show the denominator. For each `render_<check>_*` metric, `evaluated` counts pass/fail only, `pass` counts passes, and `not_applicable` counts absence; unknowns are neither passes nor failures. A no-controls visual earns no bonus.

## Protocol changes and the original pilot

The current revision is **protocol 4**: bounded mechanical judge repairs, an explicit citation checklist, shared schema references, and an 8,000-token judge output allowance. Strict evidence validation and rubric scores are unchanged; every initial/repair call is traced and budgeted. Valid responses and explicit abstentions are not retried. Exhausted invalid responses remain unscored.

Protocol 3 removed objective alignment and explanatory clarity from the visualization judge's schema, rubric, fixtures, and Harbor score rewards. Scientific correctness retains its 1–4 anchors, evidence requirements, and abstention option. The quiz rubric and automated checks are unchanged. Exports and evaluations record the evaluator source/rubric/runtime dependency fingerprint separately from the generator fingerprint. Workers refuse new work against a changed or unversioned evaluator export, preventing mixed-version resumes. Use a fresh export after an evaluator change.

The original paid pilot and protocol 2 outputs remain historical and are not rewritten. **Do not mix earlier judge scores with protocol 4 scores.** The changed instructions can affect correctness judgments even though their anchors remain the same. To compare saved old/new artifacts under a changed rubric, explicitly regrade both sets using fresh exported tasks with the same protocol and judge. Harbor regrade does not regenerate artifacts but real judging costs money and needs budget. Changing generator code also requires a fresh export; regrading an old artifact needs task inputs with that artifact's original generator identity.

The free regression suite is in `tests/`. It includes malformed quizzes, valid-but-factually-wrong keys, blank/hidden graphics, script and math failures, intermediate overflow followed by reset, range-endpoint failures, bounded control coverage, invalid evidence, abstentions, budget handling, model mismatch, artifact integrity, and evaluator drift. The synthetic demo is a plumbing check, not evidence about either system's scientific performance.

The [free Harbor oracle](oracle/README.md) supplies fixed positive-control artifacts for one synthetic source. Both native Harbor jobs must earn `oracle_pass=1`; the visual additionally requires successful math rendering, all supported control types exercised at both widths, and 20 saved screenshots. Fixed judge replies traverse the real validator but are excluded from LLM-quality metrics. This establishes that the complete evaluation pipeline can pass known-good artifacts; it is not a calibrated judge or a set of perfect research-paper answers.
