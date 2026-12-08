import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Guide, MessageContext, PreferencesUpdate, Quiz, Session, updatePreferences } from "../api";
import { applyTheme } from "../themes";
import { CATALOG, isShown, shownTools } from "../tools/catalog";
import { TOOLS, toolFor } from "../tools/registry";
import AppHeader from "./AppHeader";
import ArtifactGroup from "./ArtifactGroup";
import ArtifactPanel, { ArtifactTab } from "./ArtifactPanel";
import CustomizeDialog from "./CustomizeDialog";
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

const NOTICE_MS = 12_000;

// Keep in step with the breakpoint in styles.css.
const DESKTOP = "(min-width: 861px)";
const isDesktop = () => window.matchMedia(DESKTOP).matches;

const artifactIds = (session: Session) =>
  [...session.visuals, ...session.quizzes, ...session.artifacts]
    .sort((a, b) => (a.message_id ?? 0) - (b.message_id ?? 0))
    .map((artifact) => artifact.id);

type Props = {
  guide: Guide;
  session: Session;
  onSessionChange: (session: Session) => void;
  onQuizChange: (quiz: Quiz) => void;
  onHome: () => void;
  studyMode?: boolean;
};

export default function Workspace({
  guide,
  session,
  onSessionChange,
  onQuizChange,
  onHome,
  studyMode = false,
}: Props) {
  const [active, setActive] = useState("guide");
  const [chosenVisual, setChosenVisual] = useState<string>();
  const [chosenQuiz, setChosenQuiz] = useState<string>();
  const [chosenArgument, setChosenArgument] = useState<string>();
  // The shown artifact of each plug-in tool's tab, by kind.
  const [chosenTool, setChosenTool] = useState<Record<string, string | undefined>>({});
  // Scope survives hiding the panel. The chip in chat always makes it explicit.
  const [chatContext, setChatContext] = useState<MessageContext | null>(null);
  // On a desktop this shows the panel beside the chat. On a phone it picks the one view.
  const [panelOpen, setPanelOpen] = useState(isDesktop);
  const [focused, setFocused] = useState(false);
  const [paperTarget, setPaperTarget] = useState<PaperTarget>({ page: 1, jump: 0 });
  const [openSource, setOpenSource] = useState<string | null>(null);
  // Open, with an optional note on why.
  const [customizing, setCustomizing] = useState<{ note?: string } | null>(null);
  const [notice, setNotice] = useState<{ text: string; undo?: () => void } | null>(null);
  const reopen = useRef<HTMLButtonElement>(null);
  const workspace = useRef<HTMLElement>(null);

  // The learner's tools and color (src/tools/catalog.ts, backend/app/personalize.py).
  const { preferences } = session;
  useEffect(() => applyTheme(preferences.theme), [preferences.theme]);
  useEffect(() => () => applyTheme("blue"), []);
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), NOTICE_MS);
    return () => window.clearTimeout(timer);
  }, [notice]);

  const savePreferences = async (update: PreferencesUpdate) => {
    onSessionChange(await updatePreferences(session.id, update));
  };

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

  // Plug-in tools (src/tools): one tab each, newest first, like visuals and quizzes.
  const toolItems = (kind: string) =>
    newestFirst(session.artifacts.filter((artifact) => artifact.kind === kind));
  const shownTool = (kind: string) => chosenTool[kind] ?? toolItems(kind)[0]?.id;

  const selectToolArtifact = (kind: string, id: string | undefined) => {
    setChosenTool((current) => ({ ...current, [kind]: id }));
    const artifact = session.artifacts.find((item) => item.kind === kind && item.id === id);
    setChatContext(artifact ? { kind, id: artifact.id, label: artifact.title } : null);
  };

  const selectArgument = (id: string) => {
    setChosenArgument(id);
    const node = guide.argument_nodes.find((item) => item.id === id);
    setChatContext(node ? { kind: "argument", id: node.id, label: node.label } : null);
  };

  const selectTab = (tab: string) => {
    setActive(tab);
    const tool = TOOLS.find((entry) => entry.tabId === tab);
    if (tab === "visuals") selectVisual(shownVisual);
    else if (tab === "quizzes") selectQuiz(shownQuiz);
    else if (tool) selectToolArtifact(tool.kind, shownTool(tool.kind));
    else if (tab === "guide" && chosenArgument) selectArgument(chosenArgument);
    else setChatContext(null);
  };

  const show = (tab: string) => {
    selectTab(tab);
    setPanelOpen(true);
  };

  // Which tool made an artifact: "visual", "quiz", or a plug-in's kind.
  const artifactTool = (id: string) =>
    session.visuals.some((visual) => visual.id === id)
      ? "visual"
      : session.artifacts.find((item) => item.id === id)?.kind ?? "quiz";

  const showArtifact = (id: string) => {
    const artifact = session.artifacts.find((item) => item.id === id);
    const tool = artifact && toolFor(artifact.kind);
    // Only the learner adds tools: a card from a hidden one asks rather than adding it.
    const kind = artifactTool(id);
    if (!isShown(preferences, kind)) {
      const label = CATALOG.find((entry) => entry.id === kind)?.label ?? "This tool";
      setCustomizing({ note: `${label} is hidden. Tick it to see what you made with it.` });
      return;
    }
    if (session.visuals.some((visual) => visual.id === id)) {
      selectVisual(id);
      setActive("visuals");
    } else if (tool) {
      selectToolArtifact(tool.kind, id);
      setActive(tool.tabId);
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
    document.getElementById(`tab-${current}`)?.focus();
  };

  // Open a new artifact on a desktop. On a phone stay in the chat, so the reply isn't
  // lost; the card in the reply opens the artifact.
  const ids = artifactIds(session);
  const known = useRef(new Set(ids));
  useEffect(() => {
    const added = ids.filter((id) => !known.current.has(id));
    added.forEach((id) => known.current.add(id));
    const shown = added.filter((id) => isShown(preferences, artifactTool(id)));
    if (shown.length > 0 && isDesktop()) showArtifact(shown.at(-1)!);
  }, [ids.join()]);

  const allTabs: ArtifactTab[] = [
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
        <PaperView sessionId={session.id} filename={session.filename} target={paperTarget} studyMode={studyMode} />
      ),
    },
    {
      id: "visuals",
      title: "Visuals",
      closable: true,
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
      closable: true,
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
    ...TOOLS.map((tool) => ({
      id: tool.tabId,
      title: tool.tabTitle,
      closable: true,
      content: (
        <ArtifactGroup
          label={tool.pickerLabel}
          empty={tool.empty}
          items={toolItems(tool.kind).map((artifact) => ({
            id: artifact.id,
            title: artifact.title,
            description: tool.describe?.(artifact),
            content: (
              <tool.Card sessionId={session.id} artifact={artifact} onOpenSource={setOpenSource} />
            ),
          }))}
          selected={shownTool(tool.kind)}
          onSelect={(id) => selectToolArtifact(tool.kind, id)}
        />
      ),
    })),
  ];

  // Guide and Paper always; a learning tool's tab while the learner has that tool.
  const shownTabs = new Set(CATALOG.filter((entry) => isShown(preferences, entry.id)).map((entry) => entry.tabId));
  const tabs = allTabs.filter((tab) => !tab.closable || shownTabs.has(tab.id));
  const current = tabs.some((tab) => tab.id === active) ? active : "guide";

  // Hiding keeps what was made there: the tab comes back as it was.
  const hideTab = async (tabId: string) => {
    const entry = CATALOG.find((item) => item.tabId === tabId);
    if (!entry) return;
    const before = preferences.tools;
    refocusTabs.current = Boolean(document.activeElement?.closest("#artifact-panel [role='tablist']"));
    if (tabId === current) selectTab("guide");
    try {
      await savePreferences({ tools: before.filter((tool) => tool !== entry.id) });
      setNotice({
        text: `${entry.label} hidden. What you made there is kept.`,
        undo: () => {
          setNotice(null);
          savePreferences({ tools: before }).catch((error: Error) => setNotice({ text: error.message }));
        },
      });
    } catch (error) {
      setNotice({ text: (error as Error).message });
    }
  };

  // A hidden tab may have had focus. Once the tab list has updated, give it to the open tab.
  const refocusTabs = useRef(false);
  useEffect(() => {
    if (!refocusTabs.current) return;
    refocusTabs.current = false;
    if (!document.activeElement || document.activeElement === document.body) {
      document.querySelector<HTMLElement>('#artifact-panel [role="tab"][aria-selected="true"]')?.focus();
    }
  }, [preferences.tools.join()]);

  const shownByTab: Record<string, string | undefined> = {
    visuals: shownVisual,
    quizzes: shownQuiz,
    ...Object.fromEntries(TOOLS.map((tool) => [tool.tabId, shownTool(tool.kind)])),
  };
  const shownArtifact = shownByTab[current] ?? null;

  return (
    <GlossaryProvider terms={guide.glossary}>
      <div className="screen">
        <AppHeader mock={session.mock} sessionId={session.id} paperTitle={guide.paper_title} onHome={onHome}>
          <button
            className="icon-button customize-open"
            aria-label="Choose tools and color"
            title="Choose tools and color"
            onClick={() => setCustomizing({})}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M4 7h9M17 7h3M15 5v4M4 17h3M11 17h9M9 15v4" />
            </svg>
          </button>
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
            tools={shownTools(preferences)}
            onCustomize={() => setCustomizing({})}
          />
          <WorkspaceSplitter workspaceRef={workspace} enabled={panelOpen && !focused} />
          <ArtifactPanel
            tabs={tabs}
            active={current}
            onSelect={selectTab}
            onClose={closePanel}
            focused={focused}
            onToggleFocus={() => setFocused((wasFocused) => !wasFocused)}
            onHideTab={hideTab}
            notice={notice && (
              <div className="panel-notice" role="status">
                <span>{notice.text}</span>
                {notice.undo && <button onClick={notice.undo}>Undo</button>}
                <button className="icon-button" aria-label="Dismiss" onClick={() => setNotice(null)}>
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M7 7l10 10M17 7L7 17" />
                  </svg>
                </button>
              </div>
            )}
          />
          <GlossaryPopover terms={guide.glossary} onOpenSource={setOpenSource} />
        </main>

        {customizing && (
          <CustomizeDialog
            preferences={preferences}
            onChange={savePreferences}
            onClose={() => setCustomizing(null)}
            note={customizing.note}
          />
        )}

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
