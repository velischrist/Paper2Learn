import { clockText } from "../useStudyAccess";

export default function StudyTimer({ remaining, returnUrl }: { remaining: number; returnUrl: string | null }) {
  return <div className="study-timer-bar" aria-label="Study learning timer">
    <span>Learning time remaining <strong role="timer">{clockText(remaining)}</strong></span>
    {returnUrl && <a href={returnUrl}>Return to study / finish early</a>}
  </div>;
}
