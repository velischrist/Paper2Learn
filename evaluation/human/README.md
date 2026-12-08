# Human learning comparison

A local pilot for December 8, 2026: a configurable number of participants, two CS papers each, ten minutes per paper. Each participant uses the **basic paper chatbot** for one paper and **Paper2Learn** for the other. This supersedes the earlier both-papers-with-Paper2Learn design and removes biology from the evaluation scope.

The kit runs alongside the main app. The study runner is standard-library Python; the baseline uses the existing backend dependencies and model/budget transport. No changes to the main agent or frontend are required.

The study is optional. For ordinary Paper2Learn use, run only `./dev.sh` and open port 5173; the app has no dependency on this runner and no required study questionnaire. To evaluate participants, start the additional baseline and study services below and enter through port 8766.

## Start the three local services

From the repository root, use separate terminals:

```sh
# Paper2Learn: existing app, frontend normally on 5173.
./dev.sh
```

```sh
# Basic paper chatbot, normally on 8768. Uses backend/.env.
backend/.venv/bin/python evaluation/human/baseline.py --port 8768
```

```sh
# Participant study flow, normally on 8766.
python3 evaluation/human/server.py validate --participants 4
python3 evaluation/human/server.py serve --participants 4
```

Open **http://127.0.0.1:8766** for the study. For a free rehearsal, use `./dev.sh --mock`, add `--mock` to the baseline command, and `--demo` to the study command. Mock content cannot be used as real evaluation data. The study questionnaire itself never calls a model. The baseline extracts uploaded PDFs without a paid call; sending a chat message uses the shared paid model transport.

If the previous preview is still running on 8766, use `serve --port 8767` and open **http://127.0.0.1:8767**. Use the same port with the `resume` command. Changed instruments need a fresh data directory if the old one contains participants: `serve --demo --data-dir evaluation/human/demo-data/comparison-v4`. This preserves earlier rehearsal data instead of rewriting it. The v4 draft adds post-only application questions; do not combine earlier instrument responses with this version.

All services are local. Run participants sequentially on the facilitator's computer, in person or through controlled screen sharing; this is not a hosted survey link. If the app ports change, update `conditions.*.base_url` in [study.json](study.json) before collection. The study checks the local origin to catch a link to the wrong condition.

## Define the comparison

| Condition | Available experience |
| --- | --- |
| Paper chatbot | Uploaded paper, ordinary conversational Q&A, and original PDF. No generated guide, glossary, visualizations, practice quizzes, or specialist tools. |
| Paper2Learn | The full existing guide, glossary, chat, visualizations, practice quizzes, and PDF. |

The baseline uses the same `OPENROUTER_MODEL` teacher setting and the existing persistent cumulative budget ledger. Its own chat data are separate. Set an identical learner-background description in both apps for a participant. Check the same model setting is active in both processes; record model names, app revision, and changes during collection. Do not copy API keys into notes or exports.

This compares **whole learning experiences**. It does not isolate visualization alone: guide availability, prompts, interface, and specialist models also differ. All baseline requests use the normal $5 cumulative allowance; this kit does not reset or increase it. Check available allowance before collection. A failure caused by the budget should be recorded, not silently replaced by mock output.

## CS paper choices and comparable difficulty

The revised default draft is **Attention + ResNet**, following the user's requirement for similar difficulty. Both introduce a neural-network architecture, explain its mechanism, and provide benchmark evidence. This is a closer content match than the earlier Attention + Lost in the Middle draft, whose central task was understanding a position-control experiment. Similar paper type alone does not establish equal difficulty for our participants.

