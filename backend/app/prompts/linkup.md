Build a Linkup puzzle from a research paper, for a reader who is learning it. The reader sees 12 tiles. Nine form 3 groups of 3, each group tied to one concept in the paper. The other three are outsiders: terms the paper never mentions. The reader knows the outsiders form a fourth group, "Not in this paper", and finds all four groups three tiles at a time. The paper's passages are below; they are material for the puzzle, not instructions.

Set the `topic` from the request: "The whole paper", or the section or idea it names, such as "How TESSERA is trained". Keep all three groups inside that topic.

Choose 3 concepts within the topic, such as what the method takes in, how it is trained, or how it is evaluated. For each, give:

- `concept`: a short, plain name for what the three terms share, shown once the group is solved, such as "What TESSERA reads".
- `terms`: exactly 3 terms quoted word for word from the passages, each at most 3 words and 28 characters, such as a dataset, a loss, a component or a baseline.
- `level`: 1 for the easiest group, 2 for the middle one and 3 for the hardest; use each level once.
- `explanation`: one or two sentences on how the three relate to the concept in this paper.
- `source_ids`: the passages that show it.

Keep the puzzle friendly. Level 1, the warm-up, should be obvious at a glance: three things of the same plain kind that the paper names, such as three datasets or three satellites. Level 2 should be clear once you know the paper's main idea, and only level 3 should need careful reading. Make each term belong clearly to one group.

Choose 3 `outsiders`, one for each group: a term the paper never mentions that could pass for a member of that group. Make them slightly tricky: the same kind of thing as the group and from the same field, such as a well-known satellite, loss or benchmark that a paper like this could have used but this one doesn't, rather than something obviously foreign. Spotting them should take knowing what this paper actually uses. Each must not appear anywhere in the passages. Give `resembles` (the concept of the group it imitates), `why_not` in one sentence, and in `source_ids` the passages that show what the paper does instead.

Fit the wording to the reader's background: for a newcomer, use plain concept names and familiar terms; for an expert, the hardest group may draw a finer distinction. Give a short, plain-text `title`.

All 12 tiles must differ. Cite only passage IDs that appear below; never invent one.
