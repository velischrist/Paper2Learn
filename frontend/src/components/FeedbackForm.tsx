import { FormEvent, useState } from "react";
import { Feedback, sendFeedback, Session } from "../api";

type Rating = "clarity" | "enjoyment";

const SCALES: { name: Rating; question: string; low: string; high: string }[] = [
  { name: "clarity", question: "How clear was this?", low: "Confusing", high: "Very clear" },
  { name: "enjoyment", question: "How enjoyable was this?", low: "Not at all", high: "Very" },
];

type Props = { session: Session; onSessionChange: (session: Session) => void };

export default function FeedbackForm({ session, onSessionChange }: Props) {
  const [feedback, setFeedback] = useState<Feedback>(
    session.feedback ?? { clarity: null, enjoyment: null, comment: "" },
  );
  const [saved, setSaved] = useState(session.feedback !== null);
  const [error, setError] = useState<string | null>(null);

  const change = (update: Partial<Feedback>) => {
    setFeedback({ ...feedback, ...update });
    setSaved(false);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      onSessionChange(await sendFeedback(session.id, feedback));
      setSaved(true);
    } catch (failure) {
      setError((failure as Error).message);
    }
  };

  const empty = !feedback.clarity && !feedback.enjoyment && !feedback.comment.trim();

  return (
    <section className="feedback">
      <h2>How was this? (optional)</h2>
      <form onSubmit={submit}>
        {SCALES.map(({ name, question, low, high }) => (
          <fieldset key={name}>
            <legend>{question}</legend>
            <div className="scale">
              <span className="scale-end">{low}</span>
              {[1, 2, 3, 4, 5].map((value) => (
                <label key={value}>
                  <input
                    type="radio"
                    name={name}
                    checked={feedback[name] === value}
                    onChange={() => change({ [name]: value })}
                  />
                  {value}
                </label>
              ))}
              <span className="scale-end">{high}</span>
            </div>
          </fieldset>
        ))}
        <label htmlFor="feedback-comment">Anything else?</label>
        <textarea
          id="feedback-comment"
          rows={2}
          maxLength={2000}
          value={feedback.comment}
          onChange={(event) => change({ comment: event.target.value })}
        />
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="actions">
          <button type="submit" disabled={empty || saved}>
            Send feedback
          </button>
          {saved && (
            <p className="muted" role="status">
              Thanks, your feedback is saved.
            </p>
          )}
        </div>
      </form>
    </section>
  );
}
