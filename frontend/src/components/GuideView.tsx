import { Guide, Session } from "../api";
import ArgumentFlowchart from "./ArgumentFlowchart";
import SourceLinks from "./SourceLinks";

type Props = {
  guide: Guide;
  session: Session;
  onOpenSource: (passageId: string) => void;
};

export default function GuideView({ guide, session, onOpenSource }: Props) {
  return (
    <div className="workspace">
      <main className="learning">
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
          <ArgumentFlowchart nodes={guide.argument_nodes} edges={guide.argument_edges} />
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
      </main>

      <aside className="teacher" aria-label="Teacher chat">
        <h2>Teacher</h2>
        <p className="muted">Chat with the teacher isn’t available yet.</p>
      </aside>
    </div>
  );
}
