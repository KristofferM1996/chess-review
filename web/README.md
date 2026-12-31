# Chess Review — Interactive Mistake Trainer (`web/`)

**[Open live app on GitHub Pages →](https://kristofferm1996.github.io/chess-review/)**

A lightweight **React 19 + strict TypeScript + Vite** chess practice app built on top of Stockfish 19 diagnostic positions exported from SQL Server / Azure SQL.

## Highlights

- **Privacy firewall:** Positions come from `python -m chess_review --export-puzzles web/public/puzzles.json --limit 60`, which validates every FEN, legal move, and multi-move principal variation with `python-chess` while stripping player/opponent usernames, Chess.com URLs, and raw PGN headers.
- **Interactive board:** Click-to-move, drag-and-drop, inline pawn promotion dialog (`Q/R/B/N` with `Escape`/backdrop dismissal), live material balance, and SVG arrows (teal Stockfish best vs. crimson game blunder).
- **Post-move inspection:** Switch between `Compare arrows`, clickable SAN `Engine line` variation chips, and `Play blunder` with live Player-POV evaluation bar updates.
- **Progress tracking:** Filter by game phase, opening family, time class, or `Unsolved only`; tracks solved count, honest 1st-try accuracy, and streaks in `localStorage`.
- **Keyboard shortcuts:** `←` / `→` switch puzzle · `Enter` next puzzle after solving · `H` hint / reveal · `R` reset · `F` flip board (never hijacks `Ctrl+R`, `Ctrl+F`, or focused buttons).

## Architecture

| File | Responsibility |
|---|---|
| [`src/chess/puzzleEngine.ts`](src/chess/puzzleEngine.ts) | Pure `chess.js` move validation, PV playback, Player-POV eval conversion, material balance, and filtering |
| [`src/chess/pieces.tsx`](src/chess/pieces.tsx) | Self-contained Staunton SVG chess piece vectors (zero external asset requests) |
| [`src/hooks/usePuzzleProgress.ts`](src/hooks/usePuzzleProgress.ts) | Persistent `localStorage` solved/revealed state, honest 1st-try accuracy, and streak calculation |
| [`src/components/ChessBoard.tsx`](src/components/ChessBoard.tsx) | Interactive 8×8 board, legal move indicators, SVG arrows, and accessible promotion modal |
| [`src/components/CoachPanel.tsx`](src/components/CoachPanel.tsx) | Feedback callouts, 3-mode post-move inspection, clickable SAN variation chips, and controls |
| [`src/components/EvalBar.tsx`](src/components/EvalBar.tsx) | Orientation-aware Stockfish evaluation bar (supports `#-N` / `+#N` forced mates) |
| [`src/components/FilterBar.tsx`](src/components/FilterBar.tsx) | Phase, opening family, time class, and `Unsolved only` filters |
| [`src/components/PuzzleQueue.tsx`](src/components/PuzzleQueue.tsx) | Auto-scrolling puzzle queue with solved/revealed status indicators |
| [`public/puzzles.json`](public/puzzles.json) | 60 anonymized, cross-engine-verified Stockfish 19 practice puzzles |

## Scripts

```powershell
npm ci
npm run dev        # local Vite dev server
npm run typecheck  # strict TypeScript check (tsc --noEmit)
npm test           # 14 Vitest + React Testing Library tests (including all 60 exported puzzles)
npm run build      # production static bundle (~93 kB gzipped, GitHub Pages ready via base: "./")
```
