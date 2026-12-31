# Azure Architecture, Stockfish Options, and Cost Estimate (Milestone 3)

This document describes the Azure deployment design for `chess-review` using only the services requested in the specification:

- **Azure Functions (Linux, Python 3.12, Consumption `Y1` Dynamic)** — daily timer trigger (`04:00 UTC`) running incremental Chess.com sync, Stockfish analysis, Lichess study upload, and reconciliation. *(Chosen over Flex Consumption `FC1` because Azure Free Trial subscriptions with `spendingLimit: On` block `FC1`, whereas `Y1` Linux Consumption is supported until September 30, 2028 and runs natively on Free Trial with 1,000,000 executions + 400,000 GB-s/month free grant; upgrading later to Pay-As-You-Go enables `FC1` + identity-based host storage.)*
- **Azure SQL Database (Serverless `GP_S_Gen5_2`, Free Offer + `AutoPause`)** — same T-SQL schema and `report.*` Power BI views as local SQL Server LocalDB.
- **Azure Key Vault (RBAC-only)** — stores `lichess-token`; never stored in Git, Bicep, or plain app settings.
- **System-Assigned Managed Identity** — authenticates the Function App to Azure SQL (`ActiveDirectoryMsi`, zero database passwords) and Key Vault (`Key Vault Secrets User`).
- **Bicep templates** — `infra/main.bicep` (resource group scope) and `infra/budget.bicep` (subscription-scoped cost alert).

> **Deployment status:** Deployed live to Azure (`swedencentral`, `FreeTrial` subscription with `spendingLimit: On`). The first end-to-end cloud run succeeded cleanly (`55` Chess.com archives, `8,696` games synced, `2` Linux Stockfish 19 analyses, `1` pre-existing Lichess chapter recovered without duplicates + `1` new chapter published, `0` discrepancies, `8,650` rated games verified in Azure SQL `report.v_fact_games`). The automated daily `04:00 UTC` timer is now active and collecting its 3 consecutive unattended runs.

---

## 1. Architecture Diagram

```mermaid
flowchart LR
    Timer["Timer Trigger (04:00 UTC)"] --> Func["Azure Functions (Python 3.12, Linux Consumption Y1)"]
    Func -- "GET (ETag / If-None-Match)" --> ChessCom["Chess.com Published-Data API"]
    Func -- "Managed Identity (Key Vault Secrets User)" --> KV["Azure Key Vault (lichess-token)"]
    Func -- "Managed Identity (ActiveDirectoryMsi, no password)" --> SQL["Azure SQL Serverless (Free Offer + AutoPause)"]
    Func -- "UCI subprocess (depth 12)" --> SF["Bundled Linux x86_64 Stockfish"]
    Func -- "POST import-pgn + GET read-back reconcile" --> Lichess["Lichess Private Study API"]
    SQL -- "report.* Star-Schema Views" --> PBI["Power BI Desktop / PBIP"]
```

---

## 2. Running Stockfish in Azure Functions — Options Compared

Running a native C++ UCI engine (Stockfish) inside serverless compute requires deliberate trade-offs. Before provisioning anything, consider the three real options:

