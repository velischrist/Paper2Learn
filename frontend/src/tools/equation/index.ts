import type { ToolEntry } from "../types";
import EquationCard, { EquationData } from "./EquationCard";

const equation: ToolEntry = {
  kind: "equation",
  tabId: "equations",
  tabTitle: "Equations",
  cardLabel: "Equation",
  icon: "M17 5H7l6 7-6 7h10",
  pickerLabel: "Choose an equation",
  empty: "No equation breakdowns yet. Ask the teacher to break one down.",
  suggestion: "Break down an equation",
  blurb: "One of the paper's equations, broken down part by part.",
  describe: (artifact) => (artifact.data as EquationData).caption,
  Card: EquationCard,
};

export default equation;
