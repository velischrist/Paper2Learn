# Try Paper2Learn

Thanks for helping us test how people learn from research papers! You'll explore two computer science papers: one with a basic paper chatbot and one with Paper2Learn. Then you'll answer a few questions about what you learned and how the software felt to use. No preparation or CS background is needed.

Allow **45–55 minutes for the study**, plus a few extra minutes for the first-time setup. You can stop at any time.

**Video walkthrough:** [Watch the walkthrough](study-walkthrough.mp4). If the link does not open, open the video next to this guide.

## 1. Get the study files and your code

Ask the person who invited you for:

- The **Paper2Learn ZIP**. Download and unzip it; you do not need GitHub access or Git.
- Your **participant code**, such as `P01`. Use the code assigned to you.
- An **OpenRouter API key** for the study. If you're using your own instead, get one from [OpenRouter](https://openrouter.ai/keys) with credit available; the learning apps make paid AI requests.

Use a laptop or desktop with an internet connection. The steps below are for **macOS**. On Linux, install uv and Node.js using their linked instructions. On Windows, run the project inside **WSL**, with uv and Node.js installed there.

## 2. Install uv and Node.js once

If you already have uv, Node.js 20 or later, and npm working, skip to the version check below. For a new installation, use **Node.js 24 LTS**.

### Install uv

Open **Terminal** (press `Command + Space`, type `Terminal`, and press Enter). Paste this command and press Enter:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

This is the [official uv installer](https://docs.astral.sh/uv/getting-started/installation/). uv handles Python and the project's Python dependencies for you.

### Install Node.js

1. Open the [Node.js download page](https://nodejs.org/en/download).
2. Select **Node.js 24 LTS** and **macOS**.
3. Download the **macOS Installer (.pkg)**, open it, and follow the installation prompts. It includes npm.

### Check the installation

Close and reopen Terminal, then run these commands:

```bash
uv --version
node --version
npm --version
```

Each should print a version number. The launcher also needs `curl`, which is included with macOS.

## 3. Start the study

Open Terminal in the extracted **Paper2Learn** folder. An easy way on a Mac:

1. Type `cd` followed by a space in Terminal.
2. Drag the extracted Paper2Learn folder from Finder into Terminal.
3. Press Enter, then run:

```bash
./human_study/study.sh
```

When prompted, paste your OpenRouter API key and press Enter. **Nothing appears while you type or paste the key; that's normal.** It is saved locally, so you only need to enter it once. You do not need to edit a configuration file.

The script installs the remaining dependencies, downloads both papers, starts the software, and opens your browser. First-time downloads may take several minutes. **Keep Terminal open throughout the study.**

Wait for **Your study is ready**. If the browser doesn't open, visit **http://127.0.0.1:8766** on the same computer. You don't need to upload papers or start the learning apps separately.

## 4. Complete the study

Select your assigned code under **Your code**, read the short introduction, and click **Begin study** after agreeing to take part. You can optionally tell us about your background; this helps tailor the learning experience.

For **each of the two papers**, you'll follow this sequence:

1. **Before learning:** answer four multiple-choice questions. It's fine if the topic is new—choose **I don't know** when needed.
2. **Wait for preparation:** the study loads the correct paper and prepares your learning page. This waiting time is outside the ten-minute learning window.
3. **Click Start learning:** the learning page opens and the **ten-minute countdown** starts. With the basic chatbot, ask questions and read the PDF. With Paper2Learn, you can also use the guide, glossary, and learning tools. Explore in whatever way helps you; you don't have to try every feature. You can change the available tools in Paper2Learn.
4. **When time is up:** the learning page locks and returns you to the questionnaire. Mention any interruptions or problems, then answer the same four questions again, followed by four new questions under **Apply what you learned**.
5. **Give feedback:** provide six ratings about confidence, clarity, ease of finding information, enjoyment, willingness to use the approach again, and fit to your background. Feature-use questions and written comments are optional. Honest criticism is helpful!

During learning, aim to understand the paper's main idea, how it works or was tested, its evidence, and a limitation. Use only the assigned learning app. During the questionnaires, answer on your own with papers, learning tools, and notes closed. Please don't copy assessment questions into a chatbot or look up answers.

**Every quiz question and each of the six ratings needs an answer to continue.** “I don't know” is a valid quiz answer. Background, familiarity, and written feedback are optional. The timer keeps running while you switch tabs, wait for replies, reload, or restart the software.

After both papers, choose which approach you'd use again. **No preference** and **Not sure** are valid choices. You can optionally explain why, then click **Finish study**.

## 5. Send your results

Click **Download results ZIP** and send that file to **the person who invited you**, using your usual messaging or email. Results are **not sent automatically**. You don't need to push anything to GitHub.

Send the results ZIP downloaded from the final page—not the original application ZIP or the entire extracted folder. The results ZIP contains your study answers, feedback, and linked usage metrics; it excludes API keys and chat text. The extracted application folder stores your key and local data, so keep that folder on your computer.

Once the results file has downloaded, return to Terminal and press **Ctrl+C** to stop the software. You can download the results again later if needed.

## If something goes wrong

| What happened | What to do |
| --- | --- |
| `uv`, `node`, or `npm` is not found | Close and reopen Terminal after installing, then repeat the version check. |
| `Permission denied` when starting | Run `chmod +x human_study/study.sh dev.sh`, then run `./human_study/study.sh` again. |
| A port is already in use | Check whether the study is already running in another Terminal window. Use that running study, or stop it with Ctrl+C before restarting. If you can't find it, ask your inviter for help. |
| The key is rejected or there aren't enough credits | Ask the person who supplied the key for help, or check your own OpenRouter key and credit. |
| Only the browser tab was closed | Reopen **http://127.0.0.1:8766** in the same browser. If Terminal is still running the study, you don't need to start it again. |
| The study was stopped in Terminal, or the computer restarted | Run `./human_study/study.sh` again from the **same extracted folder**, and open the study in the **same browser** to resume. The learning timer does not pause or reset. |
| You can't resume, or something else breaks | Keep the folder and browser data, and tell your inviter what happened. Avoid starting over under another participant code. |
| You want to stop early | From a learning page, click **Return to study** first. Then use **Stop study** in the questionnaire and download the partial results ZIP. This ends your run; it isn't a pause button. |

<!-- Recording notes for the team: use ./human_study/study.sh --demo for free rehearsal with
fake AI content and separate data. Real participants should use ./human_study/study.sh.
The demo still contains the actual assessment questions: crop or blur quiz text
and choices in the video. Hide API keys and cut installation/generation waits.
To skip the ten-minute wait in your rehearsal, use Return to study, expand
Need to finish before the timer ends?, and enter Testing the workflow. -->
