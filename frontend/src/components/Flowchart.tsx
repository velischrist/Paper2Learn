import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { ArgumentEdge } from "../api";
import SafeMarkdown from "./SafeMarkdown";
import "./flowchart-labels.css";

type FlowNode = { id: string; label: string };
type Size = { width: number; height: number };
type Measurements = Record<string, Size>;

const NODE_W = 190;
const NODE_H = 84;
const COLUMN_GAP = 28;
const ROW_GAP = 62;
const MARGIN = 12;
const PADDING = 2;
const LANE_OFFSET = 24;
const LABEL_GAP = 6;
const LANE_SPACING = 22;
const GAP_TRACK = 12;
const CORNER = 6;

function labelSize(measurements: Measurements, key: string): Size {
  return measurements[key] ?? { width: key.startsWith("node:") ? 166 : 120, height: 24 };
}

/** Measure rendered HTML, including loaded math fonts, without splitting TeX. */
function FlowLabel({
  id, text, kind, x, y, size, onMeasure,
}: {
  id: string; text: string; kind: "node" | "edge"; x: number; y: number; size: Size;
  onMeasure: (id: string, size: Size) => void;
}) {
  const content = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const element = content.current;
    if (!element) return;
    const measure = () => {
      const bounds = element.getBoundingClientRect();
      onMeasure(id, { width: Math.ceil(bounds.width), height: Math.ceil(bounds.height) });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [id, text, onMeasure]);

  return (
    <foreignObject x={x} y={y} width={size.width} height={size.height} className="flow-label-frame">
      <div ref={content} className={`${kind}-label flow-label`}>
        <SafeMarkdown text={text} inline interactive={false} />
      </div>
    </foreignObject>
  );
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

function skipsRows(rows: Map<string, number>, edge: ArgumentEdge) {
  return rows.get(edge.target)! - rows.get(edge.source)! > 1;
}

function layout(nodes: FlowNode[], edges: ArgumentEdge[], measurements: Measurements) {
  const rows = rowsOf(nodes, edges);
  const rowCount = Math.max(0, ...rows.values()) + 1;
  const grouped = Array.from({ length: rowCount }, (_, row) =>
    nodes.filter((node) => rows.get(node.id) === row),
  );
  const nodeSizes = new Map(nodes.map((node) => {
    const label = labelSize(measurements, `node:${node.id}`);
    return [node.id, { width: Math.max(NODE_W, label.width + 24), height: Math.max(NODE_H, label.height + 36) }];
  }));
  const laneEdges = edges.map((edge, index) => ({ edge, index }))
    .filter(({ edge }) => skipsRows(rows, edge));
  // Each skipping edge gets a side lane wide enough for its rendered label.
  const laneSteps = new Map<number, { side: number; step: number }>();
  const sideWidths = { left: 0, right: 0 };
  laneEdges.forEach(({ index }, order) => {
    const side = order % 2 === 0 ? 1 : -1;
    const name = side > 0 ? "right" : "left";
    const step = sideWidths[name] ? sideWidths[name] + LANE_SPACING : LANE_OFFSET;
    laneSteps.set(index, { side, step });
    sideWidths[name] = step + LABEL_GAP + labelSize(measurements, `edge:${index}`).width;
  });
  const rowWidths = grouped.map((group) =>
    group.reduce((total, node) => total + nodeSizes.get(node.id)!.width, 0)
      + Math.max(0, group.length - 1) * COLUMN_GAP,
  );
  const contentWidth = Math.max(NODE_W, ...rowWidths);
  const contentLeft = Math.max(MARGIN, sideWidths.left + MARGIN);
  const width = contentLeft + contentWidth + Math.max(MARGIN, sideWidths.right + MARGIN);
  const rowHeights = grouped.map((group) => Math.max(NODE_H, ...group.map((node) => nodeSizes.get(node.id)!.height)));
  const rowGaps = Array.from({ length: rowCount }, () => ROW_GAP);
  const positions = new Map<string, { x: number; y: number; width: number; height: number }>();
  grouped.forEach((group, row) => {
    let x = contentLeft + (contentWidth - rowWidths[row]) / 2;
    group.forEach((node) => {
      const size = nodeSizes.get(node.id)!;
      positions.set(node.id, { x, y: 0, ...size });
      x += size.width + COLUMN_GAP;
    });
  });

  // Stagger labels that share a row gap when their horizontal boxes overlap.
  const edgeTracks = new Map<number, { offset: number; height: number }>();
  for (let row = 0; row < rowCount - 1; row++) {
    const tracks: { right: number; height: number; indices: number[] }[] = [];
    const adjacent = edges.map((edge, index) => {
      const from = positions.get(edge.source)!;
      const to = positions.get(edge.target)!;
      const size = labelSize(measurements, `edge:${index}`);
      return { edge, index, size, left: (from.x + from.width / 2 + to.x + to.width / 2) / 2 - size.width / 2 };
    }).filter(({ edge }) => rows.get(edge.source) === row && rows.get(edge.target) === row + 1)
      .sort((a, b) => a.left - b.left);
    adjacent.forEach(({ index, size, left }) => {
      let track = tracks.find((candidate) => candidate.right + LABEL_GAP <= left);
      if (!track) { track = { right: 0, height: 0, indices: [] }; tracks.push(track); }
      track.right = left + size.width;
      track.height = Math.max(track.height, size.height);
      track.indices.push(index);
    });
    let offset = GAP_TRACK;
    tracks.forEach((track) => {
      track.indices.forEach((index) => edgeTracks.set(index, { offset, height: track.height }));
      offset += track.height + LABEL_GAP;
    });
    rowGaps[row] = Math.max(ROW_GAP, offset + GAP_TRACK);
  }
  let y = PADDING;
  grouped.forEach((group, row) => {
    group.forEach((node) => { positions.get(node.id)!.y = y; });
    y += rowHeights[row] + (row < rowCount - 1 ? rowGaps[row] : 0);
  });
  const height = Math.max(y + PADDING,
    ...laneEdges.map(({ index }) => labelSize(measurements, `edge:${index}`).height + 2 * PADDING));
  return { rows, positions, width, height, contentLeft, contentWidth, laneSteps, edgeTracks, rowHeights };
}

type Props = {
  title: string;
  nodes: FlowNode[];
  edges: ArgumentEdge[];
  selected?: string;
  expanded?: string;
  detailId?: string;
  onSelect?: (id: string, anchor: SVGGElement) => void;
};

export default function Flowchart({ title, nodes, edges, selected, expanded, detailId, onSelect }: Props) {
  const [measurements, setMeasurements] = useState<Measurements>({});
  const measure = useCallback((id: string, size: Size) => {
    setMeasurements((previous) => previous[id]?.width === size.width && previous[id]?.height === size.height
      ? previous : { ...previous, [id]: size });
  }, []);
  const { rows, positions, width, height, contentLeft, contentWidth, laneSteps, edgeTracks, rowHeights } = layout(nodes, edges, measurements);
  const description = edges.map((edge) => {
    const label = (id: string) => nodes.find((node) => node.id === id)?.label;
    return `${label(edge.source)} ${edge.label} ${label(edge.target)}`;
  }).join(". ");

  const paths = edges.map((edge, index) => {
    const from = positions.get(edge.source)!;
    const to = positions.get(edge.target)!;
    const y1 = from.y + from.height;
    const y2 = to.y;
    const size = labelSize(measurements, `edge:${index}`);
    const laneSpec = laneSteps.get(index);
    if (laneSpec) {
      const { side, step } = laneSpec;
      const lane = side > 0 ? contentLeft + contentWidth + step : contentLeft - step;
      const attach = side > 0 ? 0.75 : 0.25;
      const startX = from.x + from.width * attach;
      const endX = to.x + to.width * attach;
      const top = from.y + rowHeights[rows.get(edge.source)!] + GAP_TRACK;
      const bottom = y2 - GAP_TRACK;
      const r = CORNER;
      return {
        index, edge, size,
        d: [
          `M ${startX} ${y1} V ${top - r}`,
          `Q ${startX} ${top} ${startX + side * r} ${top}`,
          `H ${lane - side * r}`,
          `Q ${lane} ${top} ${lane} ${top + r}`,
          `V ${bottom - r}`,
          `Q ${lane} ${bottom} ${lane - side * r} ${bottom}`,
          `H ${endX + side * r}`,
          `Q ${endX} ${bottom} ${endX} ${bottom + r}`,
          `V ${y2 - 5}`,
        ].join(" "),
        labelX: side > 0 ? lane + LABEL_GAP : lane - LABEL_GAP - size.width,
        labelY: Math.max(PADDING, Math.min(height - PADDING - size.height, (top + bottom - size.height) / 2)),
      };
    }
    const x1 = from.x + from.width / 2;
    const x2 = to.x + to.width / 2;
    const rowBottom = from.y + rowHeights[rows.get(edge.source)!];
    const middle = (rowBottom + y2) / 2;
    const track = edgeTracks.get(index);
    return {
      index, edge, size,
      // Leave the tallest box in this row before curving toward the next one.
      d: `M ${x1} ${y1} V ${rowBottom} C ${x1} ${middle}, ${x2} ${middle}, ${x2} ${y2 - 5}`,
      labelX: (x1 + x2 - size.width) / 2,
      labelY: track
        ? from.y + rowHeights[rows.get(edge.source)!] + track.offset + (track.height - size.height) / 2
        : middle - size.height / 2,
    };
  });

  return (
    <div className="flowchart">
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}
        role={onSelect ? "group" : "img"} aria-label={title}>
        <title>{title}</title>
        <desc>{description}</desc>
        <defs>
          <marker id="arrow" markerWidth="8" markerHeight="8" refX="5" refY="4" orient="auto">
            <path d="M 0 0 L 7 4 L 0 8 z" className="arrow-head" />
          </marker>
        </defs>
        {paths.map(({ index, d }) => <path key={index} d={d} className="edge" markerEnd="url(#arrow)" />)}
        {nodes.map((node, index) => {
          const position = positions.get(node.id)!;
          const size = labelSize(measurements, `node:${node.id}`);
          const { x, y } = position;
          return (
            <g key={node.id} className="argument-node" role={onSelect ? "button" : undefined}
              tabIndex={onSelect ? 0 : undefined}
              aria-label={onSelect ? `Step ${index + 1}: ${node.label}` : undefined}
              aria-pressed={onSelect ? selected === node.id : undefined}
              aria-expanded={onSelect && detailId ? expanded === node.id : undefined}
              aria-controls={expanded === node.id ? detailId : undefined}
              onClick={(event) => onSelect?.(node.id, event.currentTarget)}
              onKeyDown={(event) => {
                if (onSelect && (event.key === "Enter" || event.key === " ")) {
                  event.preventDefault(); onSelect(node.id, event.currentTarget);
                }
              }}>
              <rect x={x} y={y} width={position.width} height={position.height} rx={10} className="node" />
              <circle cx={x + 16} cy={y + 16} r={10} className="node-number-bg" />
              <text x={x + 16} y={y + 20} className="node-number">{index + 1}</text>
              <FlowLabel id={`node:${node.id}`} text={node.label} kind="node" size={size} onMeasure={measure}
                x={x + (position.width - size.width) / 2} y={y + 28 + (position.height - 28 - size.height) / 2} />
            </g>
          );
        })}
        {paths.map(({ index, edge, size, labelX, labelY }) => (
          <FlowLabel key={index} id={`edge:${index}`} text={edge.label} kind="edge" size={size}
            x={labelX} y={labelY} onMeasure={measure} />
        ))}
      </svg>
    </div>
  );
}
