# Oppskrift: Bygg Power BI-rapporten «What can 8,696 games teach me about my chess?»

Denne veiledningen tar deg gjennom hele rapporten i **Power BI Desktop** (engelsk brukergrensesnitt) i fire korte økter. Etter **Økt 1** har du allerede en ferdig, ren førsteside med verifiserte tall.

Alt SQL-arbeidet er allerede lagt inn i din lokale database `ChessReview` på `(localdb)\MSSQLLocalDB` under skjemaet `report` (uten motspillernavn, parti-URL-er eller PGN).

---

## Før du starter (1 minutt)

1. Åpne **Power BI Desktop**.
2. Pass på at LocalDB kjører (hvis Power BI ikke finner serveren etter at PC-en har stått i ro, kjør denne linjen i PowerShell):
   ```powershell
   sqllocaldb start MSSQLLocalDB
   ```
3. Ha filen `power-bi/dax/measures.dax` åpen ved siden av, så du kan kopiere DAX-målene direkte.

---

## Økt 1: Datakobling, stjernemodell, tema og Side 1 — *Overview* (ca. 25–30 min)

### Steg 1.1 — Koble til lokal SQL Server med Import
1. Klikk **Home → Get data → SQL Server**.
2. Fyll inn:
   - **Server:** `(localdb)\MSSQLLocalDB`
   - **Database (optional):** `ChessReview`
   - **Data Connectivity mode:** velg **Import**.
3. Klikk **OK**. *(Hvis den spør om pålogging: velg **Windows → Use my current credentials → Connect**. Hvis den spør om kryptering lokalt: klikk **OK** for ukryptert lokal tilkobling.)*
4. I **Navigator**-vinduet huker du av disse **fem** visningene under `ChessReview`:
   - `report.v_fact_games`
   - `report.v_dim_date`
   - `report.v_dim_opening`
   - `report.v_dim_time_class`
   - `report.v_data_quality` *(valgfri liten oversiktstabell for datakvalitet/utelatte partier)*
5. Klikk **Load**.

*Hvorfor:* Import-modus laster de 8 696 radene inn i Power BIs raske minnemotor (VertiPaq), slik at alt filtreres øyeblikkelig og rapporten kan åpnes uten å belaste SQL-databasen hele tiden.

### Steg 1.2 — Sjekk relasjoner i stjernemodellen
1. Klikk på **Model view** (ikonet nederst i venstre marg).
2. Kontroller (eller lag via **Home → Manage relationships → New relationship**) at du har nøyaktig disse **tre** en-til-mange (`1:*`) relasjonene, alle med **Cross-filter direction = Single** (pil fra dimensjon til faktum):
   - `report v_dim_date[date_key]` (`1`) → `report v_fact_games[date_key]` (`*`)
   - `report v_dim_opening[opening_key]` (`1`) → `report v_fact_games[opening_key]` (`*`)
   - `report v_dim_time_class[time_class_key]` (`1`) → `report v_fact_games[time_class_key]` (`*`)
3. `report v_data_quality` skal **ikke** ha noen relasjon — den er en ferdig aggregert kontrollvisning.
4. Høyreklikk på tabellen `report v_dim_date` → **Mark as date table → Mark as date table**, velg kolonnen `calendar_date`, og klikk **OK**.

*Hvorfor:* En ren stjernemodell med enveis-filtre gir forutsigbar DAX uten tvetydige filterveier, og «Mark as date table» sikrer korrekt datohåndtering.

### Steg 1.3 — Sett riktig sortering på tekstkolonner
Klikk **Table view** (midterste ikon i venstre marg) og sett **Column tools → Sort by column** for disse kolonnene:
- I `report v_dim_time_class`: klikk `time_class` → **Sort by column → `sort_order`**
- I `report v_dim_date`: klikk `weekday_name` → **Sort by column → `weekday_number`**
- I `report v_dim_date`: klikk `year_month` → **Sort by column → `year_month_sort`**
- I `report v_dim_date`: klikk `month_name` → **Sort by column → `month_number`**
- I `report v_fact_games`: klikk `time_of_day_bucket` → **Sort by column → `time_of_day_sort`**
- I `report v_fact_games`: klikk `session_game_bucket` → **Sort by column → `session_game_bucket_sort`**
- I `report v_fact_games`: klikk `previous_outcome_in_session` → **Sort by column → `previous_outcome_sort`**
- I `report v_fact_games`: klikk `mistake_phase` → **Sort by column → `mistake_phase_sort`**
- I `report v_fact_games`: klikk `mistake_clock_bucket` → **Sort by column → `mistake_clock_bucket_sort`**

