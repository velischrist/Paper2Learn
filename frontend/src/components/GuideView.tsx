import { useId, useState } from "react";
import { Guide, Session } from "../api";
import FeedbackForm from "./FeedbackForm";
import Flowchart from "./Flowchart";
import SafeMarkdown from "./SafeMarkdown";
import SourceLinks from "./SourceLinks";
import { useTermText } from "./TermText";
import { useArgumentPopover } from "./useArgumentPopover";
import "./argument-explorer.css";

type Props = {
  guide: Guide;
  session: Session;
  onSessionChange: (session: Session) => void;
  onOpenSource: (passageId: string) => void;
  onSelectArgument: (id: string) => void;
};

export default function GuideView({
  guide, session, onSessionChange, onOpenSource, onSelectArgument,
}: Props) {
  const [selectedNode, setSelectedNode] = useState<string>();
  const { explorerRef, cardRef, activeId, open, close } = useArgumentPopover();
  const selected = guide.argument_nodes.find((node) => node.id === activeId);
  const selectedNumber = guide.argument_nodes.findIndex((node) => node.id === activeId) + 1;
  const detailId = `argument-detail-${useId()}`;
  const termText = useTermText();

  return (
    <div className="learning">
      <p className="eyebrow">
        {session.filename} · {session.page_count} pages
      </p>
      <h1>{guide.paper_title}</h1>

      <section className="guide-summary">
        <h2>In short</h2>
        {guide.summary.map((point, index) => (
          <p key={index}>
            <SafeMarkdown text={point.text} inline decorateText={termText} />{" "}
            <SourceLinks ids={point.source_ids} onOpen={onOpenSource} />
          </p>
        ))}
      </section>

      <section className="guide-argument">
        <div className="section-heading">
          <h2>How the argument works</h2>
          <p className="hint">Choose a step to explore it.</p>
        </div>
        <div ref={explorerRef} className="argument-explorer">
          <Flowchart
            title="Flowchart of the paper's argument"
            nodes={guide.argument_nodes}
            edges={guide.argument_edges}
            selected={selectedNode}
            expanded={activeId ?? undefined}
            detailId={detailId}
            onSelect={(id, anchor) => {
              setSelectedNode(id);
              onSelectArgument(id);
              open(id, anchor);
            }}
          />
          {selected && (
            <section
              key={selected.id}
              ref={cardRef}
              id={detailId}
              className="argument-detail argument-popover"
              aria-label="Selected argument step"
              aria-live="polite"
              aria-atomic="true"
              tabIndex={-1}
            >
              <div className="argument-popover-heading">
                <p className="eyebrow">Step {selectedNumber} of {guide.argument_nodes.length}</p>
                <button
                  type="button"
                  className="icon-button"
                  aria-label="Close step explanation"
                  onClick={() => close()}
                >
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M6 6l12 12M18 6L6 18" />
                  </svg>
                </button>
              </div>
              <div className="argument-popover-content">
                <h3><SafeMarkdown text={selected.label} inline /></h3>
                <p>
                  <SafeMarkdown text={selected.detail} inline decorateText={termText} />{" "}
                  <SourceLinks ids={selected.source_ids} onOpen={onOpenSource} />
                </p>
              </div>
            </section>
          )}
        </div>
      </section>

      <div className="guide-extras">
        <details className="guide-disclosure">
          <summary>Learning goals <span>{guide.learning_objectives.length}</span></summary>
          <div className="disclosure-body">
            <p className="muted">By the end, you should be able to explain:</p>
            <ul>
              {guide.learning_objectives.map((objective) => (
                <li key={objective}>
                  <SafeMarkdown text={objective} inline decorateText={termText} />
                </li>
              ))}
            </ul>
          </div>
        </details>

        <details className="guide-disclosure">
          <summary>Limitations <span>{guide.limitations.length}</span></summary>
          <div className="disclosure-body">
            <ul>
              {guide.limitations.map((limitation, index) => (
                <li key={index}>
                  <SafeMarkdown text={limitation.text} inline decorateText={termText} />{" "}
                  <SourceLinks ids={limitation.source_ids} onOpen={onOpenSource} />
                </li>
              ))}
            </ul>
          </div>
        </details>

        <details className="guide-disclosure">
          <summary>Share feedback <span>Optional</span></summary>
          <div className="disclosure-body">
            <FeedbackForm session={session} onSessionChange={onSessionChange} />
          </div>
        </details>
      </div>
    </div>
  );
}
