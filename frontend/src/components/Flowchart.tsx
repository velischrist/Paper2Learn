import { ArgumentEdge } from "../api";

type FlowNode = { id: string; label: string };

const NODE_W = 190;
const NODE_H = 84;
const COLUMN_GAP = 28;
const ROW_GAP = 62;
const MARGIN = 12;
const LANE_OFFSET = 24;
const LABEL_GAP = 6;
const LABEL_CHAR_WIDTH = 6.5;
const LANE_SPACING = 22;
const GAP_TRACK = 12; // Distance from a box to the track a skipping edge runs along.
const CORNER = 6;
const LINE_CHARS = 21;
const LINE_HEIGHT = 17;

function wrap(text: string): string[] {
  const lines: string[] = [];
  for (const word of text.split(/\s+/)) {
    const last = lines[lines.length - 1];
    if (last !== undefined && `${last} ${word}`.length <= LINE_CHARS) {
      lines[lines.length - 1] = `${last} ${word}`;
    } else {
      lines.push(word);
    }
  }
  return lines;
}

/**
 * Edges that close a loop. Removing them leaves a graph that can be drawn downward.
 * Nodes are visited in their given order, which is the order of the steps.
 */
function loopEdges(nodes: FlowNode[], edges: ArgumentEdge[]) {
  const state = new Map<string, "active" | "done">();
  const loops = new Set<ArgumentEdge>();
  const visit = (id: string) => {
    state.set(id, "active");
    for (const edge of edges.filter((candidate) => candidate.source === id)) {
      const seen = state.get(edge.target);
      if (seen === "active") loops.add(edge);
      else if (!seen) visit(edge.target);
    }
    state.set(id, "done");
  };

  for (const node of nodes) if (!state.has(node.id)) visit(node.id);
  return loops;
}

/** Each node's row is the longest path reaching it, so forward edges point down. */
function rowsOf(nodes: FlowNode[], edges: ArgumentEdge[]) {
  const row = new Map(nodes.map((node) => [node.id, 0]));
  for (let pass = 0; pass < nodes.length; pass++) {
    for (const edge of edges) {
      row.set(edge.target, Math.max(row.get(edge.target)!, row.get(edge.source)! + 1));
    }
  }
  return row;
}

function layout(nodes: FlowNode[], edges: ArgumentEdge[]) {
  const loops = loopEdges(nodes, edges);
  const rows = rowsOf(
    nodes,
    edges.filter((edge) => !loops.has(edge)),
  );
  const rowCount = Math.max(...rows.values()) + 1;
  const grouped = Array.from({ length: rowCount }, (_, row) =>
    nodes.filter((node) => rows.get(node.id) === row),
  );
  const laneEdges = edges.filter(
    (edge) => rows.get(edge.target)! - rows.get(edge.source)! !== 1,
  );
  const skipCount = laneEdges.length;
  // Room for the outermost lane and the longest label beside it.
  const sideLane =
    LANE_OFFSET +
    Math.floor(Math.max(skipCount - 1, 0) / 2) * LANE_SPACING +
    LABEL_GAP +
    Math.max(0, ...laneEdges.map((edge) => edge.label.length)) * LABEL_CHAR_WIDTH;
  // A loop runs above its first row and below its last, so leave room there.
  const padding = loops.size > 0 ? GAP_TRACK + 6 : 2;
  const columns = Math.max(...grouped.map((group) => group.length));
  const contentWidth = columns * NODE_W + (columns - 1) * COLUMN_GAP;
  const contentLeft = skipCount > 1 ? sideLane : MARGIN;
  const width = contentLeft + contentWidth + (skipCount > 0 ? sideLane : MARGIN);
  const height = rowCount * NODE_H + (rowCount - 1) * ROW_GAP + 2 * padding;

  const positions = new Map<string, { x: number; y: number }>();
  grouped.forEach((group, row) => {
    const groupWidth = group.length * NODE_W + (group.length - 1) * COLUMN_GAP;
    group.forEach((node, index) => {
      positions.set(node.id, {
        x: contentLeft + (contentWidth - groupWidth) / 2 + index * (NODE_W + COLUMN_GAP),
        y: padding + row * (NODE_H + ROW_GAP),
      });
    });
  });
  return { rows, positions, width, height, contentLeft, contentWidth };
}

type Props = { title: string; nodes: FlowNode[]; edges: ArgumentEdge[] };