| Option | How it works | Pros | Cons / Caveats | Est. Monthly Cost |
|---|---|---|---|---|
| **Option A (Recommended on Free Trial): Linux Consumption (`Y1`) + bundled Linux x86_64 Stockfish** | Package the official Linux x86_64 Stockfish binary inside `bin/stockfish` in the Function deployment zip; `ensure_executable()` sets `+x` at startup. Daily incremental runs analyze only 1–10 newly played losses (~10–60 sec total at depth 12). | Uses **only** the services in the spec; works directly on `FreeTrial` (`spendingLimit: On`) without removing the spending cap; 10-minute function timeout; 1,000,000 executions + 400,000 GB-s/mo free grant. | Not suited for 500-game backfills in a single timer execution (keep backfills local or capped via `DAILY_LIMIT=10`). Must package a portable Linux x86_64 binary (`stockfish-linux-x86-64-universal`). Linux Consumption `Y1` retires Sept 30, 2028; migrate to Flex Consumption (`FC1`) when on Pay-As-You-Go. | **USD 0.00 – 0.50 / mo** *(0 NOK on Free Trial)* |
| **Option B: Custom Linux Container (Azure Container Apps Job or App Service Plan B1)** | Build a `Dockerfile` with Python 3.12 + Stockfish installed cleanly via OS package or pinned binary. | Full control over OS libraries, CPU flags, and timeouts (>30 min supported on Container Apps Jobs). | Adds container registry + extra service outside the minimal spec (or ~USD 13/mo on App Service Plan B1, which has no free grant). | **USD 0 – 13+ / mo** (~0–145 NOK) |
| **Option C: Split-plane (Cloud sync only, local Stockfish)** | Azure Function runs Chess.com sync + reconciliation; Stockfish runs only on a local workstation. | Zero engine CPU in Azure. | Breaks full unattended 3-day cloud automation for analysis + Lichess publishing. | **USD 0.05 – 0.50 / mo** (~1–6 NOK) |

**Why `infra/main.bicep` targets Option A:** It stays 100% aligned with the specification (Functions + Azure SQL + Key Vault + Managed Identity + Bicep), handles daily incremental games (typically 1–10 losses/day) comfortably within ~30–60 seconds, and avoids paying for an always-on VM or B1 App Service Plan.

---

## 3. Monthly Cost Estimate (`swedencentral` — chosen after Free Trial preflight check)

Preflight validation (`az deployment group validate`) showed that the `FreeTrial` subscription (`spendingLimit: On`) blocks Flex Consumption (`FC1`) and sets `Y1` quota to `0` in `norwayeast`, while granting full `Y1` + Azure SQL Free Offer quota in `swedencentral` (adjacent Nordic region).

Assumptions: 1 daily timer execution (~30–60 seconds at 1.5 GB), ~8,700 games (~80 MB database), `ANALYSIS_DEPTH=12`, `DAILY_LIMIT=2` (up to `10`).

| Resource | Tier / Configuration | Free-Tier Rule & Caveat | Est. Monthly Cost |
|---|---|---|---|
| **Azure SQL Database** | Serverless `GP_S_Gen5_2`, `useFreeLimit: true`, `freeLimitExhaustionBehavior: 'AutoPause'`, `autoPauseDelay: 60` | Free offer includes **100,000 vCore-seconds/month + 32 GB storage** (one free DB per subscription). `AutoPause` stops the DB when the free limit is reached instead of billing overages (`BillOverUsage` is explicitly disabled). | **USD 0.00** |
| **Azure Functions** | Linux Consumption (`Y1` Dynamic, Python 3.12, 1.5 GB) | Standard Consumption free grant (1,000,000 executions + 400,000 GB-s/month) plus Free Trial credit (`spendingLimit: On`). Note: Flex Consumption (`FC1`) requires Pay-As-You-Go and is blocked on Free Trial. Even without any free grant, 30 runs × 60 s × 1.5 GB ≈ 2,700 GB-s ≈ **USD 0.05/mo**. | **USD 0.00** |
| **Storage Account** | `Standard_LRS` (`StorageV2`, required by Functions host & deployment zip) | Tiny package (<100 MB) + timer leases. | **USD 0.05 – 0.15** |
| **Azure Key Vault** | Standard (1 secret: `lichess-token`, ~30 reads/month) | USD 0.03 per 10,000 secret operations. | **< USD 0.01** |
| **Total estimated cost** | | | **~USD 0.06 – 0.50 / mo** *(0 NOK on Free Trial; ~1–6 NOK/mnd on Pay-As-You-Go; budget alert at 50 NOK)* |

> **Important budget caveat:** `infra/budget.bicep` creates email alerts at 50% actual, 80% actual, and 100% forecasted monthly spend. **Azure Budget alerts do NOT stop spending automatically** — only `freeLimitExhaustionBehavior: 'AutoPause'` on Azure SQL actually pauses compute automatically. Always monitor alerts and verify subscription free-grant eligibility in the Azure Portal.

