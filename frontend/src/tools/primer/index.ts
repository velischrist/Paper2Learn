import type { ToolEntry } from "../types";
import PrimerCard, { PrimerData } from "./PrimerCard";

const primer: ToolEntry = {
  kind: "primer",
  tabId: "primers",
  tabTitle: "Primers",
  cardLabel: "Primer",
  icon: "M12 6.5C10 5 7 4.5 3.5 5v13c3.5-.5 6.5 0 8.5 1.5 2-1.5 5-2 8.5-1.5V5c-3.5-.5-6.5 0-8.5 1.5zM12 6.5v13",
  pickerLabel: "Choose a primer",
  empty: "No primers yet. Ask the teacher to teach you something the paper assumes you know.",
  suggestion: "Teach me what the paper assumes",
  blurb: "A short textbook chapter on background the paper assumes.",
  describe: (artifact) => (artifact.data as PrimerData).why_you_need_it.text,
  Card: PrimerCard,
};

export default primer;
