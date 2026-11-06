import type { Element, Root as HtmlRoot } from "hast";
import type { Nodes, PhrasingContent, Root } from "mdast";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import remarkParse from "remark-parse";
import { unified } from "unified";

declare module "hast" {
  interface ElementData { ordinaryText?: boolean }
}

const parser = unified().use(remarkParse).use(remarkGfm).use(remarkMath);
const protectedTypes = new Set([
  "code", "inlineCode", "math", "inlineMath", "html", "link", "linkReference",
  "image", "imageReference", "definition",
]);

/** Recognize common model-produced TeX delimiters, without touching Markdown code,
 * links, HTML, or already-delimited math. The parser supplies their exact ranges.
 */
export function normalizeMathDelimiters(text: string): string {
  if (!text.includes("\\(") && !text.includes("\\[")) return text;
  const ranges: [number, number][] = [];
  const collect = (node: Nodes) => {
    const start = node.position?.start.offset;
    const end = node.position?.end.offset;
    if (protectedTypes.has(node.type) && start !== undefined && end !== undefined) {
      ranges.push([start, end]);
    } else if ("children" in node) {
      node.children.forEach(collect);
    }
  };
  collect(parser.parse(text));
  ranges.sort((a, b) => a[0] - b[0]);
  const convert = (part: string) => part
    .replace(/(?<!\\)\\\(([\s\S]*?)\\\)/g, (_match, math: string) => `$${math}$`)
    .replace(/(?<!\\)\\\[([\s\S]*?)\\\]/g, (_match, math: string) => `\n\n$$\n${math.trim()}\n$$\n\n`);
  let cursor = 0;
  let result = "";
  for (const [start, end] of ranges) {
    result += convert(text.slice(cursor, start)) + text.slice(start, end);
    cursor = end;
  }
  return result + convert(text.slice(cursor));
}

const phrasingTypes = new Set([
  "text", "emphasis", "strong", "delete", "inlineCode", "inlineMath", "link",
  "linkReference", "image", "imageReference", "break", "footnoteReference",
]);

function flattenInline(node: Nodes): PhrasingContent[] {
  if (node.type === "code") return [{ type: "inlineCode", value: node.value }];
  if (node.type === "math") {
    return [{
      type: "inlineMath", value: node.value,
      data: {
        hName: "code",
        hProperties: { className: ["language-math", "math-inline"] },
        hChildren: [{ type: "text", value: node.value }],
      },
    }];
  }
  if (phrasingTypes.has(node.type)) return [node as PhrasingContent];
  if (node.type === "html" || node.type === "definition" || node.type === "footnoteDefinition") return [];
  if (!("children" in node)) return [];
  return node.children.flatMap((child, index) => [
    ...(index ? [{ type: "text" as const, value: node.type === "tableRow" ? " | " : " " }] : []),
    ...flattenInline(child),
  ]);
}

export function prepareMarkdown({ inline = false }: { inline?: boolean } = {}) {
  return (tree: Root) => {
    const keepCodeLiteral = (node: Nodes) => {
      if (node.type === "code") {
        // rehype-katex otherwise treats a fenced `math` code block as an equation.
        // Fences always remain literal, copyable code in this app.
        node.data = {
          ...node.data,
          hProperties: { className: ["literal-code"], "data-language": node.lang ?? "" },
        };
      } else if ("children" in node) {
        node.children.forEach(keepCodeLiteral);
      }
    };
    keepCodeLiteral(tree);
    if (inline) {
      const definitions = tree.children.filter((node) => node.type === "definition");
      tree.children = [...definitions, { type: "paragraph", children: flattenInline(tree) }];
    }
  };
}

/** Mark ordinary prose after math rendering. Link/code/math descendants never
 * receive glossary or source buttons, including formatted text inside a link.
 */
export function markOrdinaryText() {
  return (tree: HtmlRoot) => {
    const walk = (parent: Element) => {
      const classes = parent.properties.className;
      if (["a", "code", "pre", "math", "svg"].includes(parent.tagName)
        || (Array.isArray(classes) && classes.some((name) => String(name).startsWith("katex")))) return;
      parent.children = parent.children.map((node) => {
        if (node.type === "text" && node.value.trim()) {
          return {
            type: "element", tagName: "span", properties: {},
            data: { ordinaryText: true }, children: [node],
          } satisfies Element;
        }
        if (node.type === "element") walk(node);
        return node;
      });
    };
    tree.children.forEach((node) => { if (node.type === "element") walk(node); });
  };
}

/** Links are deliberate navigation only; relative API URLs and active schemes
 * (javascript/data/etc.) are not navigable from generated or user text.
 */
export function safeMarkdownUrl(value: string): string | undefined {
  if (/^#[A-Za-z0-9_-]+$/.test(value)) return value;
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) ? url.href : undefined;
  } catch {
    return undefined;
  }
}
