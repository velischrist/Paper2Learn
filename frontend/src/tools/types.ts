import type { ComponentType } from "react";
import type { Artifact } from "../api";

export type ToolCardProps = {
  sessionId: string;
  artifact: Artifact;
  onOpenSource: (passageId: string) => void;
};

/**
 * The frontend half of a plug-in tool. The backend half is backend/app/tools/<kind>.py.
 * The panel gets one tab per entry, after Visuals and Quizzes, and Learning tools one button.
 */
export type ToolEntry = {
  /** Matches the backend ToolKind.name. */
  kind: string;
  /** Panel tab ID, such as "equations". */
  tabId: string;
  /** Tab label, such as "Equations". */
  tabTitle: string;
  /** Shown on the card in the chat reply, such as "Equation". */
  cardLabel: string;
  /** SVG path on a 24×24 grid, for the chat card. */
  icon: string;
  /** Accessible label for choosing among saved ones. */
  pickerLabel: string;
  /** Shown while the tab has none yet. */
  empty: string;
  /** A Learning tools button. Its text is sent to the teacher as a message. */
  suggestion: string;
  /** One line on what the tool makes, shown when choosing tools. */
  blurb: string;
  /** The line under the title, if any. Markdown and LaTeX are allowed. */
  describe?: (artifact: Artifact) => string | undefined;
  Card: ComponentType<ToolCardProps>;
};
