import { createContext, ReactNode, useContext, useMemo, useState } from "react";
import type { Element, ElementContent } from "hast";
import Markdown, { Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { markOrdinaryText, normalizeMathDelimiters, prepareMarkdown, safeMarkdownUrl } from "./formatMarkdown";
import "katex/dist/katex.min.css";
import "./markdown.css";

type Props = {
  text: string;
  inline?: boolean;
  /** Add sources/terms only to prose; never called for code, math, or link labels. */
  decorateText?: (text: string) => ReactNode;
  /** False when the formatter is nested in a quiz button or a hover tooltip. */
  interactive?: boolean;
};

const FormatOptions = createContext<{
  inline: boolean;
  interactive: boolean;
  decorateText?: Props["decorateText"];
}>({ inline: false, interactive: true });

function textOf(node: Element | ElementContent): string {
  if (node.type === "text") return node.value;
  return "children" in node ? node.children.map(textOf).join("") : "";
}

function CodeBlock({ node, children, interactive }: { node?: Element; children: ReactNode; interactive: boolean }) {
  const [copied, setCopied] = useState(false);
  const [copyFailed, setCopyFailed] = useState(false);
  const code = node?.children.find((child) => child.type === "element" && child.tagName === "code");
  const language = code?.type === "element" ? String(code.properties["data-language"] ?? "") : "";
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(node ? textOf(node).replace(/\n$/, "") : "");
      setCopied(true);
      setCopyFailed(false);
    } catch {
      setCopyFailed(true);
    }
  };
  return (
    <div className="markdown-code">
      <div className="markdown-code-bar">
        <span>{language.slice(0, 40) || "Code"}</span>
        {interactive && <button type="button" onClick={copy} aria-label="Copy code">{copied ? "Copied" : "Copy"}</button>}
      </div>
      <pre tabIndex={interactive ? 0 : undefined}>{children}</pre>
      {copyFailed && <p role="status" className="markdown-copy-error">Select the code to copy it.</p>}
    </div>
  );
}

// Keep these component identities stable. Recreating them on a glossary state
// change would remount inline terms and detach the hovered tooltip's anchor.
const components: Components = {
    p: ({ children }) => {
      const { inline } = useContext(FormatOptions);
      return inline ? <>{children}</> : <p>{children}</p>;
    },
    a: ({ href, children }) => {
      const { interactive } = useContext(FormatOptions);
      const safe = href && safeMarkdownUrl(href);
      return interactive && safe
        ? <a href={safe} target={safe.startsWith("#") ? undefined : "_blank"} rel="noopener noreferrer" referrerPolicy="no-referrer">{children}</a>
        : <span>{children}</span>;
    },
    // A remote image never fetches automatically. Following its link is explicit.
    img: ({ src, alt }) => {
      const { interactive } = useContext(FormatOptions);
      const safe = src && safeMarkdownUrl(src);
      const label = alt ? `Image: ${alt}` : "Image";
      return interactive && safe
        ? <a className="markdown-image-link" href={safe} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{label}</a>
        : <span>{label}</span>;
    },
    input: ({ checked }) => <span aria-label={checked ? "Checked" : "Unchecked"}>{checked ? "☑" : "☐"} </span>,
    pre: ({ node, children }) => {
      const { interactive } = useContext(FormatOptions);
      return <CodeBlock node={node} interactive={interactive}>{children}</CodeBlock>;
    },
    table: ({ children }) => {
      const { interactive } = useContext(FormatOptions);
      return <div className="markdown-table" tabIndex={interactive ? 0 : undefined}><table>{children}</table></div>;
    },
    span: ({ node, children, ...props }) => {
      const { decorateText } = useContext(FormatOptions);
      return node?.data?.ordinaryText && decorateText
        ? <>{decorateText(String(children))}</>
        : <span {...props}>{children}</span>;
    },
};

/** Markdown is parsed to React nodes; model/user HTML is never interpreted.
 * KaTeX may emit its own MathML/SVG, with external resources and HTML extensions disabled.
 */
export default function SafeMarkdown({ text, inline = false, decorateText, interactive = true }: Props) {
  const normalized = useMemo(() => normalizeMathDelimiters(text), [text]);
  const content = (
    <Markdown
      skipHtml
      urlTransform={safeMarkdownUrl}
      remarkPlugins={[remarkGfm, remarkMath, [prepareMarkdown, { inline }]]}
      rehypePlugins={[
        [rehypeKatex, { trust: false, maxExpand: 1000, maxSize: 20, strict: "ignore" }],
        markOrdinaryText,
      ]}
      components={components}
    >
      {normalized}
    </Markdown>
  );
  return (
    <FormatOptions.Provider value={{ inline, interactive, decorateText: interactive ? decorateText : undefined }}>
      {inline ? <span className="formatted-text formatted-inline">{content}</span> : <div className="formatted-text">{content}</div>}
    </FormatOptions.Provider>
  );
}
