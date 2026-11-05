import { Guide, Session } from "../api";
import FeedbackForm from "./FeedbackForm";
import Flowchart from "./Flowchart";
import SourceLinks from "./SourceLinks";

type Props = {
  guide: Guide;
  session: Session;
  onSessionChange: (session: Session) => void;
  onOpenSource: (passageId: string) => void;
};

export default function GuideView({ guide, session, onSessionChange, onOpenSource }: Props) {
  return (
    <div className="learning">
      <p className="eyebrow">
        {session.filename} · {session.page_count} pages
      </p>
      <h1>{guide.paper_title}</h1>

      <section>
        <h2>In short</h2>
        {guide.summary.map((point, index) => (
          <p key={index}>
            {point.text} <SourceLinks ids={point.source_ids} onOpen={onOpenSource} />
          </p>
        ))}
      </section>

      <section>
        <h2>How the argument works</h2>
        <Flowchart
          title="Flowchart of the paper's argument"
          nodes={guide.argument_nodes}
          edges={guide.argument_edges}
        />
        <ol className="steps">
          {guide.argument_nodes.map((node) => (
            <li key={node.id}>
              <strong>{node.label}.</strong> {node.detail}{" "}
              <SourceLinks ids={node.source_ids} onOpen={onOpenSource} />
            </li>
          ))}
        </ol>
      </section>

      <section>
        <h2>What you should be able to explain</h2>
        <ul>
          {guide.learning_objectives.map((objective) => (
            <li key={objective}>{objective}</li>
          ))}
        </ul>
      </section>

      <section>
        <h2>Limitations</h2>
        <ul>
          {guide.limitations.map((limitation, index) => (
            <li key={index}>
              {limitation.text}{" "}
              <SourceLinks ids={limitation.source_ids} onOpen={onOpenSource} />
            </li>
          ))}
        </ul>
      </section>

      <FeedbackForm session={session} onSessionChange={onSessionChange} />
    </div>
  );
}
