import { useMemo, useState } from "react";
import SafeMarkdown from "../../components/SafeMarkdown";
import SourceLinks from "../../components/SourceLinks";
import type { ToolCardProps } from "../types";
import "./linkup.css";

type Group = { concept: string; terms: string[]; level: number; explanation: string; source_ids: string[] };
type Outsider = { term: string; resembles: string; why_not: string; source_ids: string[] };
export type LinkupData = {
  title: string;
  topic: string;
  groups: Group[];
  outsiders: Outsider[];
  mistakes_allowed: number;
};

/** Difficulty as words, in the app's own style. */
const LEVELS = ["", "Warm-up", "Steady", "Close reading"];
const OUTSIDERS = "Not in this paper";

const shuffled = <T,>(items: T[]) => {
  const copy = [...items];
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
};

type Game = {
  tiles: string[]; // Unsolved tiles, in board order.
  selected: string[];
  solved: number[]; // Group indexes in the order found; the outsiders are the last index.
  tried: string[]; // Wrong guesses already made, so a repeat costs nothing.
  mistakes: number;
  message: string;
};

function newGame(data: LinkupData): Game {
  return {
    tiles: shuffled([...data.groups.flatMap((group) => group.terms), ...data.outsiders.map((o) => o.term)]),
    selected: [],
    solved: [],
    tried: [],
    mistakes: 0,
    message: "",
  };
}

const key = (terms: string[]) => [...terms].sort().join("\u0000");

