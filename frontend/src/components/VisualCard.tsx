import { Visual } from "../api";
import Flowchart from "./Flowchart";
import SourceLinks from "./SourceLinks";

type Props = { visual: Visual; onOpenSource: (passageId: string) => void };

export default function VisualCard({ visual, onOpenSource }: Props) {
  const { spec } = visual;
  return (
    <figure className="visual" id={visual.id} style={{ marginInline: 0 }}>
      <h3>{visual.title}</h3>
      <figcaption>
        {visual.caption} <SourceLinks ids={visual.source_ids} onOpen={onOpenSource} />
      </figcaption>

      {spec.kind === "diagram" ? (
        <>
          <Flowchart title={visual.title} nodes={spec.nodes} edges={spec.edges} />
          {spec.nodes.some((node) => node.detail) && (
            <ol>
              {spec.nodes.map((node) => (
                <li key={node.id}>
                  <strong>{node.label}.</strong> {node.detail}
                </li>
              ))}
            </ol>
          )}
        </>
      ) : (
        <div className="table-scroll">
          <table className="comparison">
            <thead>
              <tr>
                <td />
                {spec.columns.map((column) => (
                  <th key={column} scope="col">
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {spec.rows.map((row) => (
                <tr key={row.label}>
                  <th scope="row">{row.label}</th>
                  {row.values.map((value, index) => (
                    <td key={index}>{value}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </figure>
  );
}
