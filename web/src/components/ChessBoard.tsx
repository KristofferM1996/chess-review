import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactElement,
} from "react";
import {
  getBoardPieces,
  getCheckedKingSquare,
  getLegalMovesFromSquare,
  isPromotionMove,
} from "../chess/puzzleEngine";
import { ChessPieceSvg } from "../chess/pieces";
import type { BoardArrow, PieceColor } from "../types";

const FILES = ["a", "b", "c", "d", "e", "f", "g", "h"] as const;
const RANKS = ["8", "7", "6", "5", "4", "3", "2", "1"] as const;

/** A shorter movement is a click with an unsteady hand. */
const DRAG_START_PX = 6;

const PIECE_NAMES: Record<string, string> = {
  p: "Pawn",
  n: "Knight",
  b: "Bishop",
  r: "Rook",
  q: "Queen",
  k: "King",
};

interface ChessBoardProps {
  fen: string;
  orientation: PieceColor;
  interactive: boolean;
  playerColor: PieceColor;
  lastMove?: { from: string; to: string } | null;
  hintSquare?: string | null;
  arrows?: BoardArrow[];
  onMove: (from: string, to: string, promotion?: "q" | "r" | "b" | "n") => void;
}

function squareToBoardCoords(
  square: string,
  orientation: PieceColor
): { x: number; y: number } {
  const fileIdx = FILES.indexOf(square[0] as (typeof FILES)[number]);
  const rankIdx = RANKS.indexOf(square[1] as (typeof RANKS)[number]);
  const col = orientation === "white" ? fileIdx : 7 - fileIdx;
  const row = orientation === "white" ? rankIdx : 7 - rankIdx;
  return { x: col + 0.5, y: row + 0.5 };
}