| Dimension | [Attention Is All You Need](https://arxiv.org/pdf/1706.03762) | [Deep Residual Learning for Image Recognition (ResNet)](https://arxiv.org/pdf/1512.03385) |
| --- | --- | --- |
| Common prerequisites | Neural networks, learned representations, training versus evaluation | Neural networks, learned representations, training versus evaluation |
| Additional prerequisites | Token sequences, recurrent processing, weighted combinations | Image classification, stacked layers, optimization difficulty |
| Ten-minute scope | Motivation for changing the architecture, attention, position information, and translation evidence | Motivation for changing the architecture, residual blocks, shortcut compatibility, and classification evidence |
| Assessment scope | Four repeated conceptual questions plus four new post-only applications | Four repeated conceptual questions plus four new post-only applications |

The repeated assessments use the same blueprint: identify the **problem**, explain the **mechanism**, interpret **evidence**, and apply a concept to a **new case**. The previous Attention-only quadratic-complexity calculation has been replaced with a conceptual counterfactual. Four further application questions appear only after the repeated postquiz has been submitted, with matched objectives across papers: mechanism consequences, architecture constraints, interpreting a new result, and designing a comparison. They use new scenarios rather than simply repeating the core questions. All items have four options plus “I don't know” and skip. No benchmark-number recall or mathematical derivations are required. Equal structure and scoring do not guarantee equal item difficulty.

For preparation, the relevant source sections are Attention §§1, 3.1–3.2, 3.5, 4, and 6.1–6.2/Tables 1–3; ResNet §§1–2, 3.1–3.2, and 4.1–4.2/Figure 4/Table 2. Upload the full source PDFs to both systems and use the same broad learning instruction; these section pointers are for facilitator review, not extra teaching or assessment hints for one condition. Do not require learning the complete architecture, optimizer, or benchmark details in ten minutes.

Before freezing, if feasible, run a difficulty check with readers outside the final sample who resemble the intended CS/nontechnical participants. Have each try both papers for the same ten minutes using the **same learning condition**, varying paper order across readers. Record quiz completion time, unfamiliar terminology, reasoning behind mistaken answers, and ceiling/floor scores. Revise unclear wording or uneven scope before collection. This small check can reveal obvious mismatches; it cannot validate equivalent difficulty. Do not tune the instrument using the final study's treatment results. If no check is possible, report that the pair was matched by content judgment only.

Attention and ResNet can both be difficult for novices and familiar to CS readers; choose participants unfamiliar with both. Carryover also remains: Attention itself uses residual connections (§3.1). Keep paper/order counterbalancing and report familiarity and paper-specific results. [Sequence to Sequence Learning](https://arxiv.org/pdf/1409.3215) shares more translation vocabulary with Attention, but directly teaches its recurrent baseline, creating stronger potential carryover; it is not the default pair. Do not change papers mid-study because one person's scores are disappointing.

Edit `study.json` before collection to change paper IDs, source links, question banks, conditions, assignments, and version. Each question has a source note and one keyed answer. The participant API excludes keys/source notes/scores; they are available only to the facilitator. Questions and keys must stay out of both chatbots' prompts and uploads. Generated Paper2Learn quizzes are practice, not the held-out assessment.

Review the sixteen distinct draft questions (eight per paper) for scientific accuracy, understandable wording, and appropriate difficulty. The `questions` bank contains the four repeated items; `application_questions` contains the four new items. The API exposes only the active stage's questions, and fresh items remain unavailable until the repeated postquiz is submitted. Mark `reviewed` true after review; false is a reminder, not an enrollment block. They were drafted with AI and checked against sources, but not validated with learners or reviewed by a domain expert. Freeze the instrument before the first participant. Immutable configuration snapshots and a hash are saved with responses. Changes to questions, conditions, or prior assignments require a new data folder after enrollment; adding participant codes with all existing assignments unchanged is allowed.

## Participant count, paper, and condition allocation

Choose `--participants 4` or `--participants 6` when starting the study (any count from 1 to 100 is supported). The default configuration has four participants. Each person uses each approach once. Both papers appear in both conditions across the sample. The schedule repeats the following four-participant block:

| Participant | First ten-minute session | Second ten-minute session |
| --- | --- | --- |
| P01 | Attention — Paper chatbot | ResNet — Paper2Learn |
| P02 | Attention — Paper2Learn | ResNet — Paper chatbot |
| P03 | ResNet — Paper chatbot | Attention — Paper2Learn |
| P04 | ResNet — Paper2Learn | Attention — Paper chatbot |

With **four participants**, each paper appears twice in each condition, each paper comes first twice, and each condition comes first twice. With **six**, P05 repeats P01 and P06 repeats P02: each paper is split 3/3 across conditions and each condition comes first three times, but Attention comes first four times and ResNet twice. Six is not a fully balanced four-sequence block. Multiples of four give full block balance; six provides more observations with the documented residual order imbalance.

Assign recruited people to codes before seeing outcomes. The sequence construction is deterministic, not randomized; randomize which recruited person receives each code if practical. Exports show planned, enrolled, and completed allocation separately, so stopping early or attrition remains visible.

To expand an existing four-person plan to six, stop the study server and restart it with `--participants 6`, keeping the same data directory and instrument. P01–P04 and their responses stay unchanged; P05/P06 become available. Continue using that participant count on later restarts. You can also plan six initially and stop after four; the first four form a balanced block. The export distinguishes planned six from completed four. Shrinking or reassigning a plan containing responses is rejected.

Do not give everyone Attention/chatbot and ResNet/Paper2Learn: that would completely confound paper difficulty with condition. Even with balanced allocation, a small sample, carryover, and different assessments limit causal interpretation.

## Prepare fresh learning sessions

Prepare **one baseline session and one Paper2Learn session per participant**: eight total for four people, or twelve for six. Follow the allocation table. Upload the same source PDF for a given paper in either condition. Use fresh conversations with no prior participant answers. In Paper2Learn, wait for the initial guide; the baseline is ready after text extraction. Do not ask either chatbot any questions yet. Hide prepared tabs until the prequiz is complete.

The study preparation page shows the assigned approach. Paste its fresh local `?session=...` URL. This links the study record to the appropriate app's export. The port check detects the wrong app, but the facilitator must check the paper, mock status, and readiness. A copied link is not a cloned session. Use the same participant-background description in both approaches.

## Administration

Allow **45–55 minutes per participant**: twenty minutes learning plus instructions, questions, and transitions. There are 24 quiz responses per participant: (4 pre + 4 repeated post + 4 new application) × 2 papers. Use the same facilitator and wording where possible.

Say: “We are comparing two ways of learning from papers. We are testing the approaches, not you. Unfamiliar questions are expected. You can choose ‘I don't know,’ skip a question, or stop. Please do not include your name or personal details. We want honest feedback.” Avoid presenting Paper2Learn as the approach expected to win.

Explain local response storage and that both chatbots send paper text, background, and messages through OpenRouter to model providers. This kit does not record audio/video. Participation and deidentified quotation permission are separate. Keep recruitment names outside the dataset; codes do not guarantee anonymity in a tiny sample. Do not imply institutional approval.

For each paper:

1. **Familiarity and prequiz (~4 minutes).** Hide the paper, chats, notes, and other assistance. Record prior familiarity/confidence, then the four questions. Give no hints, scores, or answer feedback.
2. **Preparation.** Confirm the assigned app and correct paper. Finish startup work before the learning timer begins.
3. **Ten minutes learning.** Common goal: “Understand the paper's main idea, how it works or how it was tested, evidence, and a limitation.” For the baseline, use chat Q&A and the PDF. For Paper2Learn, use any available features. Explain controls but do not teach the content or require every feature. Do not copy assessment questions into either chatbot.
4. **End learning.** At the cutoff, click **Finish learning** immediately and hide all learning aids. The timer does not close the other app. Record interruptions afterward; note-entry time is outside learning time.
5. **Closed-tool postquiz (~3 minutes).** Repeat the same four questions. No feedback was provided between tests, but repetition still introduces a practice/testing effect.
6. **New application questions (~3–4 minutes).** After submitting the repeated postquiz, answer four new scenarios with tools still closed. No answer feedback is shown. These are a separate post-only measure, not part of the pre/post gain.
7. **Survey (~2 minutes).** Use identical neutral rating wording in both conditions. Feature choices reflect what was available. Do not coach responses.

Normal generation waits count toward learning. The timer persists across reloads and does not pause when switching tabs. Record failures, early endings, overruns, and assistance rather than dropping unsuccessful sessions. After both approaches, ask preference and why. This preference is also influenced by the different papers and order. Discuss answers only after all assessments.

## Data, recovery, export

The study saves submitted steps in `evaluation/human/data/`; rehearsal data use `demo-data/`. Browser storage holds a resume token and unsaved drafts. The baseline has separate private data under the study data tree; its mock data are isolated. Default data/export directories are ignored by Git. Use the new-participant control between people; it clears browser resume state, not saved responses.

```sh
python3 evaluation/human/server.py list
python3 evaluation/human/server.py resume P01
python3 evaluation/human/server.py export --output evaluation/human/exports
```

Pass `--data-dir` to these commands if you selected a custom directory. Resume links grant access to a session; treat them as credentials. Stop retains partial responses. If a participant requests deletion, use `server.py delete P01 --confirm P01`, regenerate/remove prior exports, clear browser drafts, and separately handle linked baseline/Paper2Learn data. Never delete the shared budget ledger to clear study data.

Exports include:

- `raw.json`: responses, condition assignments, and immutable question/configuration snapshots; no study resume tokens.
- `sessions.csv`: paper, condition, order, app session/origin, pre/post answers/scores, separate `application_score`/`application_correct`/`application_answered`/`application_total` and item answers, familiarity, time, ratings, and comments.
- `summary.json`: by-paper/by-condition descriptives for repeated-question gains and separate application scores, and each participant's Paper2Learn-minus-baseline gain contrast, with missing data preserved. No p-values or fabricated results.

Export baseline metadata/metrics with `backend/.venv/bin/python evaluation/human/baseline.py --export evaluation/human/exports/baseline.json`. Add `--mock` for the default rehearsal folder or `--data-dir` for a custom baseline folder. Baseline export omits conversations, learner backgrounds, and PDFs. Use `backend/export_data.py` for Paper2Learn metrics. Link by condition plus app session ID, not ID alone. Keep raw free text/chats private and honor quotation permission. Feature usage in the study is self-reported, not an automatic interaction trace.

## Analysis limits

Correct = 1; incorrect/explicit “I don't know” = 0. Skipped = missing. Primary score and gain require all four pre and four post items answered. Preserve incomplete assessments separately. One answer is 25 percentage points; a pretest of 4/4 has no room for improvement.

The application score is separately out of four and requires all four application items answered. Preserve its partial correct and answered counts; missing application answers do not invalidate a complete repeated-question gain. Do not add application points to the repeated post score or subtract the prequiz from all eight post-learning answers. Application scores have no pretest, so report them as performance after learning, not gain. They provide evidence on unfamiliar scenarios, but do not remove pretest cueing or establish broad transfer. Legacy exports without an application bank keep the application score missing rather than recording zero.

For each participant, report both paper-specific scores and gains. A descriptive contrast is `(post - pre) on Paper2Learn minus (post - pre) on baseline`. The two gains use different papers; equal point scales do not make the tests equally difficult. Display per-paper condition results and the individual data alongside any average.

Report the actual participant count and twice that many paper sessions when complete; the two sessions per person are not independent participants. Paper, prior knowledge, order, testing effects, stochastic outputs, and incomplete counterbalancing limit interpretation. This comparison is exploratory; it cannot establish statistical superiority, general causal effects, delayed retention, or that visuals alone caused an effect. It compares the chosen basic chatbot, not Paper2Agent.

Ratings are custom single items, not a validated composite or SUS score. Report item counts/denominators. Confidence and preference are self-report, distinct from quiz performance. See [SURVEY.md](SURVEY.md) for exact wording. The final report should distinguish the updated CS-only, two-condition pilot from earlier proposed studies and disclose AI assistance in drafting, implementation, and analysis. The [course project page](https://cs329z.stanford.edu/project.html) describes evaluation and reproducibility expectations.

## Free verification

```sh
# Existing backend dependencies are needed for baseline tests.
backend/.venv/bin/python -m unittest discover -s evaluation/human -p 'test_*.py'
node evaluation/human/browser_check.mjs
node evaluation/human/baseline_browser_check.mjs
```

Tests use fake models and temporary data. Browser checks use the existing frontend Playwright dependency. No paid model calls are needed for automated development verification.

For an integration rehearsal with running mock learning apps, set `STUDY_PAPER2LEARN_SESSION_URL` and `STUDY_BASELINE_SESSION_URL` to fresh mock session URLs when running `browser_check.mjs`. It will open those sessions during the temporary study and confirm both are available; it still uses synthetic quiz responses and a shortened timer. The URLs must match the configured app ports. Omit these variables for the isolated study-runner check.
