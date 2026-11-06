import { useState } from "react";
import { answerQuiz, Quiz, QuizQuestion } from "../api";
import SafeMarkdown from "./SafeMarkdown";
import SourceLinks from "./SourceLinks";

type Props = {
  sessionId: string;
  quiz: Quiz;
  onChange: (quiz: Quiz) => void;
  onOpenSource: (passageId: string) => void;
};

function optionClass(question: QuizQuestion, index: number) {
  if (question.correct_option === index) return "quiz-option right";
  const tried = question.attempts.some((attempt) => attempt.selected === index);
  return tried ? "quiz-option wrong" : "quiz-option";
}

function Feedback({ question }: { question: QuizQuestion }) {
  const last = question.attempts.at(-1);
  if (!last) return null;
  if (!question.finished) return <p className="quiz-feedback">Not quite. Try once more.</p>;
  return (
    <p className="quiz-feedback">
      <strong>{last.correct ? "Correct." : "Not this time."}</strong>{" "}
      <SafeMarkdown text={question.explanation ?? ""} inline />
    </p>
  );
}

export default function QuizCard({ sessionId, quiz, onChange, onOpenSource }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const answer = async (question: QuizQuestion, selected: number) => {
    setBusy(true);
    setError(null);
    // Derived from the question's state, so resending after a lost response is harmless.
    const requestId = `${quiz.id}:${question.id}:${question.attempts.length}:${selected}`;
    try {
      onChange(await answerQuiz(sessionId, quiz.id, question.id, selected, requestId));
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const firstTry = quiz.questions.filter((q) => q.attempts[0]?.correct).length;

  return (
    <section className="quiz" aria-label={quiz.title}>
      {quiz.questions.map((question, number) => (
        <div className="quiz-question" key={question.id}>
          <p className="quiz-prompt">
            {number + 1}. <SafeMarkdown text={question.prompt} inline />
          </p>
          {question.options.map((option, index) => (
            <button
              key={index}
              className={optionClass(question, index)}
              disabled={
                busy ||
                question.finished ||
                question.attempts.some((attempt) => attempt.selected === index)
              }
              onClick={() => answer(question, index)}
            >
              <SafeMarkdown text={option} inline interactive={false} />
            </button>
          ))}
          <div className="quiz-result" aria-live="polite" aria-atomic="true">
            <Feedback key={question.attempts.length} question={question} />
          </div>
          {question.finished && (
            <SourceLinks ids={question.source_ids} onOpen={onOpenSource} />
          )}
        </div>
      ))}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {quiz.questions.every((question) => question.finished) && (
        <p className="quiz-score">
          {firstTry} of {quiz.questions.length} right on the first try.
        </p>
      )}
    </section>
  );
}
