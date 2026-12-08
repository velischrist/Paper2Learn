import { MouseEvent, useMemo, useRef, useState } from "react";
import { artifactFileUrl } from "../../api";
import SafeMarkdown from "../../components/SafeMarkdown";
import SourceLinks from "../../components/SourceLinks";
import type { ToolCardProps } from "../types";
import "./picture.css";

/** Shares (0 to 1) of the painting's width and height. */
type Box = { left: number; top: number; width: number; height: number };
export type PicturePart = {
  id: string;
  name: string;
  what_it_is: string;
  contribution: string;
  clue: string;
  depicted_as: string;
  source_ids: string[];
  box: Box;
};
export type PictureData = {
  caption: string;
  metaphor: string;
  style: string;
  parts: PicturePart[];
  width: number;
  height: number;
};

// A small object still gets a hotspot big enough to tap: at least this share of the
// painting, centred on the object.
const MIN_HIT = { width: 0.08, height: 0.12 };

function hitBox(box: Box): Box {
  const grow = (start: number, size: number, min: number) => {
    const wanted = Math.max(size, min);
    const begin = Math.min(Math.max(start - (wanted - size) / 2, 0), 1 - wanted);
    return [begin, wanted];
  };
  const [left, width] = grow(box.left, box.width, MIN_HIT.width);
  const [top, height] = grow(box.top, box.height, MIN_HIT.height);
  return { left, top, width, height };
}

const percent = (box: Box) => ({
  left: `${box.left * 100}%`,
  top: `${box.top * 100}%`,
  width: `${box.width * 100}%`,
  height: `${box.height * 100}%`,
});

/** A name without its LaTeX, for labels that can't render math. */
const plain = (text: string) => text.replace(/\$([^$]*)\$/g, "$1").replace(/[\\{}_^]/g, "");

const shuffled = <T,>(items: T[]) => {
  const copy = [...items];
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
};

type Game = {
  order: string[];
  index: number;
  misses: number; // On the current clue.
  score: number; // Found on the first try.
  streak: number;
  best: number;
  found: boolean;
  note: string;
};

const newGame = (parts: PicturePart[]): Game => ({
  order: shuffled(parts.map((part) => part.id)),
  index: 0,
  misses: 0,
  score: 0,
  streak: 0,
  best: 0,
  found: false,
  note: "",
});

