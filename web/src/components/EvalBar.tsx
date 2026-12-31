import type { ReactElement } from "react";
import { parsePlayerEvalToWhitePercent } from "../chess/puzzleEngine";
import type { PieceColor } from "../types";

interface EvalBarProps {
  evalText: string;
  playerColor: PieceColor;
  orientation: PieceColor;
  revealed: boolean;
}

export function EvalBar({
  evalText,
  playerColor,
  orientation,
  revealed,
}: EvalBarProps): ReactElement {
  const whitePct = revealed
    ? parsePlayerEvalToWhitePercent(evalText, playerColor)
    : 50;
  const topIsBlack = orientation === "white";
  const topPct = topIsBlack ? 100 - whitePct : whitePct;
  const povNote = playerColor === "white" ? "White POV" : "Black POV";

  return (
    <div
      className="eval-bar"
      data-white-pct={whitePct}
      aria-label={
        revealed
          ? `Stockfish evaluation ${evalText} (${povNote})`
          : "Evaluation hidden until move is played"
      }
      title={
        revealed
          ? `Eval (${povNote}): ${evalText}`
          : "Play a move to reveal evaluation"
      }
    >
      <div
        className={`eval-fill ${topIsBlack ? "eval-black" : "eval-white"}`}
        style={{ height: `${topPct}%` }}
      />
      <div
        className={`eval-fill ${topIsBlack ? "eval-white" : "eval-black"}`}
        style={{ height: `${100 - topPct}%` }}
      />
      <span className="eval-label">{revealed ? evalText : "?"}</span>
    </div>
  );
}