export default function LinkupCard({ artifact, onOpenSource }: ToolCardProps) {
  const data = artifact.data as LinkupData;
  const [game, setGame] = useState<Game>(() => newGame(data));
  const outsiderIndex = data.groups.length; // The outsiders count as one more group.
  const total = outsiderIndex + 1;
  const groupOf = useMemo(() => {
    const map = new Map<string, number>();
    data.groups.forEach((group, index) => group.terms.forEach((term) => map.set(term, index)));
    data.outsiders.forEach((o) => map.set(o.term, data.groups.length));
    return map;
  }, [data.groups, data.outsiders]);

  const left = data.mistakes_allowed - game.mistakes;
  const won = game.solved.length === total;
  const lost = left <= 0 && !won;
  const over = won || lost;
  // When the game ends, every group is shown; the ones not found are marked so.
  const shownGroups = over
    ? [...game.solved, ...Array.from({ length: total }, (_, i) => i).filter((i) => !game.solved.includes(i))]
    : game.solved;

  const toggle = (tile: string) => {
    if (over) return;
    const selected = game.selected.includes(tile)
      ? game.selected.filter((t) => t !== tile)
      : game.selected.length < 3 ? [...game.selected, tile] : game.selected;
    setGame({ ...game, selected, message: "" });
  };

  const submit = () => {
    if (game.selected.length !== 3 || over) return;
    const groups = game.selected.map((tile) => groupOf.get(tile));
    const index = groups[0];
    if (index !== undefined && groups.every((g) => g === index)) {
      const solved = [...game.solved, index];
      let message = index === outsiderIndex
        ? "Close reader! Those three aren't in the paper."
        : `Found it: ${data.groups[index].concept}.`;
      // With one group left, its three tiles can only go together: complete it.
      const rest = Array.from({ length: total }, (_, i) => i).filter((i) => !solved.includes(i));
      if (rest.length === 1) {
        solved.push(rest[0]);
        message += rest[0] === outsiderIndex
          ? " The last three are the outsiders."
          : ` The last three make ${data.groups[rest[0]].concept}.`;
      }
      setGame({
        ...game,
        solved,
        tiles: rest.length === 1 ? [] : game.tiles.filter((t) => !game.selected.includes(t)),
        selected: [],
        message,
      });
      return;
    }
    const guess = key(game.selected);
    if (game.tried.includes(guess)) {
      setGame({ ...game, message: "You already tried those three." });
      return;
    }
    const counts = new Map<number, number>();
    groups.forEach((g) => g !== undefined && counts.set(g, (counts.get(g) ?? 0) + 1));
    const close = [...counts.values()].some((count) => count === 2);
    setGame({
      ...game,
      tried: [...game.tried, guess],
      mistakes: game.mistakes + 1,
      message: close ? "Two of three are right." : "Not a group.",
    });
  };

  const row = (index: number) => {
    const found = game.solved.includes(index);
    const missed = found ? "" : <span className="linkup-missed">not found</span>;
    if (index === outsiderIndex) {
      return (
        <li key={index} className={`linkup-outsiders${found ? "" : " is-missed"}`}>
          <p className="linkup-row-head">
            <span className="linkup-level">Outsiders</span>
            <strong>{OUTSIDERS}</strong>
            {missed}
          </p>
          <p className="linkup-terms">{data.outsiders.map((o) => o.term).join(" · ")}</p>
          <details>
            <summary>Why?</summary>
            <ul className="linkup-why">
              {data.outsiders.map((o) => (
                <li key={o.term}>
                  <strong>{o.term}</strong> looks like <SafeMarkdown text={o.resembles} inline />, but{" "}
                  <SafeMarkdown text={o.why_not} inline />{" "}
                  <SourceLinks ids={o.source_ids} onOpen={onOpenSource} />
                </li>
              ))}
            </ul>
          </details>
        </li>
      );
    }
    const group = data.groups[index];
    return (
      <li key={index} className={found ? "" : "is-missed"}>
        <p className="linkup-row-head">
          <span className="linkup-level">{LEVELS[group.level]}</span>
          <strong><SafeMarkdown text={group.concept} inline /></strong>
          {missed}
        </p>
        <p className="linkup-terms">{group.terms.join(" · ")}</p>
        <details>
          <summary>Why?</summary>
          <SafeMarkdown text={group.explanation} />{" "}
          <SourceLinks ids={group.source_ids} onOpen={onOpenSource} />
        </details>
      </li>
    );
  };

  return (
    <div className="linkup">
      <p className="linkup-topic">Topic: <SafeMarkdown text={data.topic} inline /></p>
      <p className="linkup-how">
        Find three groups of three that share a concept from the paper, and the three outsiders
        the paper never mentions. Once three groups are found, the last one completes itself.
      </p>

      {shownGroups.length > 0 && (
        <ol className="linkup-solved" aria-label="Groups">{shownGroups.map(row)}</ol>
      )}

      {!over && (
        <>
          <div className="linkup-grid" role="group" aria-label="Tiles">
            {game.tiles.map((tile) => (
              <button
                key={tile}
                type="button"
                className="linkup-tile"
                aria-pressed={game.selected.includes(tile)}
                onClick={() => toggle(tile)}
              >
                {tile}
              </button>
            ))}
          </div>

          <div className="linkup-controls">
            <span className="linkup-mistakes" aria-label={`${left} mistakes left`}>
              Mistakes left: {"●".repeat(left)}{"○".repeat(game.mistakes)}
            </span>
            <button type="button" onClick={() => setGame({ ...game, tiles: shuffled(game.tiles) })}>
              Shuffle
            </button>
            <button type="button" disabled={!game.selected.length} onClick={() => setGame({ ...game, selected: [] })}>
              Deselect
            </button>
            <button type="button" className="primary" disabled={game.selected.length !== 3} onClick={submit}>
              Submit
            </button>
          </div>
        </>
      )}

      <p className="linkup-message" aria-live="polite">{game.message}</p>

      {over && (
        <div className="linkup-end" aria-live="polite">
          <h3>{won ? "Solved!" : "Out of mistakes"}</h3>
          <p>
            {game.solved.length} of {total} groups found with {game.mistakes}{" "}
            {game.mistakes === 1 ? "mistake" : "mistakes"}.
            {game.solved.includes(outsiderIndex) ? " You found the outsiders." : ""}
          </p>
          <button type="button" className="primary" onClick={() => setGame(newGame(data))}>
            Play again
          </button>
        </div>
      )}
    </div>
  );
}