*Hvorfor:* Uten «Sort by column» sorterer Power BI tekst alfabetisk (`Friday, Monday, Saturday…` og `Game 1, Game 11+, Game 2…`) i stedet for naturlig rekkefølge.

### Steg 1.4 — Legg til temafilen
1. Gå tilbake til **Report view** (øverste ikon i venstre marg).
2. Klikk **Design → Import theme** *(i eldre versjoner: **View → Themes → Browse for themes**)*.
3. Velg filen `power-bi/theme.json` i prosjektmappen din og klikk **Open**.

*Hvorfor:* En egen temafil sikrer dempet fargepalett, god kontrast og likt uttrykk på alle sider uten manuell finjustering på hver enkelt graf.

### Steg 1.5 — Lag måltabellen `_Measures` og legg inn DAX-målene
1. Klikk **Home → Enter data**.
2. Nederst i **Name**, skriv `_Measures` og klikk **Load**.
3. Du har to måter å legge inn alle **57** DAX-målene på:
   - **Raskest (TMDL View):** Åpne **TMDL view** i venstre marg, lim inn hele `power-bi/dax/measures.tmdl` og klikk **Apply** (da får hvert mål riktig tallformat automatisk).
   - **Manuelt ett og ett:** Høyreklikk `_Measures` → **New measure**, lim inn fra `power-bi/dax/measures.dax` og sett tallformatet under **Measure tools → Format** (`#,0`, `0.0%`, `+0.0;-0.0;0.0`, `+0.0" pp";-0.0" pp";0.0" pp"`).
4. Når du har lagt inn målene, høyreklikk på `Column1` inne i `_Measures` → **Hide in report view** (da får `_Measures` kalkulator-ikon og legger seg øverst).

*Hvorfor:* En samlet måltabell gjør modellen ryddig og enkel å forklare når en intervjuer åpner Power BI-prosjektet.

### Steg 1.6 — Bygg Side 1: *Overview*
1. Gi sidefanen nederst navnet `Overview` (dobbeltklikk på `Page 1`).
2. Legg inn en tekstboks øverst (**Insert → Text box**):
   - Tittel (18 pt Semibold): `What can 8,696 games teach me about my chess?`
   - Undertittel (10 pt, mørk grå): `Rated standard chess games (8,650 included; 46 excluded: 33 unrated, 12 needs review, 1 both).`
3. **Tidsklasse-filter (Slicer)** øverst til høyre:
   - Klikk **Visualizations → Slicer**.
   - Dra `report v_dim_time_class[time_class]` til **Field**.
   - Under **Format your visual → Slicer settings → Style**, velg **Tile** (gir rene knapper: `Rapid`, `Blitz`, `Bullet`, `Daily`).
4. **KPI-rad (6 stk. Card-visuals)** under tittelen:
   - Kort 1: `_Measures[Games]` → kontrolltall uten filter: **`8,650`**
   - Kort 2: `_Measures[Score %]` → kontrolltall: **`49.5%`**
   - Kort 3: `_Measures[Expected Score (Elo) %]` → kontrolltall: **`49.5%`**
   - Kort 4: `_Measures[Score vs Expected (pp)]` → kontrolltall: **`-0.0 pp`** *(viser at faktisk score matcher Elo-forventningen)*
   - Kort 5: `_Measures[White - Black Gap (pp)]` → kontrolltall: **`+8.0 pp`** *(Hvit `53.5%` mot Svart `45.5%`)*
   - Kort 6: `_Measures[Latest Rating (Card)]` → viser `Select 1 class` uten filter (slik at rating aldri blandes!), og **`1,177`** når du velger **Rapid** i sliceren.
5. **Graf 1 (venstre, hovedgraf): Rating over time (Line chart)**
   - **X-axis:** `report v_dim_date[year_month]` (eller `calendar_date` som måned)
   - **Y-axis:** `_Measures[Avg Rating]`
   - **Legend:** `report v_dim_time_class[time_class]`
   - **Title:** `Rating progression by time class (separate scales — never blended)`
   - *Kontroll:* Velg `Rapid` i sliceren → linjen topper rundt `1,313` og ender på `1,177`.
