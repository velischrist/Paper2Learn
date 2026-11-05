// Passage IDs have the form "p{page}-{n}" (see backend/app/schemas.py).
const pageOf = (passageId: string) => passageId.match(/^p(\d+)-/)?.[1] ?? "?";

type Props = { ids: string[]; onOpen: (passageId: string) => void };

export default function SourceLinks({ ids, onOpen }: Props) {
  // One link per page; several identical "p. 6" chips only add noise.
  const onePerPage = ids.filter(
    (id, index) => ids.findIndex((other) => pageOf(other) === pageOf(id)) === index,
  );
  return (
    <span className="sources">
      {onePerPage.map((id) => (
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
