# Build the Power BI report

[Back to the project](../README.md) · [What the report shows](../docs/power-bi.md)

This guide builds the report "What can 8,696 games teach me about my chess?" in **Power BI Desktop**, in four parts. After **Part 1** the first page is finished.

The SQL views are already in the local database `ChessReview` on `(localdb)\MSSQLLocalDB`, in the schema `report`. They contain no opponent names, game links or PGN.

The control numbers are from the data I used. Use them to check each visual.

## Before you start

1. Open **Power BI Desktop**.
2. If Power BI cannot find the server, start LocalDB in PowerShell:
   ```powershell
   sqllocaldb start MSSQLLocalDB
   ```
3. Keep `power-bi/dax/measures.dax` open, so you can copy the DAX measures.

## Part 1: Data, model, theme and the *Overview* page (25 to 30 minutes)

### 1.1 Connect to SQL Server

1. Select **Home → Get data → SQL Server**.
2. Fill in:
   - **Server:** `(localdb)\MSSQLLocalDB`
   - **Database (optional):** `ChessReview`
   - **Data Connectivity mode:** **Import**
3. Select **OK**. If it asks you to sign in, choose **Windows → Use my current credentials → Connect**. If it asks about encryption, select **OK** for an unencrypted local connection.
4. In **Navigator**, tick these five views under `ChessReview`:
   - `report.v_fact_games`
   - `report.v_dim_date`
   - `report.v_dim_opening`
   - `report.v_dim_time_class`
   - `report.v_data_quality` *(optional, a small table of excluded games)*
5. Select **Load**.

*Why:* Import loads the 8,696 rows into Power BI's memory. Filters respond at once, and the report opens without using the database.

### 1.2 Check the relationships

1. Open **Model view**.
2. Check that these three one-to-many (`1:*`) relationships exist, or create them in **Home → Manage relationships → New relationship**. All must have **Cross-filter direction = Single**:
   - `report v_dim_date[date_key]` (`1`) → `report v_fact_games[date_key]` (`*`)
   - `report v_dim_opening[opening_key]` (`1`) → `report v_fact_games[opening_key]` (`*`)
   - `report v_dim_time_class[time_class_key]` (`1`) → `report v_fact_games[time_class_key]` (`*`)
3. `report v_data_quality` should have **no** relationship. It is already summarised.
4. Right-click `report v_dim_date` → **Mark as date table → Mark as date table**, choose `calendar_date`, and select **OK**.

*Why:* A star schema with filters in one direction makes the DAX predictable. The date table makes Power BI handle dates correctly.

### 1.3 Sort the text columns

Open **Table view** and set **Column tools → Sort by column**:

| Table | Column | Sort by |
|---|---|---|
| `report v_dim_time_class` | `time_class` | `sort_order` |
| `report v_dim_date` | `weekday_name` | `weekday_number` |
| `report v_dim_date` | `year_month` | `year_month_sort` |
| `report v_dim_date` | `month_name` | `month_number` |
| `report v_fact_games` | `time_of_day_bucket` | `time_of_day_sort` |
| `report v_fact_games` | `session_game_bucket` | `session_game_bucket_sort` |
| `report v_fact_games` | `previous_outcome_in_session` | `previous_outcome_sort` |
| `report v_fact_games` | `mistake_phase` | `mistake_phase_sort` |
| `report v_fact_games` | `mistake_clock_bucket` | `mistake_clock_bucket_sort` |

*Why:* Without this, Power BI sorts text alphabetically, such as `Friday, Monday, Saturday` and `Game 1, Game 11+, Game 2`.

### 1.4 Add the theme

1. Go back to **Report view**.
2. Select **Design → Import theme**. In older versions it is **View → Themes → Browse for themes**.
3. Choose `power-bi/theme.json` and select **Open**.

*Why:* The theme gives all pages the same colours and contrast, without adjusting each chart.

### 1.5 Add the DAX measures