6. **Graf 2 (høyre): Summary by time class (Table)**
   - **Columns:** `report v_dim_time_class[time_class]`, `_Measures[Games]`, `_Measures[Score %]`, `_Measures[Expected Score (Elo) %]`, `_Measures[Latest Rating]`, `_Measures[Peak Rating]`
   - **Title:** `Performance and ratings by time class`
   - *Kontrolltall i tabellen:*
     - `Rapid`: **`5,987`** | **`49.9%`** | **`50.0%`** | **`1,177`** | **`1,313`**
     - `Blitz`: **`2,219`** | **`48.1%`** | **`48.2%`** | **`1,012`** | **`1,218`**
     - `Bullet`: **`434`** | **`49.8%`** | **`49.7%`** | **`865`** | **`1,159`**
     - `Daily`: **`10`** | **`80.0%`** | **`72.6%`** | **`1,233`** | **`1,233`** *(lite utvalg — kun 10 partier)*
7. **Graf 3 (nederst): Games per year (Clustered column chart)**
   - **X-axis:** `report v_dim_date[calendar_year]`
   - **Y-axis:** `_Measures[Games]`
   - **Legend:** `report v_dim_time_class[time_class]`
   - **Title:** `Rated games played per year (2013–2026)`

*Hvorfor:* Overview gir en rekrutterer hele bildet på 15 sekunder: datagrunnlag, utelatte partier, samlet score mot Elo og ratingutvikling uten å blande tidsklasser.

**Pausepunkt etter Økt 1:** Lagre filen nå (se Steg 4.1 om PBIP-format) — du har allerede en visuell og korrekt førsteside!

---

## Økt 2: Side 2 — *Openings* (ca. 20 min)

