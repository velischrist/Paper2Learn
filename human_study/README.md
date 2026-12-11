# Human learning comparison

A local pilot for December 8, 2026: a configurable number of participants, two CS papers each, ten minutes per paper. Each participant uses the **basic paper chatbot** for one paper and **Paper2Learn** for the other. This supersedes the earlier both-papers-with-Paper2Learn design and removes biology from the evaluation scope.

The kit runs alongside the main app. The baseline shares the existing backend dependencies and model/budget transport. The questionnaire never sends assessment questions to a model; automatic preparation uploads only the assigned source PDF and learner background to the assigned learning app.

The study is optional. For ordinary Paper2Learn use, run only `./dev.sh` and open port 5173; the app has no dependency on this runner and no required study questionnaire. For the study, use `./human_study/study.sh` and enter through port 8766.

## Self-serve setup for participants

For participants, see the [setup guide](participant_guide/survey.md), [printable guide](participant_guide/survey.pdf), and [video walkthrough](participant_guide/study-walkthrough.mp4).

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and [Node.js 20+ with npm](https://nodejs.org/en/download), and have Git and curl available. Use macOS, Linux, or WSL on Windows. Then:

```sh
git clone https://github.com/velischrist/Paper2Learn.git
cd Paper2Learn
./human_study/study.sh
```

The launcher asks for an OpenRouter key if one is not already configured, saves it locally in ignored `backend/.env`, installs project dependencies, caches the two study PDFs, starts the apps and study, and opens **http://127.0.0.1:8766**. Obtain the key from your inviter or use your own key with credit. Keep this terminal open throughout the study. First-run dependency installs can take several minutes. If a prerequisite is missing, the launcher explains what to install; it does not install system-wide tools automatically.

Use **the participant code assigned by the person who invited you**. Each local installation knows only its own responses, so everyone must receive a unique code from a shared team list. The launcher offers P01–P06 by default. The team may use `./human_study/study.sh --participants 4` (or another count); distribute the same command, repository revision and participant plan to everyone. A code chooses both paper/condition orderings automatically.

After each prequiz, preparation creates a fresh session with the correct PDF and the same background description for both approaches. Wait until preparation finishes, then click **Start learning**. That one button starts the timer and opens the assigned learning page in the same tab. A countdown is visible inside both learning apps. At the deadline, the page hides the paper, conversation, and artifacts and returns to the study for the interruption note and postquiz. Reopening or reloading a linked session does not extend its window; the backend also denies content and new actions outside the saved learning period. No uploads or session-link copying are needed. Source PDFs are pinned to Attention v7 and ResNet v1, verified against committed SHA-256 hashes, and cached in ignored `human_study/paper-cache/`. The interface keeps the source content locked until the prequiz is submitted and Start learning is clicked. Personalized guides are generated fresh; earlier participants' conversations and quizzes are not reused. Initial preparation is outside the ten minutes; generation requested while learning counts toward the timer.

At completion, or after stopping early, click **Download results ZIP** and send the file to **the person who invited you**. The file is not uploaded automatically. No repository write access or Git push is needed. Download again if needed. The ZIP contains only this participant's responses, scores, survey, linked app metrics, and provenance; it excludes API keys, resume credentials, raw databases, PDFs, chat text, and unrelated sessions. If app metrics cannot be read, the download still preserves responses and lists the missing metrics in its manifest. Keep the local files so a later download can include recovered metrics.

If you started a study before the folder rename, keep its data in place. From the repository root, resume it with `./human_study/study.sh --data-dir evaluation/human/data/selfserve-v6`, or `./human_study/study.sh --demo --data-dir evaluation/human/demo-data/selfserve-v6` for a rehearsal. Use the original participant count, browser, and ports. Existing learning sessions refer to the study database by its absolute path.

Press `Ctrl+C` to stop all services. Restart the same command and use the same browser to resume. Submitted steps and prepared session IDs persist; the browser also keeps unsaved form drafts. Real self-serve responses are in `human_study/data/selfserve-v6/`. Rehearsals use `human_study/demo-data/selfserve-v6/`, including separate mock app data. Ordinary real app sessions continue using the existing app data directory and cumulative budget ledger.

```sh
# Free rehearsal; fake content and clearly labeled demo results.
./human_study/study.sh --demo

# Print the URL instead of opening a browser automatically.
./human_study/study.sh --demo --no-open

# New rehearsal folder, without deleting previous attempts.
./human_study/study.sh --demo --data-dir /tmp/paper2learn-rehearsal
```

For a quick rehearsal, use **Return to study** in the learning-page countdown, then expand **Need to finish before the timer ends?** and enter “Testing the workflow”; this lets you continue without waiting ten minutes. Use the full time for real participants. Each study database has its own browser resume state. Switching between rehearsal, real data, or another data folder preserves the earlier session and shows the correct session or a fresh welcome screen automatically. Older saved links are checked before migration; a missing old session does not block enrollment. A temporary connection failure keeps the saved session and drafts available for retry.

Use `--port`, `--baseline-port`, `--backend-port`, and `--frontend-port` if the default ports are occupied. Restore the same ports on resume because the saved study records the assigned app origins. All services bind locally. `./human_study/study.sh --help` lists options. Real preparation uses the configured OpenRouter models and existing spending cap; `--demo` never calls a paid model.

## Manual setup for facilitators

From the repository root, use separate terminals:

```sh
# Paper2Learn: existing app, frontend normally on 5173.
./dev.sh
```

```sh
# Basic paper chatbot, normally on 8768. Uses backend/.env.
backend/.venv/bin/python human_study/baseline.py --port 8768
```

```sh
# Participant study flow, normally on 8766.
python3 human_study/server.py validate --participants 4
python3 human_study/server.py serve --participants 4
```

Open **http://127.0.0.1:8766** for the study. For a free rehearsal, use `./dev.sh --mock`, add `--mock` to the baseline command, and `--demo` to the study command. Mock content cannot be used as real evaluation data. The study questionnaire itself never calls a model. The baseline extracts uploaded PDFs without a paid call; sending a chat message uses the shared paid model transport.

If the previous preview is still running on 8766, use `serve --port 8767` and open **http://127.0.0.1:8767**. Use the same port with the `resume` command. Changed instruments need a fresh data directory if the old one contains participants: `serve --demo --data-dir human_study/demo-data/comparison-v6`. This preserves earlier rehearsal data instead of rewriting it. The v6 draft requires all assessment answers, six software ratings, and final preference, and enforces the learning deadline in self-serve sessions. The question text and answer banks are unchanged. Start new collection in a fresh folder if v5 or an earlier instrument already has responses; keep earlier results labeled by their instrument version.

All services are local. The manual workflow can be used sequentially on the facilitator's computer, in person or through controlled screen sharing; self-serve participants use the launcher above on their own computers. Neither is a hosted survey link. For manual setup, if the app ports change, update `conditions.*.base_url` in [study.json](study.json) before collection. The study checks the local origin to catch a link to the wrong condition.

## Define the comparison

| Condition | Available experience |
| --- | --- |
| Paper chatbot | Uploaded paper, ordinary conversational Q&A, and original PDF. No generated guide, glossary, visualizations, practice quizzes, or specialist tools. |
| Paper2Learn | Guide, glossary, chat, PDF, and personalized learning tools: Visuals, Quizzes, Equations, Big picture, Primers, and Linkup. Learners can change which tools are enabled. |

The baseline uses the same `OPENROUTER_MODEL` teacher setting and the existing persistent cumulative budget ledger. Its own chat data are separate. Set an identical learner-background description in both apps for a participant. Check the same model setting is active in both processes; record model names, app revision, and changes during collection. Do not copy API keys into notes or exports.

This compares **whole learning experiences**. It does not isolate visualization alone: guide availability, prompts, interface, and specialist models also differ. Leave personalization enabled and let people change their tools; they need not try every feature. Record the app's initial/final available tools alongside the survey's self-reported usage. All baseline requests use the configured shared cumulative allowance; this kit does not reset or increase it. Check available allowance before collection. A failure caused by the budget should be recorded, not silently replaced by mock output.

## CS paper choices and comparable difficulty

The revised default draft is **Attention + ResNet**, following the user's requirement for similar difficulty. Both introduce a neural-network architecture, explain its mechanism, and provide benchmark evidence. This is a closer content match than the earlier Attention + Lost in the Middle draft, whose central task was understanding a position-control experiment. Similar paper type alone does not establish equal difficulty for our participants.

| Dimension | [Attention Is All You Need](https://arxiv.org/pdf/1706.03762) | [Deep Residual Learning for Image Recognition (ResNet)](https://arxiv.org/pdf/1512.03385) |
| --- | --- | --- |
| Common prerequisites | Neural networks, learned representations, training versus evaluation | Neural networks, learned representations, training versus evaluation |
| Additional prerequisites | Token sequences, recurrent processing, weighted combinations | Image classification, stacked layers, optimization difficulty |
| Ten-minute scope | Motivation for changing the architecture, attention, position information, and translation evidence | Motivation for changing the architecture, residual blocks, shortcut compatibility, and classification evidence |
| Assessment scope | Four repeated conceptual questions plus four new post-only applications | Four repeated conceptual questions plus four new post-only applications |

The repeated assessments use the same blueprint: identify the **problem**, explain the **mechanism**, interpret **evidence**, and apply a concept to a **new case**. The previous Attention-only quadratic-complexity calculation has been replaced with a conceptual counterfactual. Four further application questions appear only after the repeated postquiz has been submitted, with matched objectives across papers: mechanism consequences, architecture constraints, interpreting a new result, and designing a comparison. They use new scenarios rather than simply repeating the core questions. All items have four options plus “I don't know.” Every item requires a response; uncertainty is a valid answer. No benchmark-number recall or mathematical derivations are required. Equal structure and scoring do not guarantee equal item difficulty.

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

`./human_study/study.sh` handles this automatically after the prequiz. The following instructions apply only to the manual facilitator workflow.

Prepare **one baseline session and one Paper2Learn session per participant**: eight total for four people, or twelve for six. Follow the allocation table. Upload the same source PDF for a given paper in either condition. Use fresh conversations with no prior participant answers. In Paper2Learn, wait for the initial guide; the baseline is ready after text extraction. Do not ask either chatbot any questions yet. Hide prepared tabs until the prequiz is complete.

The study preparation page shows the assigned approach. Paste its fresh local `?session=...` URL. This links the study record to the appropriate app's export. The port check detects the wrong app, but the facilitator must check the paper, mock status, and readiness. A copied link is not a cloned session. Use the same participant-background description in both approaches.

## Administration

Allow **45–55 minutes per participant**: twenty minutes learning plus instructions, questions, and transitions. There are 24 quiz responses per participant: (4 pre + 4 repeated post + 4 new application) × 2 papers. Use the same facilitator and wording where possible.

Keep the introduction friendly: “Thanks for helping us try this! You'll use two ways of learning from papers, then tell us how it went. No prep needed. ‘I don't know’ is fine; answer every quiz question, and you can stop anytime. Please tell us what was confusing or annoying too—that's useful feedback.” Use the same framing for everyone and avoid suggesting which approach should win.

Let people read the short intro on screen: answers stay on the study computer, chatbot inputs go through OpenRouter to model providers, and the kit does not record audio/video. The optional quote checkbox is separate from taking part. Use participant codes in the export.

For each paper:

1. **Familiarity and prequiz (~4 minutes).** Hide the paper, chats, notes, and other assistance. Record prior familiarity/confidence, then the four questions. Give no hints, scores, or answer feedback.
2. **Preparation.** Confirm the assigned app and correct paper. Finish startup work before the learning timer begins.
3. **Ten minutes learning.** Common goal: “Understand the paper's main idea, how it works or how it was tested, evidence, and a limitation.” For the baseline, use chat Q&A and the PDF. For Paper2Learn, use any available features. Explain controls but do not teach the content or require every feature. Do not copy assessment questions into either chatbot.
4. **End learning.** In self-serve mode the learning page locks at the deadline and returns to the study automatically. The saved learning duration is capped at the assigned window, including after browser sleep; reloads cannot restart it. Record interruptions afterward. The manual facilitator workflow still requires the facilitator to close or hide any separately prepared, unbound learning tabs.
5. **Closed-tool postquiz (~3 minutes).** Repeat the same four questions. No feedback was provided between tests, but repetition still introduces a practice/testing effect.
6. **New application questions (~3–4 minutes).** After submitting the repeated postquiz, answer four new scenarios with tools still closed. No answer feedback is shown. These are a separate post-only measure, not part of the pre/post gain.
7. **Survey (~2 minutes).** Six required shared ratings cover confidence, clarity, ease, enjoyment, reuse, and fit to the person's background, followed by optional feature use and comments. Feature choices reflect the software used. Let people answer in their own words.

Normal generation waits count toward learning. The timer persists across reloads and does not pause when switching tabs. Record failures, early endings, overruns, and assistance rather than dropping unsuccessful sessions. After both approaches, ask preference and why. This preference is also influenced by the different papers and order. Discuss answers only after all assessments.

## Short reference video

Aim for **2½–3 minutes**, showing the sequence once. This is a quick orientation for people we know, not a formal training video. The actual session remains about 45–55 minutes. Pause briefly over each control; there is no need to read every survey item or demonstrate every learning tool.

| Time | Show and explain |
| --- | --- |
| 0:00–0:25 | Welcome, participant code, and background. “Thanks for helping us try this—no prep needed.” |
| 0:25–0:45 | Sample quiz controls. Four questions before each paper; Every question needs an answer; “I don't know” is fine. |
| 0:45–1:25 | One Start learning button and the countdown inside the learning app. One paper uses the chatbot, the other Paper2Learn; ten minutes each. Show chat and where to change tools, without teaching paper content. |
| 1:25–2:10 | Automatic return when time is up; learning aids are locked. Four repeated questions, then four new ones, then six ratings and comments. |
| 2:10–2:40 | Repeat for the second paper, choose a preferred approach, and finish. “Please tell us what didn't work, too.” |

Suggested narration:

> Hey, thanks for helping us try Paper2Learn. This video just shows how the session works. The whole thing takes about 45 to 55 minutes, including twenty minutes exploring two papers.
>
> Start with the code we give you, read the short intro, and tell us a little about your background. You don't need to prepare or study anything beforehand.
>
> Before each paper, there are a few familiarity questions and four multiple-choice questions. Answer what you can with the paper and learning tools closed. Choose an answer for each question; “I don't know” is a useful answer.
>
> Next, the study prepares your learning page. One paper uses a basic chatbot and PDF; the other uses Paper2Learn. Once it's ready, click Start learning. That opens the page and starts the ten-minute timer together.
>
> Ask questions and explore in whatever way works for you. In Paper2Learn, you can use the suggested tools or change them. You don't need to try everything. The timer keeps running while you switch tabs.
>
> When time is up, the learning page locks and returns you to the study. Put any notes away. You'll answer the original four questions again, then four new questions applying what you learned.
>
> After that, give six quick ratings, tick the features you used, and tell us what helped or got in the way. Be honest—confusing parts and things you disliked are especially useful.
>
> Then repeat with the other paper and approach. Finally, tell us which approach you'd choose again and why. Download your results ZIP and send it to the person who invited you. Written comments are optional and you can stop anytime; if something breaks, just tell us.

For a setup walkthrough, add about two minutes to show cloning, `./human_study/study.sh`, and the assigned code; cut dependency downloads and generation waits. Hide the API key. For the recording, `--demo` separates rehearsal data but still uses the real quiz bank. Use placeholder questions in a temporary `--config` copy, or crop/blur quiz text. Keep the ten-minute timer visible and cut the waiting time out of the video. The video can be shared normally; each participant's localhost address refers to their own computer.

## Data, recovery, export

The manual study saves submitted steps in `human_study/data/`; rehearsal data use `demo-data/`. The self-serve launcher uses the `selfserve-v6/` subfolder of each. Browser storage holds a resume token and unsaved drafts. The baseline has separate private data under the study data tree; its mock data are isolated. Default data/export directories are ignored by Git. Use the new-participant control between people; it clears browser resume state, not saved responses. The browser ZIP is the simplest per-participant export. These CLI commands remain available for facilitators:

```sh
python3 human_study/server.py list
python3 human_study/server.py resume P01
python3 human_study/server.py export --output human_study/exports
```

Pass `--data-dir` to these commands if you selected a custom directory. Resume links grant access to a session; treat them as credentials. Stop retains partial responses. If a participant requests deletion, use `server.py delete P01 --confirm P01`, regenerate/remove prior exports, clear browser drafts, and separately handle linked baseline/Paper2Learn data. Never delete the shared budget ledger to clear study data.

For self-serve recovery, use `python3 human_study/server.py resume P01 --data-dir human_study/data/selfserve-v6`; add the matching `--port` if changed. For demo recovery use the corresponding `demo-data/selfserve-v6` folder. When combining friends' ZIPs, match participant codes against the team's assignment list and check manifest run IDs, study versions, and demo labels; a repeated download of the same run is not an additional participant.

Exports include:

- `raw.json`: responses, condition assignments, and immutable question/configuration snapshots; no study resume tokens.
- `sessions.csv`: paper, condition, order, app session/origin, pre/post answers/scores, separate `application_score`/`application_correct`/`application_answered`/`application_total` and item answers, familiarity, time, ratings, and comments.
- `summary.json`: by-paper/by-condition descriptives for repeated-question gains and separate application scores, and each participant's Paper2Learn-minus-baseline gain contrast, with missing data preserved. No p-values or fabricated results.

Export baseline metadata/metrics with `backend/.venv/bin/python human_study/baseline.py --export human_study/exports/baseline.json`. Add `--mock` for the default rehearsal folder or `--data-dir` for a custom baseline folder. Baseline export omits conversations, learner backgrounds, and PDFs. Use `backend/export_data.py` for Paper2Learn metrics. Link by condition plus app session ID, not ID alone. Keep raw free text/chats private and honor quotation permission. Feature usage in the study is self-reported, not an automatic interaction trace.

To include Paper2Learn's tool selections in the study export, run from the repository root after the sessions:

```sh
mkdir -p human_study/exports
(cd backend && .venv/bin/python export_data.py ../human_study/exports/paper2learn.json)
python3 human_study/server.py export --output human_study/exports --paper2learn-export human_study/exports/paper2learn.json
```

Use the same `PAPER2LEARN_DATA_DIR` environment setting as the app if it was customized. The backend export runs from `backend/`, as `dev.sh` does, so relative data paths resolve consistently. Add the study's `--data-dir` when needed. The join matches only Paper2Learn-condition records by `app_session_id`; baseline sessions are never enriched from this file. Missing/legacy preferences remain missing. The summary records match counts and export provenance.

Joined CSV fields are `paper2learn_initial_tools`, `paper2learn_final_tools`, `paper2learn_theme`, and `paper2learn_preference_changes`; raw records include `paper2learn_preferences`. Tool lists use the app IDs (`visual`, `quiz`, `equation`, `picture`, `primer`, `linkup`); the survey calls the first two `visuals` and `practice_quiz`. These selections show available tools, not actual usage. The preference-change count includes color edits and is not a detailed interaction log. Keep the self-reported feature-use answers as a separate measure.

## Analysis limits

Correct = 1; incorrect/explicit “I don't know” = 0. Skipped = missing. Primary score and gain require all four pre and four post items answered. Preserve incomplete assessments separately. One answer is 25 percentage points; a pretest of 4/4 has no room for improvement.

The application score is separately out of four and requires all four application items answered. Preserve its partial correct and answered counts; missing application answers do not invalidate a complete repeated-question gain. Do not add application points to the repeated post score or subtract the prequiz from all eight post-learning answers. Application scores have no pretest, so report them as performance after learning, not gain. They provide evidence on unfamiliar scenarios, but do not remove pretest cueing or establish broad transfer. Legacy exports without an application bank keep the application score missing rather than recording zero.

For each participant, report both paper-specific scores and gains. A descriptive contrast is `(post - pre) on Paper2Learn minus (post - pre) on baseline`. The two gains use different papers; equal point scales do not make the tests equally difficult. Display per-paper condition results and the individual data alongside any average.

Report the actual participant count and twice that many paper sessions when complete; the two sessions per person are not independent participants. Paper, prior knowledge, order, testing effects, stochastic outputs, and incomplete counterbalancing limit interpretation. This comparison is exploratory; it cannot establish statistical superiority, general causal effects, delayed retention, or that visuals alone caused an effect. It compares the chosen basic chatbot, not Paper2Agent.

Ratings are custom single items, not a validated composite or SUS score. Report item counts/denominators. Confidence and preference are self-report, distinct from quiz performance. See [SURVEY.md](SURVEY.md) for exact wording. The final report should distinguish the updated CS-only, two-condition pilot from earlier proposed studies and disclose AI assistance in drafting, implementation, and analysis. The [course project page](https://cs329z.stanford.edu/project.html) describes evaluation and reproducibility expectations.

## Free verification

```sh
# Existing backend dependencies are needed for baseline tests.
backend/.venv/bin/python -m unittest discover -s human_study -p 'test_*.py'
node human_study/browser_check.mjs
node human_study/baseline_browser_check.mjs
node human_study/selfserve_browser_check.mjs
node human_study/resume_browser_check.mjs
```

Tests use fake models and temporary data. Browser checks use the existing frontend Playwright dependency. The self-serve browser check simulates preparation and downloads to exercise retries and UI states; rehearse with `./human_study/study.sh --demo` to exercise actual local learning services and result bundles. No paid model calls are needed for automated development verification.

For an integration rehearsal with running mock learning apps, set `STUDY_PAPER2LEARN_SESSION_URL` and `STUDY_BASELINE_SESSION_URL` to fresh mock session URLs when running `browser_check.mjs`. It will open those sessions during the temporary study and confirm both are available; it still uses synthetic quiz responses and a shortened timer. The URLs must match the configured app ports. Omit these variables for the isolated study-runner check.
