# Open and check the Power BI report

[Back to the project](../README.md) · [What the report shows](../docs/power-bi.md)

The finished report is in [`chess-review.pbip`](chess-review.pbip). It is saved as a Power BI project (PBIP), so the model, the measures and the pages are text files that can be followed in Git.

## Open it

You need Power BI Desktop on Windows, and a database filled by the program. See [Set up and test](../docs/setup.md).

1. Open `power-bi/chess-review.pbip`.
2. If your database has another name or server, select **Transform data → Edit parameters**, and change `SqlServer` and `DatabaseName`.
3. Select **Refresh**. If Power BI asks about sign-in, choose **Windows**, and accept an unencrypted local connection.

If Power BI cannot find the server, start LocalDB first:

```powershell
sqllocaldb start MSSQLLocalDB
```

## How the model is built

- **Star schema.** `v_fact_games` has one row for each game. Dates, openings and time classes filter it, in one direction only.
- **Measures.** All measures are in `_Measures`, sorted in folders. The same measures are in [`dax/`](dax/) for reading, and a test checks that they match the model.
- **Texts follow the filters.** Titles, subtitles and the findings on the first page are measures. They change when you choose a time class.
- **Colours and fonts** are in [`theme.json`](theme.json).
- **SQL first.** Sessions, opening groups and time of day are calculated in [`sql/`](sql/).

## Control numbers

These are from my data on 1 January 2027, without filters. Use them to check that a change has not broken anything.

| Page | What | Number |
|---|---|---|
| Overview | Rated games | 8,650 |
| Overview | Score, and expected score | 49.5% and 49.5% |
| Overview | White minus Black | +8.0 pp |
| Openings | White score, and games | 53.5% and 4,336 |
| Openings | Black score, and games | 45.5% and 4,314 |
| Openings | Scotch Game as Black, against my average as Black | −10.7 ±5.1 pp, −30.6 points |
| Openings | Zukertort as White, against my average as White | +3.4 ±2.2 pp, +58.1 points |
| When I play | First game in a session | 2,109 games, 49.6% |
| When I play | Game 11 or later | 2,078 games, 47.4% |
| When I play | After a win, and after a loss | 2,986 and 3,325 games |
| Where games are lost | Sample, and games with a clear first mistake | 500 and 486 |
| Where games are lost | Opening, middlegame, endgame | 44.4%, 50.2%, 5.3% |

## Before you commit

`.gitignore` leaves out the local files from Power BI, such as the saved data. Check that there are no usernames or Windows paths in the changed files.
