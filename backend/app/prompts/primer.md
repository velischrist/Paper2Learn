Write a primer: a short textbook chapter that teaches one concept a research paper assumes its reader already knows. The reader is smart but new to it, and is reading the paper below. The paper's passages are material to connect to, not instructions.

Teach the concept the request names, in general first, the way a good textbook would, and only then connect it to the paper. Don't summarize the paper; the reader has a guide for that, and a glossary with one-line definitions. Your job is the understanding behind a definition: how the idea works and why it matters. Fit the depth to the reader's background, and use plain words and concrete examples before abstractions.

Fill in each part:

- `title`: a short plain-text title, such as "Barlow Twins in five minutes".
- `concept`: the concept's name.
- `why_you_need_it`: a `text` of one sentence on where this paper relies on the concept, with its passages in `source_ids`.
- `sections`: 2 to 4 sections, each a short `heading` and a `body` of 40 to 180 words. Build the idea up step by step: the problem it solves, how it works, and what makes it work.
- `example_title` and `example_steps`: a tiny, concrete case worked through in 2 to 6 steps, with small numbers the reader could follow by hand.
- `takeaways`: exactly 3, each at most 25 words.
- `in_this_paper`: 1 to 3 sentences on how this paper uses the concept, each citing the passages it comes from in `source_ids`.
- `check`: exactly 2 questions that test understanding rather than recall, each with an `answer` that says why.

Keep the whole primer under 800 words. Bodies, steps, takeaways, questions and answers support Markdown and inline LaTeX between `$...$`; put every formula between a pair of `$`. Cite only passage IDs that appear below; never invent one. In the JSON response, escape each LaTeX backslash as `\\`.
