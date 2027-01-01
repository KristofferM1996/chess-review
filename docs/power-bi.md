# The Power BI report

[Back to the project](../README.md)

Built as a Git-friendly Power BI Project ([power-bi/chess-review.pbip](../power-bi/chess-review.pbip)) on top of privacy-filtered `report.*` star-schema T-SQL views ([docs/data-model.md](data-model.md)). No opponent usernames, game URLs, or PGNs ever enter Power BI.

### Key findings from `8,650` rated games & `500` Stockfish 19 losses

| Question | Verified evidence (`n`, Elo-adjusted) | Takeaway |
|---|---|---|
| **Is the rating calibrated?** | `49.5%` actual vs. `49.5%` Elo expected (`-0.0 pp`); Rapid `5,987`, Blitz `2,219`, Bullet `434` *(Daily `n = 10` excluded from trend unless selected)* | Ratings are accurately calibrated; deviations by opening or time of day reflect genuine strengths/weaknesses. |
| **Which openings cost the most points?** | As Black: **Scotch Game** (`-14.6 pp`, `n = 286`, **`-41.6 net pts`**) and **Italian Game** (`-4.6 pp`, `n = 887`, **`-40.4 net pts`**) cost ~4× more total points than King's Gambit (`-10.8 pts`); as White, **Zukertort** adds **`+121.6 pts`** (`+7.2 pp`, `n = 1,692`) | Prioritizing by `Net Points = (Actual − Elo) × Games` highlights high-volume Black `1.e4` replies immediately. |
| **Does time of day or tilt matter?** | Elo-adjusted: **Morning (06–11)** beats **Evening (18–23)** by **`+3.4 pp`**; **Game 11+** drops to `47.4%`; **After Loss** (`-0.4 pp`, `n = 3,254`) ≈ **After Win** (`+0.2 pp`, `n = 2,918`) | Evenings are slightly weaker, but there is no clear sign of fatigue in long sessions, and **no tilt signal after losses**. |
| **Where & why are games actually lost?** | Stockfish 19 (`n = 500` stratified): **`94.7%`** of **first** major mistakes happen pre-endgame (`50.2%` middlegame, `44.4%` moves 1–10, `5.3%` endgame); **`92.4%`** happen with **>2 min left** (`70.4%` with `5m+`, only `1.4%` under `30s`) | The first mistake is **rarely made in time trouble** — and `62%–80%` of sampled Scotch, Italian, and Bishop's losses have it in moves 1–10. It is not always what decided the game, see page 4 below. |

### 1. Overview — Volume, Elo calibration, rating trajectory & data hygiene
![Overview page](images/overview.png)

### 2. Openings — Diverging Elo gap and `Net Points` impact prioritization (min. 50 games)
![Openings page](images/openings.png)

### 3. When I play — Oslo local time (CET/CEST), 30-minute sessions & Elo-adjusted tilt check
![When I play page](images/when-i-play.png)

### 4. Where games are lost — Stockfish 19 diagnostics (`n = 500` stratified random losses)
![Where games are lost page](images/where-games-are-lost.png)

**How to read this page:** It shows the *first* major mistake in each game, which naturally comes early. An earlier version of the report, shown in the picture, calls it the decisive one. [A later check](../chess_review/turning_point.py) followed the same 500 games to the end and found the last move where I still had a playable position:

| Playable means a winning chance of at least | First mistake decided it | Opening | Middlegame | Endgame | More than 2 min left |
|---|---:|---:|---:|---:|---:|
| 30% | 31% | 20% | 60% | 19% | 84% |
| 40% | 33% | 24% | 58% | 18% | 85% |
| 50% | 27% | 27% | 56% | 17% | 85% |

The middlegame decides most of my losses. The result about time holds, but the opening matters less than the first mistakes suggest.
