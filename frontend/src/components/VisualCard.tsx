import { Visual, visualFrameUrl } from "../api";

type Props = { sessionId: string; visual: Visual };

export default function VisualCard({ sessionId, visual }: Props) {
  return (
    <figure className="visual">
      <figcaption>
        <h2>{visual.title}</h2>
        <p>{visual.caption}</p>
      </figcaption>
      {/* Model-generated code. Never add allow-same-origin: it could then reach the app. */}
      <iframe
        title={visual.title}
        src={visualFrameUrl(sessionId, visual.id)}
        sandbox="allow-scripts"
      />
    </figure>
  );
}