export function ChessBoard({
  fen,
  orientation,
  interactive,
  playerColor,
  lastMove = null,
  hintSquare = null,
  arrows = [],
  onMove,
}: ChessBoardProps): ReactElement {
  const [selectedSquare, setSelectedSquare] = useState<string | null>(null);
  const [pendingPromotion, setPendingPromotion] = useState<{
    from: string;
    to: string;
  } | null>(null);

  const [drag, setDrag] = useState<{
    square: string;
    x: number;
    y: number;
    size: number;
  } | null>(null);
  const justDragged = useRef(false);
  const stopDrag = useRef<() => void>(() => {});

  useEffect(() => {
    setSelectedSquare(null);
    setPendingPromotion(null);
    return () => stopDrag.current();
  }, [fen, interactive]);

  useEffect(() => {
    if (!pendingPromotion) {
      return;
    }
    function onKeyDown(e: KeyboardEvent): void {
      if (e.key === "Escape") {
        setPendingPromotion(null);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [pendingPromotion]);

  const pieces = useMemo(() => getBoardPieces(fen), [fen]);
  const checkedKingSquare = useMemo(() => getCheckedKingSquare(fen), [fen]);
  const playerShort = playerColor === "white" ? "w" : "b";

  const legalTargets = useMemo(() => {
    if (!interactive || !selectedSquare) {
      return new Set<string>();
    }
    const moves = getLegalMovesFromSquare(fen, selectedSquare);
    return new Set(moves.map((m) => m.to));
  }, [fen, interactive, selectedSquare]);

  const displayedRanks = orientation === "white" ? RANKS : [...RANKS].reverse();
  const displayedFiles = orientation === "white" ? FILES : [...FILES].reverse();

  function attemptMove(from: string, to: string): void {
    if (!interactive || from === to) {
      setSelectedSquare(null);
      return;
    }
    const targets = new Set<string>(
      getLegalMovesFromSquare(fen, from).map((m) => m.to)
    );
    if (!targets.has(to)) {
      setSelectedSquare(null);
      return;
    }
    if (isPromotionMove(fen, from, to)) {
      setPendingPromotion({ from, to });
      setSelectedSquare(null);
      return;
    }
    setSelectedSquare(null);
    onMove(from, to);
  }

  function handleSquareClick(square: string): void {
    if (!interactive) {
      return;
    }
    if (selectedSquare) {
      if (selectedSquare === square) {
        setSelectedSquare(null);
        return;
      }
      if (legalTargets.has(square)) {
        attemptMove(selectedSquare, square);
        return;
      }
    }

    const piece = pieces.get(square);
    if (piece && piece.color === playerShort) {
      setSelectedSquare(square);
    } else {
      setSelectedSquare(null);
    }
  }

  // Pointer events work for both mouse and touch. HTML drag and drop does not work on phones.
  function handlePointerDown(e: ReactPointerEvent, square: string): void {
    justDragged.current = false;
    if (!interactive || e.button !== 0 || pieces.get(square)?.color !== playerShort) {
      return;
    }
    const start = { x: e.clientX, y: e.clientY };
    const size = e.currentTarget.getBoundingClientRect().width;
    const controller = new AbortController();
    stopDrag.current = () => {
      controller.abort();
      setDrag(null);
    };

    function onPointerMove(move: PointerEvent): void {
      const distance = Math.hypot(move.clientX - start.x, move.clientY - start.y);
      if (!justDragged.current && distance < DRAG_START_PX) {
        return;
      }
      justDragged.current = true;
      setSelectedSquare(square);
      setDrag({ square, x: move.clientX, y: move.clientY, size });
    }

    function onPointerUp(up: PointerEvent): void {
      stopDrag.current();
      if (!justDragged.current) {
        return;
      }
      const target = document
        .elementFromPoint(up.clientX, up.clientY)
        ?.closest<HTMLElement>("[data-square]")?.dataset.square;
      if (target) {
        attemptMove(square, target);
      } else {
        setSelectedSquare(null);
      }
    }

    const { signal } = controller;
    window.addEventListener("pointermove", onPointerMove, { signal });
    window.addEventListener("pointerup", onPointerUp, { signal });
    window.addEventListener("pointercancel", () => stopDrag.current(), { signal });
  }

  return (
    <div className="board-container">
      <div className="chess-board" role="group" aria-label="Chessboard">
        {displayedRanks.map((rank, rowIdx) =>
          displayedFiles.map((file, colIdx) => {
            const square = `${file}${rank}`;
            const piece = pieces.get(square);
            const fileIndex = FILES.indexOf(file);
            const rankNumber = Number(rank);
            const isLight = (fileIndex + rankNumber) % 2 === 0;
            const isSelected = selectedSquare === square;
            const isLegal = legalTargets.has(square);
            const isLastMove =
              lastMove !== null &&
              (lastMove.from === square || lastMove.to === square);
            const isHint = hintSquare === square;
            const isCheck = checkedKingSquare === square;
            const canDrag = interactive && piece?.color === playerShort;

            const classNames = [
              "board-square",
              isLight ? "sq-light" : "sq-dark",
              isLastMove ? "sq-last-move" : "",
              isSelected ? "sq-selected" : "",
              isHint ? "sq-hint" : "",
              isCheck ? "sq-check" : "",
              canDrag ? "sq-draggable" : "",
            ]
              .filter(Boolean)
              .join(" ");

            const label = piece
              ? `${square} — ${piece.color === "w" ? "White" : "Black"} ${PIECE_NAMES[piece.type]}`
              : `${square} — empty`;

            return (
              <button
                key={square}
                type="button"
                className={classNames}
                data-square={square}
                aria-label={label}
                aria-pressed={isSelected}
                onPointerDown={(e) => handlePointerDown(e, square)}
                onClick={() => {
                  // A drag that ends on the square it started from also gives a click.
                  if (!justDragged.current) {
                    handleSquareClick(square);
                  }
                  justDragged.current = false;
                }}
              >
                {colIdx === 0 && (
                  <span className="coord coord-rank" aria-hidden="true">
                    {rank}
                  </span>
                )}
                {rowIdx === 7 && (
                  <span className="coord coord-file" aria-hidden="true">
                    {file}
                  </span>
                )}
                {piece && drag?.square !== square && (
                  <ChessPieceSvg color={piece.color} type={piece.type} />
                )}
                {isLegal && (
                  <span
                    className={piece ? "legal-capture-ring" : "legal-move-dot"}
                    aria-hidden="true"
                  />
                )}
              </button>
            );
          })
        )}

        {arrows.length > 0 && (
          <svg
            className="board-arrows-layer"
            viewBox="0 0 8 8"
            aria-hidden="true"
          >
            <defs>
              <marker
                id="arrowhead-teal"
                markerWidth="4"
                markerHeight="4"
                refX="2.4"
                refY="2"
                orient="auto"
              >
                <path d="M0,0.4 L3.2,2 L0,3.6 Z" fill="#2A7B88" />
              </marker>
              <marker
                id="arrowhead-crimson"
                markerWidth="4"
                markerHeight="4"
                refX="2.4"
                refY="2"
                orient="auto"
              >
                <path d="M0,0.4 L3.2,2 L0,3.6 Z" fill="#B83A3A" />
              </marker>
            </defs>
            {arrows.map((arrow, idx) => {
              const start = squareToBoardCoords(arrow.from, orientation);
              const end = squareToBoardCoords(arrow.to, orientation);
              const dx = end.x - start.x;
              const dy = end.y - start.y;
              const len = Math.hypot(dx, dy) || 1;
              const shrink = 0.24;
              const x2 = end.x - (dx / len) * shrink;
              const y2 = end.y - (dy / len) * shrink;
              const stroke = arrow.color === "teal" ? "#2A7B88" : "#B83A3A";
              const marker =
                arrow.color === "teal"
                  ? "url(#arrowhead-teal)"
                  : "url(#arrowhead-crimson)";
              return (
                <line
                  key={`${arrow.from}-${arrow.to}-${arrow.color}-${idx}`}
                  x1={start.x}
                  y1={start.y}
                  x2={x2}
                  y2={y2}
                  stroke={stroke}
                  strokeWidth="0.16"
                  strokeLinecap="round"
                  strokeOpacity="0.88"
                  markerEnd={marker}
                />
              );
            })}
          </svg>
        )}
      </div>

      {drag && pieces.has(drag.square) && (
        <div
          className="dragged-piece"
          style={{ left: drag.x, top: drag.y, width: drag.size, height: drag.size }}
          aria-hidden="true"
        >
          <ChessPieceSvg color={playerShort} type={pieces.get(drag.square)!.type} />
        </div>
      )}

      {pendingPromotion && (
        <div
          className="promotion-overlay"
          role="dialog"
          aria-modal="true"
          aria-label="Choose promotion piece"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              setPendingPromotion(null);
            }
          }}
        >
          <div className="promotion-card">
            <span className="promotion-title">Promote pawn to:</span>
            <div className="promotion-options">
              {(["q", "r", "b", "n"] as const).map((promo) => (
                <button
                  key={promo}
                  type="button"
                  className="promotion-btn"
                  aria-label={`Promote to ${PIECE_NAMES[promo]}`}
                  onClick={() => {
                    const { from, to } = pendingPromotion;
                    setPendingPromotion(null);
                    onMove(from, to, promo);
                  }}
                >
                  <ChessPieceSvg color={playerShort} type={promo} />
                </button>
              ))}
            </div>
            <button
              type="button"
              className="btn-ghost-sm"
              onClick={() => setPendingPromotion(null)}
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