export default function Flowchart({ title, nodes, edges }: Props) {
  const { rows, positions, width, height, contentLeft, contentWidth } = layout(nodes, edges);
  const description = edges
    .map((edge) => {
      const label = (id: string) => nodes.find((node) => node.id === id)?.label;
      return `${label(edge.source)} ${edge.label} ${label(edge.target)}`;
    })
    .join(". ");

  let skipIndex = 0;
  const paths = edges.map((edge, index) => {
    const from = positions.get(edge.source)!;
    const to = positions.get(edge.target)!;
    const y1 = from.y + NODE_H;
    const y2 = to.y;

    if (rows.get(edge.target)! - rows.get(edge.source)! !== 1) {
      // Run through the gaps between rows and along a side lane, so that this edge
      // can never cross a box. Lanes alternate sides, starting on the right.
      // Skipping edges go down the lane; edges that close a loop go up it.
      const side = skipIndex % 2 === 0 ? 1 : -1;
      const step = LANE_OFFSET + Math.floor(skipIndex / 2) * LANE_SPACING;
      const lane = side > 0 ? contentLeft + contentWidth + step : contentLeft - step;
      const labelShift = Math.floor(skipIndex / 2) * LINE_HEIGHT;
      skipIndex += 1;

      const attach = side > 0 ? NODE_W * 0.75 : NODE_W * 0.25;
      const startX = from.x + attach;
      const endX = to.x + attach;
      const top = y1 + GAP_TRACK;
      const bottom = y2 - GAP_TRACK;
      const r = CORNER;
      const vertical = bottom > top ? 1 : -1;
      return {
        index,
        edge,
        d: [
          `M ${startX} ${y1} V ${top - r}`,
          `Q ${startX} ${top} ${startX + side * r} ${top}`,
          `H ${lane - side * r}`,
          `Q ${lane} ${top} ${lane} ${top + vertical * r}`,
          `V ${bottom - vertical * r}`,
          `Q ${lane} ${bottom} ${lane - side * r} ${bottom}`,
          `H ${endX + side * r}`,
          `Q ${endX} ${bottom} ${endX} ${bottom + r}`,
          `V ${y2 - 5}`,
        ].join(" "),
        labelX: lane + side * LABEL_GAP,
        labelY: (top + bottom) / 2 + labelShift,
        labelAnchor: side > 0 ? ("start" as const) : ("end" as const),
      };
    }

    const x1 = from.x + NODE_W / 2;
    const x2 = to.x + NODE_W / 2;
    const middle = (y1 + y2) / 2;
    return {
      index,
      edge,
      d: `M ${x1} ${y1} C ${x1} ${middle}, ${x2} ${middle}, ${x2} ${y2 - 5}`,
      labelX: (x1 + x2) / 2,
      labelY: middle,
      labelAnchor: "middle" as const,
    };
  });

  return (
    <div className="flowchart">
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img">
        <title>{title}</title>
        <desc>{description}</desc>
        <defs>
          <marker id="arrow" markerWidth="8" markerHeight="8" refX="5" refY="4" orient="auto">
            <path d="M 0 0 L 7 4 L 0 8 z" className="arrow-head" />
          </marker>
        </defs>

        {paths.map(({ index, d }) => (
          <path key={index} d={d} className="edge" markerEnd="url(#arrow)" />
        ))}

        {nodes.map((node, index) => {
          const { x, y } = positions.get(node.id)!;
          const lines = wrap(node.label);
          const firstLineY = y + NODE_H / 2 - ((lines.length - 1) * LINE_HEIGHT) / 2 + 5;
          return (
            <g key={node.id}>
              <rect x={x} y={y} width={NODE_W} height={NODE_H} rx={10} className="node" />
              <circle cx={x + 16} cy={y + 16} r={10} className="node-number-bg" />
              <text x={x + 16} y={y + 20} className="node-number">
                {index + 1}
              </text>
              <text className="node-label">
                {lines.map((line, lineIndex) => (
                  <tspan
                    key={lineIndex}
                    x={x + NODE_W / 2 + 10}
                    y={firstLineY + lineIndex * LINE_HEIGHT}
                  >
                    {line}
                  </tspan>
                ))}
              </text>
            </g>
          );
        })}

        {paths.map(({ index, edge, labelX, labelY, labelAnchor }) => (
          <text
            key={index}
            x={labelX}
            y={labelY + 4}
            className="edge-label"
            style={{ textAnchor: labelAnchor }}
          >
            {edge.label}
          </text>
        ))}
      </svg>
    </div>
  );
}