1. Select **Home → Enter data**.
2. Write `_Measures` in **Name**, and select **Load**.
3. Add all **57** measures in one of two ways:
   - **All at once:** Open **TMDL view**, paste `power-bi/dax/measures.tmdl` and select **Apply**. The number formats are included.
   - **One by one:** Right-click `_Measures` → **New measure**, and paste from `power-bi/dax/measures.dax`. Set the number format in **Measure tools → Format** (`#,0`, `0.0%`, `+0.0;-0.0;0.0`, `+0.0" pp";-0.0" pp";0.0" pp"`).
4. Right-click `Column1` in `_Measures` → **Hide in report view**. The table then gets a calculator icon and moves to the top.

*Why:* The measures are easier to find when they are in one table.

### 1.6 Build page 1: *Overview*

1. Rename `Page 1` to `Overview`.
2. Add a text box at the top (**Insert → Text box**):
   - Title (18 pt Semibold): `What can 8,696 games teach me about my chess?`
   - Subtitle (10 pt, dark grey): `Rated standard chess games (8,650 included; 46 excluded: 33 unrated, 12 needs review, 1 both).`
3. Add a **slicer** at the top right:
   - Drag `report v_dim_time_class[time_class]` to **Field**.
   - Choose **Format your visual → Slicer settings → Style → Tile**. It shows `Rapid`, `Blitz`, `Bullet` and `Daily` as buttons.
4. Add six **cards** under the title. Without a filter they show:

   | Measure | Control number |
   |---|---|
   | `_Measures[Games]` | `8,650` |
   | `_Measures[Score %]` | `49.5%` |
   | `_Measures[Expected Score (Elo) %]` | `49.5%` |
   | `_Measures[Score vs Expected (pp)]` | `-0.0 pp` |
   | `_Measures[White - Black Gap (pp)]` | `+8.0 pp` (White `53.5%`, Black `45.5%`) |
   | `_Measures[Latest Rating (Card)]` | `Select 1 class`, and `1,177` when you choose **Rapid** |

5. **Chart 1 (left): Rating over time (Line chart)**
   - **X-axis:** `report v_dim_date[year_month]`
   - **Y-axis:** `_Measures[Avg Rating]`
   - **Legend:** `report v_dim_time_class[time_class]`
   - **Title:** `Rating progression by time class (separate scales — never blended)`
   - *Check:* With `Rapid` selected, the line peaks at about `1,313` and ends at `1,177`.
6. **Chart 2 (right): Summary by time class (Table)**
   - **Columns:** `report v_dim_time_class[time_class]`, `_Measures[Games]`, `_Measures[Score %]`, `_Measures[Expected Score (Elo) %]`, `_Measures[Latest Rating]`, `_Measures[Peak Rating]`
   - **Title:** `Performance and ratings by time class`
   - *Control numbers:*

   | Time class | Games | Score | Expected | Latest rating | Peak rating |
   |---|---:|---:|---:|---:|---:|
   | `Rapid` | 5,987 | 49.9% | 50.0% | 1,177 | 1,313 |
   | `Blitz` | 2,219 | 48.1% | 48.2% | 1,012 | 1,218 |
   | `Bullet` | 434 | 49.8% | 49.7% | 865 | 1,159 |
   | `Daily` (only 10 games) | 10 | 80.0% | 72.6% | 1,233 | 1,233 |

7. **Chart 3 (bottom): Games per year (Clustered column chart)**
   - **X-axis:** `report v_dim_date[calendar_year]`
   - **Y-axis:** `_Measures[Games]`
   - **Legend:** `report v_dim_time_class[time_class]`
   - **Title:** `Rated games played per year (2013–2026)`

*Why:* The first page shows how many games there are, which ones are left out, and how the score compares with the ratings. Ratings from different time classes are never mixed.

Save the file now. See 4.1 for the format.

## Part 2: The *Openings* page (20 minutes)

1. Add a page with **`+`** and name it `Openings`.
2. Copy the slicer from *Overview*. Select **Sync** to use the same filter on both pages, or **Don't sync** to filter them separately.
3. Add a text box at the top:
   - Title: `Opening performance by color (minimum 50 games)`
   - Subtitle: `Named families cover 95.3% of rated games; 4.7% (408 games) fall into Other / Unclassified. White's first-move advantage explains part of the White–Black gap.`
