# The practice page

[Back to the project](../README.md) · [Open the page](https://kristofferm1996.github.io/chess-review/)

A chess board where you look for a better move than the one I played. It is written in React and TypeScript, and has 60 positions from games I lost.

- **The positions are anonymous.** `python -m chess_review --export-puzzles web/public/puzzles.json --limit 60` checks every position and move, and leaves out usernames, links and game files.
- **Move pieces** by clicking or dragging. Stockfish's move is accepted, and so are moves that are about as good. Afterwards, compare the moves with arrows, play through the better line, or see what happened in the game.
- **Filter** by phase, opening and time control. Progress is saved in the browser, and positions you missed come back after one day, then after longer breaks.
- **Keyboard:** `←` and `→` change puzzle, `Enter` goes on after solving, `H` gives a hint, `R` resets and `F` turns the board.

## Files

| File | Responsibility |
|---|---|
| [`src/chess/puzzleEngine.ts`](src/chess/puzzleEngine.ts) | Pure `chess.js` move validation, PV playback, evaluation from my side, material balance, and filtering |
| [`src/chess/pieces.tsx`](src/chess/pieces.tsx) | Self-contained Staunton SVG chess piece vectors (zero external asset requests) |
| [`src/hooks/usePuzzleProgress.ts`](src/hooks/usePuzzleProgress.ts) | Persistent `localStorage` solved/revealed state, first-try accuracy, streaks and when to repeat a position |
| [`src/components/ChessBoard.tsx`](src/components/ChessBoard.tsx) | Interactive 8×8 board, legal move indicators, SVG arrows, and accessible promotion modal |
| [`src/components/CoachPanel.tsx`](src/components/CoachPanel.tsx) | Feedback callouts, 3-mode post-move inspection, clickable SAN variation chips, and controls |
| [`src/components/EvalBar.tsx`](src/components/EvalBar.tsx) | Orientation-aware Stockfish evaluation bar (supports `#-N` / `+#N` forced mates) |
| [`src/components/FilterBar.tsx`](src/components/FilterBar.tsx) | Phase, opening family, time class, and `Unsolved only` and `To repeat` filters |
| [`src/components/PuzzleQueue.tsx`](src/components/PuzzleQueue.tsx) | Auto-scrolling puzzle queue with solved/revealed status indicators |
| [`public/puzzles.json`](public/puzzles.json) | 60 anonymized practice puzzles, checked with Stockfish 19 at depth 20 |

## Commands

```powershell
npm ci
npm run dev        # local Vite dev server
npm run typecheck  # check the types
npm test           # Vitest and React Testing Library, including all 60 exported puzzles
npm run build      # the files for GitHub Pages
npm run test:e2e   # Playwright in your installed Chrome, desktop and phone size
```
