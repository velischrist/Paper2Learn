import { useEffect, useRef } from "react";
import { Guide, Session } from "../api";
import FeedbackForm from "./FeedbackForm";
import Flowchart from "./Flowchart";
import SourceLinks from "./SourceLinks";
import TeacherChat from "./TeacherChat";
import VisualCard from "./VisualCard";

type Props = {
  guide: Guide;
  session: Session;
  onSessionChange: (session: Session) => void;
  onOpenSource: (passageId: string) => void;
};

export default function GuideView({ guide, session, onSessionChange, onOpenSource }: Props) {
  const visualCount = useRef(session.visuals.length);
  const newestFirst = [...session.visuals].reverse();

  // Bring a new visual into view beside the chat. On a phone the chat is below the
  // content, so moving the page would lose the reply; the chat links to it instead.
  useEffect(() => {
    const isNew = session.visuals.length > visualCount.current;
    visualCount.current = session.visuals.length;
    if (isNew && window.matchMedia("(min-width: 861px)").matches) {
      document.getElementById(session.visuals.at(-1)!.id)?.scrollIntoView();
    }
  }, [session.visuals]);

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

        {newestFirst.length > 0 && (
          <section>
            <h2>Visuals</h2>
            {newestFirst.map((visual) => (
              <VisualCard key={visual.id} visual={visual} onOpenSource={onOpenSource} />
            ))}
          </section>
        )}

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
      </main>

      <TeacherChat
        session={session}
        onSessionChange={onSessionChange}
        onOpenSource={onOpenSource}
      />
    </div>
  );
}