4. Add three small cards:
   - `_Measures[White Score %]` → `53.5%` (4,336 games)
   - `_Measures[Black Score %]` → `45.5%` (4,314 games)
   - `_Measures[Unclassified Opening %]` → `4.7%`
5. **Left chart: Best and worst openings as White (Clustered bar chart)**
   - **Y-axis:** `report v_dim_opening[opening_family]`
   - **X-axis:** `_Measures[Score % (Min 50 Games)]`
   - **Tooltips:** `_Measures[Games]`, `_Measures[Score vs Expected (Min 50)]`, `_Measures[Win %]`, `_Measures[Loss %]`
   - **Filters on this visual:** `report v_fact_games[player_color]` **is `White`**, and `report v_dim_opening[is_classified]` **is `True`**
   - Select `...` → **Sort axis → `Score % (Min 50 Games)` → Sort descending**.
   - Turn on **Format your visual → Data labels**. Add a line at 50% in the **Analytics pane → Constant line → Value = `0.50`**.
   - *Control numbers, with 8 openings and no time class selected:*

   | Opening | Score | Games | Against expected |
   |---|---:|---:|---:|
   | `Queen's Pawn (Zukertort)` | 57.6% | 1,692 | +7.2 pp |
   | `London System` | 53.8% | 593 | +4.0 pp |
   | `Englund Gambit` | 43.3% | 321 | -6.3 pp |
   | `King's Pawn (Misc)` | 39.8% | 59 | |

6. **Right chart: Best and worst openings as Black (Clustered bar chart)**
   - Use the same settings, but filter `report v_fact_games[player_color]` **is `Black`**.
   - *Control numbers, with 22 openings and no time class selected:*

   | Opening | Score | Games | Against expected |
   |---|---:|---:|---:|
   | `Van 't Kruijs Opening` | 55.3% | 103 | |
   | `Queen's Pawn (Other)` | 55.0% | 372 | |
   | `London System` | 53.9% | 204 | |
   | `Italian Game` | 45.0% | 887 | -4.6 pp |
   | `Scotch Game` | 34.3% | 286 | -14.6 pp |
   | `Bishop's Opening` | 33.7% | 175 | |
   | `King's Gambit` | 33.1% | 71 | |
   | `Nimzowitsch Defense` | 33.0% | 103 | |

*Why:* White and Black are shown apart, openings with fewer than 50 games are hidden, and the number of games is always visible. This avoids conclusions from a few lucky games.

## Part 3: The *When I play* page (20 minutes)

1. Add a page and name it `When I play`.
2. Add a text box:
   - Title: `When I play — Norwegian local time (CET/CEST) and 30-minute sessions`
   - Subtitle: `Shows score and game volume side by side. Score after a loss (48.8%) and after a win (49.9%) are nearly identical.`
3. Charts 1 to 3 are of the type **Line and clustered column chart**. All use `_Measures[Games]` as **Column y-axis** and `_Measures[Score %]` as **Line y-axis**:

   | Chart | X-axis | Title |
   |---|---|---|
   | 1, top left | `report v_fact_games[local_hour]` | `Games and score by hour of day (Oslo time)` |
   | 2, top right | `report v_dim_date[weekday_name]` | `Games and score by weekday` |
   | 3, bottom left | `report v_fact_games[session_game_bucket]` | `Score by game number within a session (>30 min gap starts a new session)` |

   For fewer columns in chart 1, use `report v_fact_games[time_of_day_bucket]` instead.

   *Control numbers:*

   | Time of day | Score | Games |
   |---|---:|---:|
   | `Night (00-05)` | 50.4% | 2,053 |
   | `Morning (06-11)` | 51.7% | 1,377 |
   | `Afternoon (12-17)` | 49.2% | 2,444 |
   | `Evening (18-23)` | 48.0% | 2,776 |

   | Weekday | Score | Games |
   |---|---:|---:|
   | `Monday` | 49.1% | 1,395 |
   | `Tuesday` | 49.1% | 1,526 |
   | `Wednesday` | 49.2% | 1,387 |
   | `Thursday` | 50.2% | 1,247 |
   | `Friday` | 50.9% | 1,012 |
   | `Saturday` | 51.0% | 1,005 |
   | `Sunday` | 47.1% | 1,078 |

   | Game in session | Score | Games |
   |---|---:|---:|
   | `Game 1` | 50.3% | 2,262 |
   | `Game 2` | 48.8% | 1,263 |
   | `Game 3` | 50.3% | 821 |
   | `Game 4-5` | 50.1% | 1,002 |
   | `Game 6-10` | 50.9% | 1,339 |
   | `Game 11+` | 47.4% | 1,963 |

