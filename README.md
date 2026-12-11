# Paper2Learn

Upload a research paper and talk it through with an AI teacher. The chat is the main view. Beside it is a learning panel where you can switch between a guide to the paper, the PDF, and what the teacher makes for you: visuals, quizzes, equation breakdowns, big pictures, primers and Linkup puzzles.

![Paper2Learn showing the chat starter on the left and a page-linked guide to Attention Is All You Need on the right](assets/attention-paper-guide.jpg)

## Quick start

You need:

- macOS or Linux (on Windows, use WSL)
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which also installs the right Python
- [Node.js](https://nodejs.org/en/download) 20 or later, with npm; use a supported LTS release
- An [OpenRouter API key](https://openrouter.ai/keys) with a few dollars of credit

Then:

```sh
git clone https://github.com/velischrist/Paper2Learn.git
cd Paper2Learn
cp backend/.env.example backend/.env
```

Open `backend/.env`, paste your key after `OPENROUTER_API_KEY=`, and start the app:

```sh
./dev.sh
```

Wait for **Paper2Learn is ready**, then open **http://localhost:5173**. The launcher waits for the backend before starting the interface and stops if either server fails. Press `Ctrl+C` in the terminal to stop.

**No API key?** Run `./dev.sh --mock` to try the interface with fake content. A banner marks everything as fake, and no model is called. In mock mode, chat messages containing "quiz", "visual", "equation", "picture", "assumes" or "linkup" create fake examples, for tools that are turned on.

## What to try

1. Upload a research paper such as *Attention Is All You Need* as a PDF with selectable text (up to 20 MB and 30 pages). Add your background, such as “CS undergrad” or “math PhD,” so the teacher can tailor the session to you.
2. Click **Walk me through the main idea**. Read the teacher’s reply, then open **Learning tools** and choose **Show me visually** to see the idea illustrated.
3. Open **Learning tools** again and choose **Quiz me**. Answer a question in the **Quizzes** tab, then ask the teacher to explain the answer.
4. Ask your own questions in chat or try the other tools (Equations, Big picture, Primers, and Linkup). Open **Choose tools and color** to enable any tool missing from your menu.

## How it works

```mermaid
flowchart TD
    UI["React chat and learning panel"] <--> API["FastAPI backend"]
    API -->|PDF upload| Guide["Reading guide"]
    API -->|Chat message| Teacher["Teaching agent"]
    Teacher -->|Activity request| Tools["Specialist tools"]
```

- **On upload**, the backend extracts the paper’s text and builds a guide with a summary, glossary, and map of the main argument. It uses your background to suggest learning tools.
- **In chat**, the teaching agent can look up passages before answering. If you ask for a quiz or visual, it sends the paper and a focused request to a specialist through OpenRouter.
- **In the learning panel**, you can use the activity and ask follow-up questions about it. The backend checks and saves each activity with your session. Generated visuals run in an isolated frame in your browser.

## Reproduce the final paper’s results

From the repository root, run the following with Python 3.8 or later. It runs offline using the standard library.

```sh
python3 evals/published/summarize.py
```

| Final paper | Input and calculation | Expected result (Paper2Learn / baseline) |
|---|---|---|
| Table 3, artifact quality | Use the `all` groups in the [64 frozen trial records](evals/published/final-eight.json). Sum the automated passes and average the judge criteria with equal weight. | Quiz structural passes 16/16 and 16/16. Visual render passes 16/16 and 13/16. Overall quiz scores 3.76 / 3.68 and visual scores 3.81 / 3.69. |
| Table 4, generation time and cost | Average seconds per artifact and sum generation charges across the 16 cases per task and system. Judge charges are excluded from these totals. | Quizzes 14.8 / 13.8 seconds and $1.44 / $1.40. Visuals 114.7 / 76.5 seconds and $3.83 / $2.59. |
| Table 5, condition means | Divide the [study score totals](evals/published/human-pilot.csv) by four completed sessions per condition. Gain is the change on the repeated four questions. The fresh questions were given only after learning. | Mean gain 3.25 / 0.50 points. Mean fresh-question score 3.00 / 2.75 out of four. |
| Table 6, experience ratings | Divide each condition’s rating totals by its session count. Each of the four readers tried both systems and gave one final preference. | Mean enjoyment 3.25 / 1.75 out of five. All four preferred Paper2Learn. |

The [four participant exports](human_study/results/) contain the original study observations. The summary script reads the condition totals in `human-pilot.csv`. The command reproduces the condition means reported in Table 5 and the six ratings in Table 6. Individual session rows in Table 5 are reported in the paper.

To try the system without credentials, run `./dev.sh --mock`, upload the [sample PDF](frontend/e2e/sample-paper.pdf), and request a quiz. To run a fresh benchmark, follow the [eight-paper dataset preparation](evals/datasets/pilot/README.md) and [Harbor evaluation instructions](evals/README.md). New model generations require provider access and incur charges. The [study protocol](human_study/README.md) describes the separate human comparison.
