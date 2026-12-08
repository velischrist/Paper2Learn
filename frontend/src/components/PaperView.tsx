import { paperUrl } from "../api";

export type PaperTarget = { page: number; jump: number };

type Props = { sessionId: string; filename: string; target: PaperTarget; studyMode?: boolean };

export default function PaperView({ sessionId, filename, target, studyMode = false }: Props) {
  const url = `${paperUrl(sessionId)}#page=${target.page}${studyMode ? "&toolbar=0" : ""}`;
  return (
    <div className="paper">
      <div className="paper-bar">
        <span>{filename}</span>
        {/* Most phone browsers can't show a PDF inside a page. */}
        {!studyMode && <a href={url} target="_blank" rel="noreferrer">
          Open in new tab
        </a>}
      </div>
      {/* Viewers ignore a changed #page, so each jump loads a fresh frame. */}
      <iframe key={target.jump} title={`PDF of ${filename}`} src={url} />
    </div>
  );
}
