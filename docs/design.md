# How Chess Review works

[Back to the project](../README.md)

## What it does

1. **Fetches my games** from Chess.com, one month at a time. A month that has not changed is skipped, and temporary errors are tried again.
2. **Checks each game** with `python-chess`. The result from Chess.com must match the game file. Unclear games are set aside with a reason.
3. **Saves** the games and the sync status for the month in one database transaction.
4. **Analyses lost games** with Stockfish 19. It records the first big mistake, the phase of the game and the time left on the clock.
5. **Sends the mistake to Lichess** as a chapter in a private study, with a comment and the better line.
6. **Compares** the database with Chess.com and Lichess, and lists anything that does not match.
7. **Prepares views for Power BI** without usernames, links or game files.

```mermaid
flowchart LR
    ChessCom["Chess.com API"] --> Pipeline["Python<br/>on my PC or in Azure Functions"]
    KV["Azure Key Vault<br/>Lichess token"] -. "Managed Identity" .-> Pipeline
    Pipeline <--> SF["Stockfish 19"]
    Pipeline --> SQL["SQL Server or Azure SQL<br/>dbo.* and report.*"]
    Pipeline -- "check first, then send" --> Lichess["Private Lichess study"]
    SQL -- "no usernames, links or PGN" --> PBI["Power BI<br/>4 pages in DAX"]
    SQL -- "60 anonymous positions" --> Web["Practice page<br/>React and TypeScript"]
```

## The problem

- Chess.com archives include unrated, aborted and unclear games, and limit how fast I can ask.
- Stockfish reacts strongly to moves in games that are already decided, which hides the real turning points.
- A Lichess study holds 64 chapters. Lichess has no way to say "this is the same request again", so a lost answer could give a duplicate.
- Chess statistics mislead easily. Ratings from different time controls cannot be averaged, and a low score in an opening I rarely play matters little.

## Choices worth explaining

**A lost answer from Lichess does not create a duplicate.** The program saves `sending` in the database before it sends, and reads the study before it tries again. It looks for the link to the game. This was tested for real: a new and empty database in Azure found the chapter I had sent from my PC, and did not send it again. See [`publisher.py`](../chess_review/publisher.py).

**A full study is expected.** Above 64 chapters, Lichess answers either with an error, or with success and an empty list. The program handles both. It moves on to the next study, or waits if there is none.

**A mistake must cost both pawns and winning chances.** The limits are two pawns (200 centipawns) and 15 percentage points, using the winning-chances formula from Lichess. This removes moves that did not matter because the game was already decided.

**Games and sync status are saved together.** If one game fails, the whole month is rolled back and fetched again next time. Otherwise the month would be marked as done with games missing.

**Azure SQL needs time to wake up.** The free database pauses when it is not used, and the first connection then fails. [`db.py`](../chess_review/db.py) tries again. It signs in with the identity of the app, so there is no database password.

**Sweden instead of Norway.** I checked the subscription before creating anything. The free trial did not allow the service I needed in Norway East, but it did in Sweden Central. Using it kept the spending limit on. See [the Azure setup](azure-architecture.md).

**The rules for the report live in SQL.** Time zones, sessions and opening groups are calculated in [the views](../power-bi/sql/), where they can be tested. Openings are compared with my average for the same colour, and ranked by points won or lost in total. See [the data model](data-model.md).

## The first run in Azure

The run took 3 minutes and 2 seconds.

| Checked | Result |
|---|---|
| Games | 8,696 games from 55 monthly archives. 8,650 rated games in the report view |
| Stockfish | 2 games analysed |
| Lichess | 1 existing chapter found again, 1 new chapter sent, no duplicates |
| Differences between the systems | 0 |
| Passwords | None in the code. The app reads the Lichess token from Key Vault |
| Cost | Spending limit on, and the database pauses when the free amount is used |

After this, the program was set to run every day at 04:00 UTC and analyse up to two games.

## The practice page

**[Find the better move in your browser](https://kristofferm1996.github.io/chess-review/)**

The page has 60 positions from games I lost. It accepts Stockfish's move and any move that is about as good, and tells you if you chose the one I played. Positions you missed come back later. Afterwards you can compare the moves with arrows or play through the better line. It remembers your progress in the browser.

The code is in [`web/`](../web/). The positions are exported without usernames, links or game files, and each one is checked with `python-chess`.

## Limits in detail

- Chess.com can be 12 to 24 hours behind.
- Linux Consumption, the Azure plan I use, is supported until 30 September 2028. The next plan needs a paid subscription.
- Large analyses run on my PC, because Stockfish needs a lot of processor time.
- Some groups are small: 25 bullet games in the sample of 500, and 10 daily games in total. They are marked as small in the report.

## Files

| Path | Contents |
|---|---|
| [`chess_review/`](../chess_review/) | The Python program |
| [`sql/`](../sql/) | Database tables, views and queries |
| [`power-bi/`](../power-bi/) | The report, its SQL views and DAX measures, and [how to open and check it](../power-bi/BUILD.md) |
| [`infra/`](../infra/) | Bicep templates for Azure |
| [`azure_function/`](../azure_function/) | The daily run in Azure |
| [`web/`](../web/) | The practice page |
| [`tests/`](../tests/) | Python tests, including optional tests with a real database and Stockfish |