---

## 4. Approval-Gated Deployment Steps (Verified Live in `swedencentral`)

```powershell
# 1. Sign in and verify subscription offer & free-grant eligibility
az login
az account show --query "{name:name, id:id, state:state}"

# 2. Register required providers (free, creates no resources) and create resource group
az provider register --namespace Microsoft.Sql --wait
az provider register --namespace Microsoft.Web --wait
az provider register --namespace Microsoft.KeyVault --wait
az provider register --namespace Microsoft.Storage --wait
az group create --name rg-chess-review-norwayeast --location norwayeast

# 3. Preview all changes first with what-if (creates nothing)
$upn = az ad signed-in-user show --query userPrincipalName -o tsv
$oid = az ad signed-in-user show --query id -o tsv

az deployment group what-if `
  --resource-group rg-chess-review-norwayeast `
  --template-file infra/main.bicep `
  --parameters location=swedencentral sqlAdminLogin="$upn" sqlAdminObjectId="$oid" `
               chesscomUsername="<your-chesscom-username>" lichessStudyIds="<your-8char-study-id>"

# 4. Deploy infrastructure + subscription budget alert (only after reviewing what-if output)
az deployment group create `
  --resource-group rg-chess-review-norwayeast `
  --template-file infra/main.bicep `
  --parameters location=swedencentral sqlAdminLogin="$upn" sqlAdminObjectId="$oid" `
               chesscomUsername="<your-chesscom-username>" lichessStudyIds="<your-8char-study-id>" `
               dailyLimit=2

az deployment sub create `
  --location swedencentral `
  --template-file infra/budget.bicep `
  --parameters resourceGroupName="rg-chess-review-norwayeast" budgetAmount=50 `
               contactEmails='["<your-email>"]'

# 5. Store the Lichess token manually in Key Vault (never in Git, never echoed)
az keyvault secret set `
  --vault-name "<deployed-key-vault-name>" `
  --name "lichess-token" `
  --value "<your-lichess-token>" `
  --output none

# 6. Initialize dbo.* + report.* schema in Azure SQL and run infra/sql_grant_managed_identity.sql
#    as Entra ID admin, then deploy the zip package (including bin/stockfish Linux x86_64 universal):
az functionapp deployment source config-zip `
  --resource-group rg-chess-review-norwayeast `
  --name "<deployed-function-app-name>" `
  --src chess-review-function.zip `
  --build-remote true `
  --timeout 600
```

### Runtime Notes Verified in Production
- **Linux Managed Identity token acquisition (`chess_review/db.py`):** Azure Functions on Linux exposes Managed Identity via `IDENTITY_ENDPOINT` + `IDENTITY_HEADER` rather than VM IMDS (`169.254.169.254`). `SqlServerRepository.connect()` fetches an Entra ID token from `IDENTITY_ENDPOINT` (with transient retries) for `https://database.windows.net/` and passes it via `SQL_COPT_SS_ACCESS_TOKEN (1256)` to `mssql-python`, with automatic retries on transient `40613` and `TCP Provider: Timeout error [258]` Serverless auto-pause wakeups.
- **Portable Stockfish binary:** Bundling `stockfish-linux-x86-64-universal` under `bin/stockfish` avoids CPU instruction mismatch (`SIGILL`) across Azure Functions Linux host hardware.

---

## 5. One-Command Full Teardown (Delete Everything)

To delete every Azure resource created for this project (SQL Server, SQL Database, Key Vault, Storage Account, and Function App) in one step — **do NOT run unless you want to permanently remove the cloud deployment**:

```bash
az group delete --name rg-chess-review-norwayeast --yes --no-wait
```

*(Optionally also delete the subscription-level budget with `az consumption budget delete --budget-name budget-rg-chess-review-norwayeast-monthly`.)*
