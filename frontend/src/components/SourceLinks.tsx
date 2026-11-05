// Passage IDs have the form "p{page}-{n}" (see backend/app/schemas.py).
const pageOf = (passageId: string) => passageId.match(/^p(\d+)-/)?.[1] ?? "?";

type Props = { ids: string[]; onOpen: (passageId: string) => void };

export default function SourceLinks({ ids, onOpen }: Props) {
  return (
    <span className="sources">
      {ids.map((id) => (
        <button
          key={id}
          className="source-link"
          aria-label={`Show source passage on page ${pageOf(id)}`}
          onClick={() => onOpen(id)}
        >
          p. {pageOf(id)}
        </button>
      ))}
    </span>
  );
}
