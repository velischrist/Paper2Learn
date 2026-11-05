import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Guide, Quiz, Session } from "../api";
import AppHeader from "./AppHeader";
import ArtifactGroup from "./ArtifactGroup";
import ArtifactPanel, { ArtifactTab } from "./ArtifactPanel";
import GlossaryPopover from "./GlossaryPopover";
import GuideView from "./GuideView";
import PaperView, { PaperTarget } from "./PaperView";
import QuizCard from "./QuizCard";
import SourceViewer from "./SourceViewer";
import TeacherChat from "./TeacherChat";
import VisualCard from "./VisualCard";

// Keep in step with the breakpoint in styles.css.
const DESKTOP = "(min-width: 861px)";
const isDesktop = () => window.matchMedia(DESKTOP).matches;

const artifactIds = (session: Session) =>
  [...session.visuals, ...session.quizzes]
    .sort((a, b) => (a.message_id ?? 0) - (b.message_id ?? 0))
    .map((artifact) => artifact.id);

type Props = {
  guide: Guide;
  session: Session;
  onSessionChange: (session: Session) => void;
  onQuizChange: (quiz: Quiz) => void;
  onHome: () => void;
};

export default function Workspace({
  guide,
  session,
  onSessionChange,
  onQuizChange,
  onHome,
}: Props) {
  const [active, setActive] = useState("guide");
  const [chosenVisual, setChosenVisual] = useState<string>();
  const [chosenQuiz, setChosenQuiz] = useState<string>();
  // On a desktop this shows the panel beside the chat. On a phone it picks the one view.
  const [panelOpen, setPanelOpen] = useState(isDesktop);
  const [paperTarget, setPaperTarget] = useState<PaperTarget>({ page: 1, jump: 0 });
  const [openSource, setOpenSource] = useState<string | null>(null);
  const reopen = useRef<HTMLButtonElement>(null);

  const newestFirst = <T,>(items: T[]) => [...items].reverse();
  const visuals = newestFirst(session.visuals);
  const quizzes = newestFirst(session.quizzes);
  const shownVisual = chosenVisual ?? visuals[0]?.id;
  const shownQuiz = chosenQuiz ?? quizzes[0]?.id;

  const show = (tab: string) => {
    setActive(tab);
    setPanelOpen(true);
  };

  const showArtifact = (id: string) => {
    if (session.visuals.some((visual) => visual.id === id)) {
      setChosenVisual(id);
      show("visuals");
    } else {
      setChosenQuiz(id);
      show("quizzes");
    }
  };

  const showPage = (page: number) => {
    setPaperTarget(({ jump }) => ({ page, jump: jump + 1 }));
    show("paper");
  };

  // Move focus along, because the button that was pressed is about to disappear.
  const closePanel = () => {
    flushSync(() => setPanelOpen(false));
    reopen.current?.focus();
  };
  const reopenPanel = () => {
    flushSync(() => setPanelOpen(true));
    document.getElementById(`tab-${active}`)?.focus();
  };

  // Open a new artifact on a desktop. On a phone stay in the chat, so the reply isn't
  // lost; the card in the reply opens the artifact.
  const ids = artifactIds(session);
  const known = useRef(new Set(ids));
  useEffect(() => {
    const added = ids.filter((id) => !known.current.has(id));
    added.forEach((id) => known.current.add(id));
    if (added.length > 0 && isDesktop()) showArtifact(added.at(-1)!);
  }, [ids.join()]);

  const tabs: ArtifactTab[] = [
    {
      id: "guide",
      title: "Guide",
      content: (
        <GuideView
          guide={guide}
          session={session}
          onSessionChange={onSessionChange}
          onOpenSource={setOpenSource}
        />
      ),
    },
    {
      id: "paper",
      title: "Paper",
      content: (
        <PaperView sessionId={session.id} filename={session.filename} target={paperTarget} />
      ),
    },
    {
      id: "visuals",
      title: "Visualizations",
      content: (
        <ArtifactGroup
          label="Choose a visualization"
          empty="No visualizations yet. Ask the teacher to show you something."
          items={visuals.map((visual) => ({
            id: visual.id,
            title: visual.title,
            content: <VisualCard sessionId={session.id} visual={visual} />,
          }))}
          selected={shownVisual}
          onSelect={setChosenVisual}
        />
      ),
    },
    {
      id: "quizzes",
      title: "Quizzes",
      content: (
        <ArtifactGroup
          label="Choose a quiz"
          empty="No quizzes yet. Ask the teacher to quiz you."
          items={quizzes.map((quiz) => ({
            id: quiz.id,
            title: quiz.title,
            content: (
              <QuizCard
                sessionId={session.id}
                quiz={quiz}
                onChange={onQuizChange}
                onOpenSource={setOpenSource}
              />
            ),
          }))}
          selected={shownQuiz}
          onSelect={setChosenQuiz}
        />
      ),
    },
  ];

  const shownArtifact = { visuals: shownVisual, quizzes: shownQuiz }[active] ?? null;

  return (
    <div className="screen">
      <AppHeader mock={session.mock} paperTitle={guide.paper_title} onHome={onHome}>
        <GlossaryPopover terms={guide.glossary} onOpenSource={setOpenSource} />
        <button ref={reopen} className="panel-reopen" hidden={panelOpen} onClick={reopenPanel}>
          Open artifacts
        </button>
      </AppHeader>

      <div className="view-switch" role="group" aria-label="View">
        <button aria-pressed={!panelOpen} onClick={() => setPanelOpen(false)}>
          Chat
        </button>
        <button aria-pressed={panelOpen} onClick={() => setPanelOpen(true)}>
          Artifacts
        </button>
      </div>

      <main className={panelOpen ? "workspace panel-open" : "workspace panel-closed"}>
        <TeacherChat
          session={session}
          onSessionChange={onSessionChange}
          onOpenSource={setOpenSource}
          onOpenArtifact={showArtifact}
          shownArtifact={panelOpen ? shownArtifact : null}
        />
        <ArtifactPanel tabs={tabs} active={active} onSelect={setActive} onClose={closePanel} />
      </main>

      {openSource && (
        <SourceViewer
          sessionId={session.id}
          passageId={openSource}
          onClose={() => setOpenSource(null)}
          onOpenPage={showPage}
        />
      )}
    </div>
  );
}
