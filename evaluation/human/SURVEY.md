# Human pilot questionnaire

Custom brief feedback for a small pilot, not a validated scale. Each participant studies one paper with a basic paper chatbot and the other with Paper2Learn. Both papers are in computer science. In the v6 instrument, every quiz item, the six post-learning software ratings, and the final approach preference require a response. Background, familiarity, introductory confidence, feature questions, and written comments remain optional. Participants may stop at any time; partial results remain exportable. Consent is required to begin; quotation permission is a separate optional choice.

The consent notice describes both learning approaches and states: “We do not record audio or video.” Both chatbots send the paper, chat messages, and any learner background supplied there to OpenRouter and its model providers. The study questionnaire itself does not use a model.

## Before the first paper

- “Which area best describes your background?” Computer science / AI, No technical background, Another background, or Prefer not to answer. No name or email.
- “Computer science / AI experience”: None, Introductory exposure, Coursework or regular use, Advanced study or work, or Prefer not to answer.
- “How often do you use AI tools to learn?” Never, Occasionally, Weekly, Daily or almost daily, or Prefer not to answer.
- Optional permission to use deidentified quotations in the course report or presentation.

## Before each paper

1. “How familiar are you with this paper's topic?” 0 Not at all; 1 Heard of it; 2 Know some basics; 3 Fairly familiar; 4 Very familiar.
2. “Have you read this paper before?” No / Yes / Not sure.
3. “How confident are you that you can explain this paper's main idea?” 1 Not at all confident; 2 Slightly confident; 3 Moderately confident; 4 Very confident; 5 Extremely confident.

Then four held-out multiple-choice questions from [study.json](study.json), each with four choices plus “I don't know.” Every question requires an answer before continuing. These four questions are repeated after learning. Four additional application questions are withheld until after the repeated postquiz is submitted; they are not in the prequiz. Answers and scores remain hidden during the study.

## After each paper

For self-serve sessions, Start learning starts the timer and opens the learning page together. The page shows a countdown and locks at ten minutes, including after reload; the participant returns automatically to an optional interruption note and the postquiz. Preparation time is excluded.

With learning tools, the paper, and notes closed, answer the same four questions as before. Submit those answers, then complete a separate **Apply what you learned** page with four new multiple-choice scenarios. The new questions require applying ideas to unfamiliar situations and interpreting research evidence. They use four choices plus “I don't know,” with an answer required for every question. Both learning approaches use the identical assessment for a given paper.

The repeated-question change is scored out of four; the application score is separately scored out of four and has no pretest. New application questions do not eliminate the influence of having seen the prequiz. The complete study now has 24 quiz responses per participant: (4 pre + 4 repeated post + 4 new application) × 2 papers. Allow about 45–55 minutes overall.

Then answer the same six feedback questions for either learning approach. The interface names the approach just used. The intro is written as a friendly request for feedback from people we know; there is no need to read a formal script aloud.

| Question | Scale |
| --- | --- |
| How confident are you that you can explain this paper's main idea? | 1 Not at all confident; 2 Slightly confident; 3 Moderately confident; 4 Very confident; 5 Extremely confident |
| How clear was the learning material? | 1 Very unclear; 2 Somewhat unclear; 3 Neither clear nor unclear; 4 Somewhat clear; 5 Very clear |
| How easy was it to find the information you needed? | 1 Very difficult; 2 Somewhat difficult; 3 Neither difficult nor easy; 4 Somewhat easy; 5 Very easy |
| How enjoyable was this experience? | 1 Not at all enjoyable; 2 Slightly enjoyable; 3 Moderately enjoyable; 4 Very enjoyable; 5 Extremely enjoyable |
| How likely are you to use this learning approach for another unfamiliar paper? | 1 Very unlikely; 2 Somewhat unlikely; 3 Neither likely nor unlikely; 4 Somewhat likely; 5 Very likely |
| How well did this learning approach match your background? | 1 Not at all well; 2 Slightly well; 3 Moderately well; 4 Very well; 5 Extremely well |

The interface labels all intermediate choices. All six ratings require a 1–5 answer before continuing; none is selected by default. Stopped or older runs may still contain missing ratings, which are not treated as neutral or zero.

- “Which features did you use?” For the paper chatbot: Conversation with the chatbot, Original paper / PDF. For Paper2Learn: Paper guide, Conversation with the chatbot, Glossary, Visualizations, Practice quizzes, Equations, Big picture, Primers, Linkup, Original paper / PDF. Select any or none; a tool can be available without being used.
- “Which feature helped you most?” A used feature or “None / not sure.” This is perceived usefulness, not evidence of a feature's causal learning contribution.
- “Was anything confusing or possibly incorrect? Give an example.” Optional free text; reported errors need source checking.
- “What would you change about this learning approach?” Optional free text, with identical wording for both approaches.

## After both papers

- “Which approach would you choose for another unfamiliar paper?” Paper2Learn / Paper chatbot / No preference / Not sure. Required.
- “Why? What worked differently across the two approaches?” Optional free text.
- “What one change would most improve either learning approach?” Optional free text.

The preference choice is required; both written comments are optional. Preference is self-reported and can depend on the different papers as well as the learning approach. A pilot of four or six participants is too small for reliable subgroup or causal claims.

## Facilitator observations

Record interruptions and an explanation for ending learning early. Note concrete errors, waiting, navigation trouble, help provided, and recovery. Separate observed behavior from inferred feelings. Honor the quotation preference before using a comment in a presentation.

Leave personalization enabled and let people change their tools. Join the Paper2Learn export to the study export by the linked app session ID to record initial/final available tools, final theme, and preference-change count. These describe availability/preferences, not which tools a person actually used; the count includes both tool and color edits. The survey collects perceived usage and usefulness separately.

The app's existing clarity/enjoyment feedback form is separate. Use this instrument for the study rather than asking participants to complete duplicate forms.