export default function PictureCard({ sessionId, artifact, onOpenSource }: ToolCardProps) {
  const data = artifact.data as PictureData;
  const byId = useMemo(() => new Map(data.parts.map((part) => [part.id, part])), [data.parts]);
  // Larger hotspots first, so a smaller one inside another sits on top and wins the
  // click: a person standing under an arch, say.
  const layered = useMemo(
    () => [...data.parts].sort((a, b) => b.box.width * b.box.height - a.box.width * a.box.height),
    [data.parts],
  );
  const [mode, setMode] = useState<"explore" | "play">("explore");
  const [active, setActive] = useState<string | null>(null);
  const [game, setGame] = useState<Game>(() => newGame(data.parts));
  const [broken, setBroken] = useState(false);
  const frame = useRef<HTMLDivElement>(null);

  const playing = mode === "play";
  const done = playing && game.index >= game.order.length;
  const target = playing && !done ? byId.get(game.order[game.index]) : undefined;
  const spotlit = playing ? (game.found ? target : undefined) : active ? byId.get(active) : undefined;
  const part = active ? byId.get(active) : undefined;

  const switchMode = (next: "explore" | "play") => {
    setMode(next);
    setActive(null);
    if (next === "play") setGame(newGame(data.parts));
  };

  const guess = (id: string | null) => {
    if (!target || game.found) return;
    if (id === null) {
      setGame({ ...game, note: "Nothing there. Tap one of the objects." });
      return;
    }
    if (id === target.id) {
      const first = game.misses === 0;
      const streak = first ? game.streak + 1 : 0;
      setGame({
        ...game,
        found: true,
        score: game.score + (first ? 1 : 0),
        streak,
        best: Math.max(game.best, streak),
        note: "",
      });
      return;
    }
    const misses = game.misses + 1;
    const tapped = byId.get(id);
    setGame({
      ...game,
      misses,
      streak: 0,
      note: misses >= 2
        ? `Not that one. Hint: look for ${target.depicted_as}.`
        : `Not that one: ${tapped?.depicted_as ?? "that"} stands for something else.`,
    });
  };

  const next = () => setGame({ ...game, index: game.index + 1, misses: 0, found: false, note: "" });

  const chooseFromList = (id: string) => {
    setActive(id);
    frame.current?.scrollIntoView({ block: "nearest" });
  };

  // A tap on the painting outside every hotspot.
  const onBackground = (event: MouseEvent) => {
    if (event.target === event.currentTarget || (event.target as Element).tagName === "IMG") {
      if (playing) guess(null);
    }
  };

  return (
    <div className="picture">
      <div className="picture-modes" role="group" aria-label="Mode">
        <button type="button" aria-pressed={!playing} onClick={() => switchMode("explore")}>
          Explore
        </button>
        <button type="button" aria-pressed={playing} onClick={() => switchMode("play")}>
          Find it
        </button>
      </div>

      <div
        ref={frame}
        className={`picture-frame${playing ? " is-playing" : ""}`}
        style={{ aspectRatio: `${data.width} / ${data.height}` }}
        onClick={onBackground}
      >
        {broken ? (
          <p className="picture-missing">The painting could not be loaded.</p>
        ) : (
          <img
            src={artifactFileUrl(sessionId, artifact.id)}
            alt={data.metaphor}
            draggable={false}
            onError={() => setBroken(true)}
          />
        )}
        {spotlit && <div className="picture-spotlight" style={percent(spotlit.box)} aria-hidden="true" />}
        {layered.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`picture-hotspot${item.id === spotlit?.id ? " is-active" : ""}`}
            style={percent(hitBox(item.box))}
            data-part={item.id}
            // While playing, name only the object, which is what a sighted player sees.
            aria-label={playing ? item.depicted_as : `${plain(item.name)}: ${item.depicted_as}`}
            onMouseEnter={playing ? undefined : () => setActive(item.id)}
            onFocus={playing ? undefined : () => setActive(item.id)}
            onClick={() => (playing ? guess(item.id) : setActive(item.id))}
          />
        ))}
      </div>

      {playing ? (
        <div className="picture-game" aria-live="polite">
          {done ? (
            <>
              <h3>You found all {game.order.length}!</h3>
              <p>
                {game.score} on the first try. Best streak: {game.best}.
              </p>
              <button type="button" className="primary" onClick={() => switchMode("play")}>
                Play again
              </button>
            </>
          ) : target && game.found ? (
            <>
              <p className="picture-score">
                Found it! Score {game.score} · Streak {game.streak}
              </p>
              <h3><SafeMarkdown text={target.name} inline /></h3>
              <p>
                Painted as {target.depicted_as}. <SafeMarkdown text={target.contribution} inline />
              </p>
              <button type="button" className="primary" onClick={next} autoFocus>
                {game.index + 1 < game.order.length ? "Next clue" : "See your score"}
              </button>
            </>
          ) : target ? (
            <>
              <p className="picture-score">
                Clue {game.index + 1} of {game.order.length} · Score {game.score} · Streak {game.streak}
              </p>
              <p className="picture-clue"><SafeMarkdown text={target.clue} inline /></p>
              {game.note && <p className="picture-note">{game.note}</p>}
            </>
          ) : null}
        </div>
      ) : (
        <>
          <div className="picture-detail" aria-live="polite">
            {part ? (
              <>
                <h3><SafeMarkdown text={part.name} inline /></h3>
                <p className="picture-painted">In the painting: {part.depicted_as}</p>
                <SafeMarkdown text={part.what_it_is} />
                <p className="picture-role">
                  <strong>Role in the big picture:</strong> <SafeMarkdown text={part.contribution} inline />
                </p>
                {part.source_ids.length > 0 && (
                  <p className="picture-sources">
                    Read about it in the paper: <SourceLinks ids={part.source_ids} onOpen={onOpenSource} />
                  </p>
                )}
              </>
            ) : (
              <p className="muted">
                {data.metaphor} Hover over or tap an object to see which piece of the paper it stands
                for, or play Find it.
              </p>
            )}
          </div>

          <ul className="picture-parts" aria-label="Pieces of the picture">
            {data.parts.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  aria-pressed={item.id === active}
                  onFocus={() => chooseFromList(item.id)}
                  onMouseEnter={() => setActive(item.id)}
                  onClick={() => chooseFromList(item.id)}
                >
                  <SafeMarkdown text={item.name} inline interactive={false} />
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
