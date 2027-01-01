# The Power BI report

[Back to the project](../README.md)

The report is saved as a [Power BI project](../power-bi/chess-review.pbip), so the changes can be followed in Git. It reads [views](data-model.md) without usernames, links or game files.

## What it shows

Based on 8,650 rated games, and 500 losses analysed with Stockfish 19. "Expected" is the score my rating predicts against each opponent.

| Question | Answer |
|---|---|
| **Do my ratings fit my results?** | Yes. I scored 49.5%, and 49.5% was expected |
| **Which openings cost the most?** | With Black, the Scotch Game (41.6 points less than expected in 286 games) and the Italian Game (40.4 less in 887 games). With White, the Zukertort gave 121.6 more than expected in 1,692 games |
| **Does the time of day matter?** | A little. Mornings were 3.4 percentage points better than evenings |
| **Do I play worse after a loss?** | I found no sign of it. I scored 0.4 points below expected after a loss, and 0.2 above after a win |
| **When do I make the first big mistake?** | 44.4% came in the first ten moves, 50.2% in the middlegame and 5.3% in the endgame |
| **Is time the reason?** | Rarely. 92.4% of the first big mistakes came with more than two minutes left |

## 1. Overview

![Overview page](images/overview.png)

## 2. Openings

Only openings with at least 50 games.

![Openings page](images/openings.png)

## 3. When I play

![When I play page](images/when-i-play.png)

## 4. Where games are lost

![Where games are lost page](images/where-games-are-lost.png)

**How to read this page:** It shows the *first* major mistake in each game, which naturally comes early. It is not always the one that decided the game. [A separate check](../chess_review/turning_point.py) followed the same 500 games to the end and found the last move where I still had a playable position:

| Playable means a winning chance of at least | First mistake decided it | Opening | Middlegame | Endgame | More than 2 min left |
|---|---:|---:|---:|---:|---:|
| 30% | 31% | 20% | 60% | 19% | 84% |
| 40% | 33% | 24% | 58% | 18% | 85% |
| 50% | 27% | 27% | 56% | 17% | 85% |

The middlegame decides most of my losses. The result about time holds, but the opening matters less than the first mistakes suggest.
