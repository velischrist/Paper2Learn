import type { ToolEntry } from "../types";
import LinkupCard, { LinkupData } from "./LinkupCard";

const linkup: ToolEntry = {
  kind: "linkup",
  tabId: "linkup",
  tabTitle: "Linkup",
  cardLabel: "Linkup",
  icon: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6zM10 7h4M7 10v4",
  pickerLabel: "Choose a puzzle",
  empty: "No puzzles yet. Ask the teacher for a game of Linkup.",
  suggestion: "Play Linkup",
  blurb: "A word-grouping puzzle on the paper's ideas.",
  describe: (artifact) => `Topic: ${(artifact.data as LinkupData).topic}`,
  Card: LinkupCard,
};

export default linkup;