1. Klikk **`+`** nederst for å lage en ny side, og gi den navnet `Openings`.
2. Kopier tidsklasse-sliceren fra *Overview* (**Ctrl+C → Ctrl+V**), og klikk **Sync** når Power BI spør om du vil synkronisere sliceren (eller **Don't sync** hvis du vil filtrere hver side uavhengig).
3. Legg inn en liten tekstboks øverst med ærlig kontekst:
   - Tittel: `Opening performance by color (minimum 50 games)`
   - Undertittel: `Named families cover 95.3% of rated games; 4.7% (408 games) fall into Other / Unclassified. White's first-move advantage explains part of the White–Black gap.`
4. **Øverst: to små KPI-kort for farge:**
   - `_Measures[White Score %]` → **`53.5%`** (legg til `_Measures[Games]` filtrert på `White` = **`4,336`** i undertittel/tooltip)
   - `_Measures[Black Score %]` → **`45.5%`** (`4,314` partier)
   - `_Measures[Unclassified Opening %]` → **`4.7%`**
5. **Venstre graf: Best and worst openings as White (Clustered bar chart)**
   - **Y-axis:** `report v_dim_opening[opening_family]`
   - **X-axis:** `_Measures[Score % (Min 50 Games)]`
   - **Tooltips:** `_Measures[Games]`, `_Measures[Score vs Expected (Min 50)]`, `_Measures[Win %]`, `_Measures[Loss %]`
   - **Filters on this visual:**
     - `report v_fact_games[player_color]` **is `White`**
     - `report v_dim_opening[is_classified]` **is `True`**
   - Klikk `...` på grafen → **Sort axis → `Score % (Min 50 Games)` → Sort descending**.
   - Slå på **Format your visual → Data labels → On**, og legg til en vertikal referanselinje på `50%` under **Analytics pane (forstørrelsesglass-ikonet) → Constant line → Value = `0.50`**.
   - *Kontrolltall (uten tidsklassefilter, 8 åpninger vises):*
     - Øverst: `Queen's Pawn (Zukertort)` = **`57.6%`** (`1,692` partier, `+7.2 pp` vs Elo)
     - `London System` = **`53.8%`** (`593` partier, `+4.0 pp` vs Elo)
     - Nederst: `Englund Gambit` = **`43.3%`** (`321` partier, `-6.3 pp` vs Elo) og `King's Pawn (Misc)` = **`39.8%`** (`59` partier)
6. **Høyre graf: Best and worst openings as Black (Clustered bar chart)**
   - Identisk oppsett som hvit, bare bytt visual-filteret til `report v_fact_games[player_color]` **is `Black`**.
   - *Kontrolltall (uten tidsklassefilter, 22 åpninger vises):*
     - Øverst: `Van 't Kruijs Opening` = **`55.3%`** (`103`), `Queen's Pawn (Other)` = **`55.0%`** (`372`), `London System` = **`53.9%`** (`204`)
     - Størst volum: `Italian Game` = **`45.0%`** (`887` partier, `-4.6 pp` vs Elo)
     - Nederst (med stort volum): `Scotch Game` = **`34.3%`** (`286` partier, `-14.6 pp` vs Elo), `Bishop's Opening` = **`33.7%`** (`175`), `King's Gambit` = **`33.1%`** (`71`), `Nimzowitsch Defense` = **`33.0%`** (`103`)

*Hvorfor:* Ved å skille Hvit og Svart, skjule utvalg under 50 partier og alltid vise antall partier i tooltip/tabell unngår du falske konklusjoner fra tilfeldige småutvalg.

---

## Økt 3: Side 3 — *When I play* (ca. 20 min)

1. Lag en ny side og gi den navnet `When I play`.
2. Legg inn en tydelig tittel:
   - Tittel: `When I play — Norwegian local time (CET/CEST) and 30-minute sessions`
   - Undertittel: `Shows score and game volume side by side. Score after a loss (48.8%) and after a win (49.9%) are nearly identical.`
3. **Graf 1 (øverst venstre): Score and volume by hour of day (Line and clustered column chart)**
   - **X-axis:** `report v_fact_games[local_hour]` (0–23, norsk tid med sommertid)
   - **Column y-axis:** `_Measures[Games]`
   - **Line y-axis:** `_Measures[Score %]`
   - **Title:** `Games and score by hour of day (Oslo time)`
   - *(Alternativt, hvis du vil ha færre søyler: bruk `report v_fact_games[time_of_day_bucket]` på X-aksen! Kontrolltall: `Night (00-05)` **`50.4%`** (`2,053`), `Morning (06-11)` **`51.7%`** (`1,377`), `Afternoon (12-17)` **`49.2%`** (`2,444`), `Evening (18-23)` **`48.0%`** (`2,776`).)*
4. **Graf 2 (øverst høyre): Score and volume by weekday (Line and clustered column chart)**
   - **X-axis:** `report v_dim_date[weekday_name]`
   - **Column y-axis:** `_Measures[Games]`
   - **Line y-axis:** `_Measures[Score %]`
   - **Title:** `Games and score by weekday`
   - *Kontrolltall:* `Monday` **`49.1%`** (`1,395`), `Tuesday` **`49.1%`** (`1,526`), `Wednesday` **`49.2%`** (`1,387`), `Thursday` **`50.2%`** (`1,247`), `Friday` **`50.9%`** (`1,012`), `Saturday` **`51.0%`** (`1,005`), `Sunday` **`47.1%`** (`1,078`).
5. **Graf 3 (nederst venstre): Score by game number in session (Line and clustered column chart)**
   - **X-axis:** `report v_fact_games[session_game_bucket]`
   - **Column y-axis:** `_Measures[Games]`
   - **Line y-axis:** `_Measures[Score %]`
   - **Title:** `Score by game number within a session (>30 min gap starts a new session)`
   - *Kontrolltall:* `Game 1` **`50.3%`** (`2,262`), `Game 2` **`48.8%`** (`1,263`), `Game 3` **`50.3%`** (`821`), `Game 4-5` **`50.1%`** (`1,002`), `Game 6-10` **`50.9%`** (`1,339`), `Game 11+` **`47.4%`** (`1,963`).
6. **Graf 4 (nederst høyre): Score after previous game in same session (Clustered bar chart eller Table)**
   - **Y-axis:** `report v_fact_games[previous_outcome_in_session]`
   - **X-axis:** `_Measures[Score %]`
   - **Tooltips:** `_Measures[Games]`, `_Measures[Score vs Expected (pp)]`
   - **Title:** `Score by previous game result in same session`
   - *Kontrolltall:*
     - `First in session`: **`50.3%`** (`2,262` partier)
     - `After Win`: **`49.9%`** (`2,918` partier)
     - `After Draw`: **`46.3%`** (`216` partier)
     - `After Loss`: **`48.8%`** (`3,254` partier)
   - *Viktig ærlighetspunkt:* Ikke kall grafen «Tilt after losses» — forskjellen mellom `After Win` (`49.9%`) og `After Loss` (`48.8%`) er bare `1,1` prosentpoeng. Vis hva dataene faktisk viser, uten å gjette årsaker.

*Hvorfor:* Ved å vise antall partier (søyler) sammen med score (linje) ser leseren umiddelbart hvilke kategorier som har tungt datagrunnlag og hvilke som er små.

---

## Økt 4: Lagre som Power BI-prosjekt (PBIP) og plan for Side 4 (ca. 10 min)

### Steg 4.1 — Slå på PBIP-lagring (engangsinnstilling)
1. Klikk **File → Options and settings → Options**.
2. Under **GLOBAL → Preview features**, huk av for **Power BI Project (.pbip) save option** (hvis den fortsatt står under Preview features i din versjon) og klikk **OK**. *(Start Power BI Desktop på nytt hvis den ber om det.)*
3. Klikk **File → Save as**.
4. Bla til mappen `power-bi/` inne i prosjektmappen din.
5. Under **Save as type**, velg **Power BI Project files (*.pbip)**.
6. Gi filen navnet `chess-review` og klikk **Save**.

*Hvorfor:* PBIP lagrer datamodell, DAX-mål og rapportdefinisjon som rene tekstfiler (TMDL/JSON) som kan versjonskontrolleres i Git og leses i kodegjennomgang, i motsetning til en binær `.pbix`-fil.

### Steg 4.2 — Personvern- og Git-sjekk før du eventuelt committer PBIP senere
- `.gitignore` utelukker allerede lokale Power BI-mellomlagre (`cache.abf`, `localSettings.json`, `*.pbix`).
- **Sjekk alltid** `power-bi/chess-review.SemanticModel/definition/expressions.tmdl` (eller `tables/*.tmdl`) før du legger PBIP i Git: der kan det lokale servernavnet `(localdb)\MSSQLLocalDB` ligge (det er ok hvis du vil dokumentere lokalt oppsett, men pass på at verken personlig brukernavn, Windows-sti eller eksporterte data er med).

### Steg 4.3 — Side 4: *Where games are lost* (Stockfish 19, `n = 500` stratifiserte tap)
Side 4 er ferdig bygget inn i `power-bi/chess-review.pbip` basert på et reproduserbart, deterministisk SHA-256-stratifisert utvalg av **`500`** av `4 226` ratede tapte partier (`depth = 12`, `±4,1 pp` ved 95 % konfidensnivå, 100 % klokkedekning):

```powershell
.\.venv\Scripts\python.exe -m chess_review --skip-sync --analyze --stratified --limit 500 --depth 12 --workers 8 --verbose
```

- **KPI-rad (5 kort):** `500` (Sampled Losses) · **`44.4%`** (Opening, moves 1–10) · **`50.2%`** (Middlegame) · **`5.3%`** (Endgame) · **`7m 20s`** (Avg Clock Remaining).
- **Fasefordeling (`n = 486` tydelige feiltrekk, `14` gradvise tap):** `94.7%` av avgjørende feil skjer før sluttspillet (gj.sn. win-chance-tap `35.2 pp`). Som Svart skjer `52.5%` i åpningen mot `35.5%` som Hvit.
- **Gjenværende klokketid:** `92.4%` (`449/486`) skjer med mer enn 2 minutter igjen på klokken (`70.4%` med `5m+`, kun `1.4%` under `30s`) — tapene skyldes altså ikke tidsnød.
- **Kobling mot Side 2 (Åpninger):** Åpningstabellen (min. 10 utvalgte feil) viser at `Bishop's Opening` (`80.0%`), `Italian Game` (`62.1%`) og `Scotch Game` (`61.9%`) avgjøres i trekk 1–10, mot `London System` (`17.9%`).
- Klikk **Home → Refresh** i Power BI Desktop etter nye analyser for å oppdatere tallene automatisk.
