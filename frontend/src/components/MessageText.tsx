import SourceLinks from "./SourceLinks";

// Keep in step with CITATION in backend/app/teacher.py. The capture group makes
// split() return the citations too, at the odd positions.
const CITATION = /\[(p\d+-\d+(?:\s*,\s*p\d+-\d+)*)\]/;

type Props = { text: string; onOpenSource: (passageId: string) => void };

export default function MessageText({ text, onOpenSource }: Props) {
  return (
    <>
      {text.split(/\n+/).map((paragraph, index) => (
        <p key={index}>
          {paragraph.split(CITATION).map((part, partIndex) =>
            partIndex % 2 === 0 ? (
              part
            ) : (
              <SourceLinks
                key={partIndex}
                ids={part.split(",").map((id) => id.trim())}
                onOpen={onOpenSource}
              />
            ),
          )}
        </p>
      ))}
    </>
  );
}
