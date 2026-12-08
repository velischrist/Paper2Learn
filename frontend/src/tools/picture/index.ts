import type { ToolEntry } from "../types";
import PictureCard, { PictureData } from "./PictureCard";

const picture: ToolEntry = {
  kind: "picture",
  tabId: "pictures",
  tabTitle: "Big picture",
  cardLabel: "Big picture",
  icon: "M3 5h18v14H3zM3 16l5-5 5 5 2-2 6 6M15.5 9h.01",
  pickerLabel: "Choose a big picture",
  empty: "No big pictures yet. Ask the teacher to paint one.",
  suggestion: "Show the big picture",
  blurb: "The main idea painted as a scene, with a find-the-piece game.",
  describe: (artifact) => (artifact.data as PictureData).caption,
  Card: PictureCard,
};

export default picture;
