# Chess Review

[![Tests](https://github.com/KristofferM1996/chess-review/actions/workflows/ci.yml/badge.svg)](https://github.com/KristofferM1996/chess-review/actions/workflows/ci.yml)

**I have played 8,696 chess games online. This project finds my first big mistake in the games I lose, and shows what keeps costing me points.**

It fetches my games from Chess.com, analyses losses with the chess engine Stockfish, and sends the first big mistake to Lichess, where I can go through it on a board. A Power BI report looks at all the games together.

## [Find the better move in your browser](https://kristofferm1996.github.io/chess-review/)

[![The practice page shows the move I played in red and the better move in green](docs/images/practice-trainer.png)](https://kristofferm1996.github.io/chess-review/)

`Python` · `T-SQL` · `Azure Functions` · `Azure SQL` · `Key Vault` · `Bicep` · `Power BI` · `DAX` · `React` · `TypeScript`

## What I learned about my chess

- **The Scotch Game costs me the most with Black.** In 286 games I scored 30.6 points less than I usually do with Black. With White it is the Englund Gambit, with 32.4 points less in 321 games.
- **Time pressure is rarely the reason.** In a sample of 500 lost games, 92% of the first big mistakes came with more than two minutes left.
- **The first big mistake is rarely the whole story.** 44% of them came in the first ten moves, but only about a third decided the game. In the rest, I either got back into it or was already struggling. [I checked this](chess_review/turning_point.py) by following every game to the end.
- **I found no sign that a loss makes me play worse.** When I keep playing, my results after a loss are almost the same as after a win.

[![The openings page in Power BI compares each opening with my average for the same colour](docs/images/openings.png)](docs/power-bi.md)

[See all four pages of the report](docs/power-bi.md)

## How it works

```mermaid
flowchart LR
    A[Chess.com] --> B[Python]
    B <--> C[Stockfish]
    B <--> D[(SQL)]
    B --> E[Lichess]
    D --> F[Power BI]
    D --> G[Practice page]
```

1. **Fetch** new games from Chess.com, and check each one before it is saved.
2. **Analyse** lost games, and find my first big mistake.
3. **Send** the mistake to a private study on Lichess, with the better move.
4. **Compare** the database with Chess.com and Lichess, and report anything that differs.

It runs on my PC, or every night in Azure.

## Choices worth explaining

- **No duplicates on Lichess.** If the answer gets lost, I cannot know if the mistake was saved. The program therefore reads what is already there before it sends anything again.
- **Not every bad move matters.** A weak move in a game that is already lost changes little. The program looks at how much the chance of winning falls, not only at the engine's score.
- **No passwords or storage keys in the settings.** In Azure, the program uses its own identity for the database, the storage and Key Vault, where the Lichess key is.
- **Openings are compared with the same colour.** White scores better than Black in chess. Without this, every opening with Black would look too bad.
- **Openings are ranked by total cost.** A bad result in a rare opening costs less than a small weakness in one I meet all the time.
- **My opponents are left out.** Their names, the game links and the full games never reach Power BI or the practice page.

## Read more

| Page | What it covers |
|---|---|
| [Power BI report](docs/power-bi.md) | All four pages, with numbers and sample sizes |
| [Design](docs/design.md) | Each step, the technical choices and the files |
| [Data model](docs/data-model.md) | Tables, star schema and definitions |
| [Azure](docs/azure-architecture.md) | Resources, costs, deployment and how to delete everything |
| [Set up and test](docs/setup.md) | How to run it with your own games |

## Where the numbers come from

| | |
|---|---|
| **Date** | 1 January 2027 |
| **Games** | 8,696 in total, and 8,650 rated games in the report |
| **Engine** | Stockfish 19, depth 12 for the analysis and depth 20 for the practice page |
| **A big mistake** | Costs at least two pawns and 15 percentage points of winning chance |
| **The calculations** | [The games](power-bi/sql/005_v_fact_games.sql), [the measures](power-bi/dax/measures.dax) and [the move that decided the game](chess_review/turning_point.py) |

## Limits

- The mistakes come from a random sample of 500 of my 4,227 rated losses, not from all of them.
- A game counts as decided when my winning chance falls below 40% and never comes back. Other limits give similar answers, but not exactly the same.
- The report shows how uncertain each number is. I compare about 30 openings at once, so one or two can stand out by chance.
- Chess.com gives ratings after each game, not before. That makes the cost of an opening slightly too low.
- The nightly run in Azure is new. The first full run worked, but it does not have a long history yet.
- Azure runs on a free trial, so the nightly run stops when the trial ends.
- New games can take up to a day to appear in Chess.com's API.

The code was written with AI coding agents. [MIT licence](LICENSE). Not connected to Chess.com or Lichess.