4. **Chart 4 (bottom right): Score after the previous game (Clustered bar chart or Table)**
   - **Y-axis:** `report v_fact_games[previous_outcome_in_session]`
   - **X-axis:** `_Measures[Score %]`
   - **Tooltips:** `_Measures[Games]`, `_Measures[Score vs Expected (pp)]`
   - **Title:** `Score by previous game result in same session`
   - *Control numbers:*

   | Previous game | Score | Games |
   |---|---:|---:|
   | `First in session` | 50.3% | 2,262 |
   | `After Win` | 49.9% | 2,918 |
   | `After Draw` | 46.3% | 216 |
   | `After Loss` | 48.8% | 3,254 |

   Do not call this chart "Tilt after losses". The difference between a win and a loss is only 1.1 percentage points.

*Why:* The columns show how many games each score is based on, so small groups are easy to spot.

## Part 4: Save the project, and the *Where games are lost* page (10 minutes)

### 4.1 Save as a Power BI project

1. Select **File → Options and settings → Options**.
2. If your version has it under **GLOBAL → Preview features**, tick **Power BI Project (.pbip) save option** and select **OK**. Restart Power BI Desktop if it asks.
3. Select **File → Save as**, and open the `power-bi/` folder in the project.
4. Choose **Power BI Project files (*.pbip)** as the type, name it `chess-review` and select **Save**.

*Why:* PBIP saves the model, the measures and the report as text (TMDL and JSON). Changes can be followed in Git, unlike in a `.pbix` file.

### 4.2 Check before you commit

- `.gitignore` leaves out Power BI's local files (`cache.abf`, `localSettings.json`, `*.pbix`).
- Look through `power-bi/chess-review.SemanticModel/definition/expressions.tmdl` and `tables/*.tmdl`. The server name `(localdb)\MSSQLLocalDB` is fine, but there should be no usernames, Windows paths or exported data.

### 4.3 Page 4: *Where games are lost*

This page is already in `power-bi/chess-review.pbip`. It uses a sample of 500 of my 4,226 rated losses, drawn in proportion to each time class. The margin of error is ±4.1 percentage points at 95% confidence. This command makes the same selection:

```powershell
.\.venv\Scripts\python.exe -m chess_review --skip-sync --analyze --stratified --limit 500 --depth 12 --workers 8 --verbose
```

*Control numbers:*

- **Cards:** `500` losses, `44.4%` in the opening (moves 1–10), `50.2%` in the middlegame, `5.3%` in the endgame, and `7m 20s` left on the clock on average.
- **Phase:** 486 of the games have a clear first big mistake, and 14 were lost gradually. 94.7% of the first big mistakes came before the endgame, and cost 35.2 percentage points of winning chance on average. With Black, 52.5% came in the opening, against 35.5% with White.
- **Clock:** 92.4% (449 of 486) came with more than two minutes left, 70.4% with five minutes or more, and 1.4% with under 30 seconds.
- **Openings with at least 10 mistakes:** `Bishop's Opening` (80.0%), `Italian Game` (62.1%) and `Scotch Game` (61.9%) have the first big mistake in moves 1–10 most often. `London System` has 17.9%.

The first big mistake is not always the one that decided the game. [The report page](../docs/power-bi.md) explains the difference.

Select **Home → Refresh** after new analyses to update the numbers.
