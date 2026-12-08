const ICONS: Record<string, string> = {
  Visual: "M3 17l5-6 4 4 3-3 6 7M4 4h16v16H4z",
  Quiz: "M9 9a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1.2-1.5 2.4M12 17.5v.01M4 4h16v16H4z",
};

type Props = {
  kind: string;
  /** An SVG path on a 24×24 grid. Plug-in tools bring their own; see src/tools. */
  icon?: string;
  title: string;
  shown: boolean;
  onOpen: () => void;
};

export default function ArtifactCard({ kind, icon, title, shown, onOpen }: Props) {
  return (
    <button className={shown ? "artifact-card shown" : "artifact-card"} onClick={onOpen}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d={icon ?? ICONS[kind] ?? ICONS.Visual} />
      </svg>
      <span className="artifact-card-text">
        <span className="artifact-card-kind">{kind}</span>
        <span className="artifact-card-title">{title}</span>
      </span>
    </button>
  );
}
