# Project goals

Paper2Learn turns research papers into interactive explanations. Build tools that generate those explanations reliably and efficiently. Evaluate how well readers unfamiliar with a paper understand it and how much they enjoy learning from it.

## Working on the app

- Keep chat as the main interface. Ground answers in the uploaded paper. The teacher delegates activities to specialist tools, and learners can explore the results beside the conversation. Learners control which tools are enabled.
- Treat generated visual code as untrusted. Preserve the sandbox and network restrictions when changing how visuals are rendered.
- Keep OpenRouter credentials in the backend. Route every paid call, including retries and evaluation calls, through the shared budget ledger. Preserve recorded spending and outstanding reservations across restarts.
- Keep automated development tests free of paid calls. Use `./dev.sh --mock` to exercise the app locally.

## Working on evaluations

- Keep the app runnable independently of the optional study. The [automated benchmark](evals/README.md) checks generated quizzes and visuals. The [human study](human_study/README.md) measures reader understanding and enjoyment.
- Preserve collected participant responses and frozen benchmark results. Use separate outputs for new runs so published findings can still be reproduced.

Treat design choices beyond these established decisions as open.
