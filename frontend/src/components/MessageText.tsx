import SourceLinks from "./SourceLinks";
import SafeMarkdown from "./SafeMarkdown";
import { useTermText } from "./TermText";

// Keep in step with CITATION in backend/app/teacher.py. The capture group makes
// split() return the citations too, at the odd positions.
const CITATION = /\[(p\d+-\d+(?:\s*,\s*p\d+-\d+)*)\]/;

type Props = { text: string; onOpenSource: (passageId: string) => void };

export default function MessageText({ text, onOpenSource }: Props) {
  const termText = useTermText();
  return (
    <SafeMarkdown
      text={text}
      decorateText={(prose) => prose.split(CITATION).map((part, partIndex) =>
        partIndex % 2 === 0 ? (
          termText(part)
        ) : (
          <SourceLinks
            key={partIndex}
            ids={part.split(",").map((id) => id.trim())}
            onOpen={onOpenSource}
          />
        ),
      )}
    />
  );
}
