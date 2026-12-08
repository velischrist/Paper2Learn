import type { Preferences } from "../api";
import { TOOLS } from "./registry";

/** Every learning tool, built in or plug-in, in tab order. */
export type CatalogEntry = {
  /** As the backend names it: "visual", "quiz", or a plug-in's kind. */
  id: string;
  tabId: string;
  label: string;
  /** Sent to the teacher when the learner picks this tool. */
  suggestion: string;
  blurb: string;
};

export const CATALOG: CatalogEntry[] = [
  {
    id: "visual",
    tabId: "visuals",
    label: "Visuals",
    suggestion: "Show me visually",
    blurb: "An interactive diagram or chart of one idea.",
  },
  {
    id: "quiz",
    tabId: "quizzes",
    label: "Quizzes",
    suggestion: "Quiz me",
    blurb: "Three questions that check your understanding.",
  },
  ...TOOLS.map((tool) => ({
    id: tool.kind,
    tabId: tool.tabId,
    label: tool.tabTitle,
    suggestion: tool.suggestion,
    blurb: tool.blurb,
  })),
];

// The tools picked for each learner (TOOL_IDS in backend/app/schemas.py). A plug-in
// that personalizing doesn't know yet is always shown.
const PERSONALIZED = new Set(["visual", "quiz", "equation", "picture", "primer", "linkup"]);

export const isShown = (preferences: Preferences, id: string) =>
  !PERSONALIZED.has(id) || preferences.tools.includes(id);

/** Shown tools, best fit first. */
export function shownTools(preferences: Preferences): CatalogEntry[] {
  const rank = (entry: CatalogEntry) => {
    const index = preferences.tools.indexOf(entry.id);
    return index === -1 ? preferences.tools.length + CATALOG.indexOf(entry) : index;
  };
  return CATALOG.filter((entry) => isShown(preferences, entry.id)).sort((a, b) => rank(a) - rank(b));
}

export const catalogEntry = (id: string) => CATALOG.find((entry) => entry.id === id);
