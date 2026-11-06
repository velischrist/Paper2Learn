import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Guide, MessageContext, Quiz, Session } from "../api";
import AppHeader from "./AppHeader";
import ArtifactGroup from "./ArtifactGroup";
import ArtifactPanel, { ArtifactTab } from "./ArtifactPanel";
import { GlossaryProvider } from "./GlossaryContext";
import GlossaryPopover from "./GlossaryPopover";
import GuideView from "./GuideView";
import PaperView, { PaperTarget } from "./PaperView";
import QuizCard from "./QuizCard";
import SourceViewer from "./SourceViewer";
import TeacherChat from "./TeacherChat";
import VisualCard from "./VisualCard";
import VisualSwitcher from "./VisualSwitcher";
import WorkspaceSplitter from "./WorkspaceSplitter";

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
  const [chosenArgument, setChosenArgument] = useState<string>();
  // Scope survives hiding the panel. The chip in chat always makes it explicit.
  const [chatContext, setChatContext] = useState<MessageContext | null>(null);
  // On a desktop this shows the panel beside the chat. On a phone it picks the one view.
  const [panelOpen, setPanelOpen] = useState(isDesktop);
  const [focused, setFocused] = useState(false);
  const [paperTarget, setPaperTarget] = useState<PaperTarget>({ page: 1, jump: 0 });
  const [openSource, setOpenSource] = useState<string | null>(null);
  const reopen = useRef<HTMLButtonElement>(null);
  const workspace = useRef<HTMLElement>(null);

  const newestFirst = <T,>(items: T[]) => [...items].reverse();
  const visuals = newestFirst(session.visuals);
  const quizzes = newestFirst(session.quizzes);
  const shownVisual = chosenVisual ?? visuals[0]?.id;
  const shownQuiz = chosenQuiz ?? quizzes[0]?.id;

  const selectVisual = (id: string | undefined) => {
    setChosenVisual(id);
    const visual = session.visuals.find((item) => item.id === id);
    setChatContext(visual ? { kind: "visual", id: visual.id, label: visual.title } : null);
  };

  const selectQuiz = (id: string | undefined) => {
    setChosenQuiz(id);
    const quiz = session.quizzes.find((item) => item.id === id);
    setChatContext(quiz ? { kind: "quiz", id: quiz.id, label: quiz.title } : null);
  };

  const selectArgument = (id: string) => {
    setChosenArgument(id);
    const node = guide.argument_nodes.find((item) => item.id === id);
    setChatContext(node ? { kind: "argument", id: node.id, label: node.label } : null);
  };

  const selectTab = (tab: string) => {
    setActive(tab);
    if (tab === "visuals") selectVisual(shownVisual);
    else if (tab === "quizzes") selectQuiz(shownQuiz);
    else if (tab === "guide" && chosenArgument) selectArgument(chosenArgument);
    else setChatContext(null);
  };

  const show = (tab: string) => {
    selectTab(tab);
    setPanelOpen(true);
  };

  const showArtifact = (id: string) => {
    if (session.visuals.some((visual) => visual.id === id)) {
      selectVisual(id);
      setActive("visuals");
    } else {
      selectQuiz(id);
      setActive("quizzes");
    }
    setPanelOpen(true);
  };

  const showPage = (page: number) => {
    setPaperTarget(({ jump }) => ({ page, jump: jump + 1 }));
    show("paper");
  };

  // Move focus along, because the button that was pressed is about to disappear.
  const closePanel = () => {
    flushSync(() => {
      setPanelOpen(false);
      setFocused(false);
    });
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
          onSelectArgument={selectArgument}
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
      title: "Visuals",
      content: (
        <ArtifactGroup
          label="Choose a visualization"
          empty="No visualizations yet. Ask the teacher to show you something."
          items={visuals.map((visual) => ({
            id: visual.id,
            title: visual.title,
            description: visual.caption,
            content: <VisualCard sessionId={session.id} visual={visual} />,
          }))}
          selected={shownVisual}
          onSelect={selectVisual}
          renderNavigation={(current) => (
            <VisualSwitcher
              items={visuals.map((visual) => ({ id: visual.id, title: visual.title, description: visual.caption }))}
              selected={current.id}
              onSelect={selectVisual}
              enabled={active === "visuals" && panelOpen}
            />
          )}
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
          onSelect={selectQuiz}
        />
      ),
    },
  ];

  const shownArtifact = { visuals: shownVisual, quizzes: shownQuiz }[active] ?? null;

  return (
    <GlossaryProvider terms={guide.glossary}>
      <div className="screen">
        <AppHeader mock={session.mock} sessionId={session.id} paperTitle={guide.paper_title} onHome={onHome}>
          <button ref={reopen} className="panel-reopen" hidden={panelOpen} onClick={reopenPanel}>
            Open learning panel
          </button>
        </AppHeader>

        <div className="view-switch" role="group" aria-label="View">
          <button
            aria-pressed={!panelOpen}
            onClick={() => {
              setPanelOpen(false);
              setFocused(false);
            }}
          >
            Chat
          </button>
          <button aria-pressed={panelOpen} onClick={() => setPanelOpen(true)}>
            Learning panel
          </button>
        </div>

        <main
          ref={workspace}
          className={`workspace ${panelOpen ? "panel-open" : "panel-closed"}${focused ? " artifact-focused" : ""}`}
        >
          <TeacherChat
            session={session}
            onSessionChange={onSessionChange}
            onOpenSource={setOpenSource}
            onOpenArtifact={showArtifact}
            shownArtifact={panelOpen ? shownArtifact : null}
            context={chatContext}
            onClearContext={() => setChatContext(null)}
          />
          <WorkspaceSplitter workspaceRef={workspace} enabled={panelOpen && !focused} />
          <ArtifactPanel
            tabs={tabs}
            active={active}
            onSelect={selectTab}
            onClose={closePanel}
            focused={focused}
            onToggleFocus={() => setFocused((current) => !current)}
          />
          <GlossaryPopover terms={guide.glossary} onOpenSource={setOpenSource} />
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
    </GlossaryProvider>
  );
}
