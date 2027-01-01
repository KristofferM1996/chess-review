# The Power BI report

[Back to the project](../README.md)

The report is saved as a [Power BI project](../power-bi/chess-review.pbip), so the changes can be followed in Git. It reads [views](data-model.md) without usernames, links or game files.

## What it shows

Based on 8,650 rated games, and 500 losses analysed with Stockfish 19. "Expected" is the score my rating predicts against each opponent. The numbers after ± are 95% margins: a difference smaller than the margin can be chance.

| Question | Answer |
|---|---|
| **Do my ratings fit my results?** | Yes. I scored 49.5%, and 49.5% was expected |
| **Which openings cost the most?** | With Black, the Scotch Game: 30.6 points less than my average as Black in 286 games (−10.7 ±5.1 percentage points). With White, the Englund Gambit: 32.4 less in 321 games (−10.1 ±5.1) |
| **Which openings go best?** | The Zukertort with White: 58.1 points more than my average as White in 1,692 games (+3.4 ±2.2). With Black, the Queen's Pawn (Other): 30.4 more in 372 games (+8.2 ±4.7) |
| **Does the time of day matter?** | Maybe a little. Measured against expected, mornings were 3.4 ±3.0 percentage points better than evenings. That is close to what chance can give |
| **Do I play worse after a loss?** | I found no sign of it. I scored 0.2 ±1.6 points below expected after a loss, and 0.4 ±1.7 above after a win |
| **When do I make the first big mistake?** | 44.4% came in the first ten moves, 50.2% in the middlegame and 5.3% in the endgame |
| **Is time the reason?** | Rarely. 92.4% of the first big mistakes came with more than two minutes left. Two minutes is a lot in blitz, so I also looked at the share of the starting time: less than a quarter was left in 0.3% of the rapid games, 1.6% of blitz and 16.7% of bullet |

## 1. Overview

![Overview page](images/overview.png)

## 2. Openings

Only openings with at least 50 games. White scores better than Black in chess, so each opening is compared with my average for the same colour. Otherwise, every opening with Black would look worse than it is.

I compare about 30 openings at once, so one or two can look clear by chance. The Scotch Game and the Zukertort have the most games behind them.

![Openings page](images/openings.png)

## 3. When I play

![When I play page](images/when-i-play.png)

## 4. Where games are lost

![Where games are lost page](images/where-games-are-lost.png)

**How to read this page:** It shows the *first* major mistake in each game, which naturally comes early. It is not always the one that decided the game. [A separate check](../chess_review/turning_point.py) followed the same 500 games to the end and found the last move where I still had a playable position:

| Playable means a winning chance of at least | First mistake decided it | Opening | Middlegame | Endgame | More than 2 min left |
|---|---:|---:|---:|---:|---:|
| 30% | 31% | 19% | 62% | 19% | 86% |
| 40% | 34% | 23% | 60% | 17% | 87% |
| 50% | 28% | 26% | 58% | 16% | 87% |

Games that were still playable at the end are not counted, for example when I lost on time in an even position. That is 29, 27 and 21 games.

The middlegame decides most of my losses. The result about time holds, but the opening matters less than the first mistakes suggest.

**I make big mistakes when I win, too.** I also analysed my latest 200 wins and 100 draws. I made at least one big mistake in 157 of the wins (79%) and 95 of the draws, against 486 of the 500 losses (97%). These are my newest games and not a random sample, so they are not in the report.
