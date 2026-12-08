import SafeMarkdown from "../../components/SafeMarkdown";
import SourceLinks from "../../components/SourceLinks";
import type { ToolCardProps } from "../types";
import "./primer.css";

export type PrimerData = {
  concept: string;
  why_you_need_it: { text: string; source_ids: string[] };
  sections: { heading: string; body: string }[];
  example_title: string;
  example_steps: string[];
  takeaways: string[];
  in_this_paper: { text: string; source_ids: string[] }[];
  check: { question: string; answer: string }[];
};

/** A short textbook chapter on one concept the paper assumes. */
export default function PrimerCard({ artifact, onOpenSource }: ToolCardProps) {
  const data = artifact.data as PrimerData;

  return (
    <article className="primer">
      <p className="primer-badge">Background, not from this paper</p>

      <p className="primer-why">
        <strong>Why you need it:</strong> <SafeMarkdown text={data.why_you_need_it.text} inline />{" "}
        <SourceLinks ids={data.why_you_need_it.source_ids} onOpen={onOpenSource} />
      </p>

      {data.sections.map((section) => (
        <section key={section.heading}>
          <h3><SafeMarkdown text={section.heading} inline /></h3>
          <SafeMarkdown text={section.body} />
        </section>
      ))}

      <section className="primer-example" aria-label="Worked example">
        <h3>
          Worked example: <SafeMarkdown text={data.example_title} inline />
        </h3>
        <ol>
          {data.example_steps.map((step, index) => (
            <li key={index}><SafeMarkdown text={step} inline /></li>
          ))}
        </ol>
      </section>

      <section>
        <h3>Key takeaways</h3>
        <ul className="primer-takeaways">
          {data.takeaways.map((takeaway, index) => (
            <li key={index}><SafeMarkdown text={takeaway} inline /></li>
          ))}
        </ul>
      </section>

      <section className="primer-paper">
        <h3>How this paper uses it</h3>
        {data.in_this_paper.map((link, index) => (
          <p key={index}>
            <SafeMarkdown text={link.text} inline />{" "}
            <SourceLinks ids={link.source_ids} onOpen={onOpenSource} />
          </p>
        ))}
      </section>

      <section>
        <h3>Check yourself</h3>
        {data.check.map((item, index) => (
          // Native disclosure: works with the keyboard and screen readers as it is.
          <details key={index} className="primer-check">
            <summary><SafeMarkdown text={item.question} inline /></summary>
            <SafeMarkdown text={item.answer} />
          </details>
        ))}
      </section>
    </article>
  );
}
