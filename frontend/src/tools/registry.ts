import equation from "./equation";
import linkup from "./linkup";
import picture from "./picture";
import primer from "./primer";
import type { ToolEntry } from "./types";

/**
 * Plug-in tools, in tab order after Visuals and Quizzes. To add one, write its folder
 * here (like ./equation) and list it below; backend/app/tools/__init__.py has the rest.
 */
export const TOOLS: ToolEntry[] = [equation, picture, primer, linkup];

export const toolFor = (kind: string) => TOOLS.find((tool) => tool.kind === kind);
