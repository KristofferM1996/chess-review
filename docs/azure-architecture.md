# The Azure setup

[Back to the project](../README.md)

Chess Review runs every day at 04:00 UTC in Azure. It uses these services, created with Bicep templates:

- **Azure Functions** (Linux Consumption, Python 3.12) runs the program.
- **Azure SQL Database** (serverless, free offer) has the same tables and views as the database on my PC.
- **Azure Key Vault** stores the Lichess token.
- **Application Insights** keeps the logs for 30 days, and can send an e-mail when a run fails.
- **Managed Identity** lets the app use the database, the storage account and Key Vault without passwords or keys.

It runs in Sweden Central, on a free trial with the spending limit on. [The first run](design.md#the-first-run-in-azure) took about three minutes and found no differences between the systems.

## The parts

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

## Where to run Stockfish

Stockfish is a separate program that needs a lot of processor time. I compared three ways to run it:

| Option | How it works | Good | Less good | Estimated cost per month |
|---|---|---|---|---:|
| **A. Linux Consumption (`Y1`), with Stockfish in the package** | The Linux version of Stockfish is uploaded together with the program | Works on the free trial, with the spending limit on | A run can last ten minutes at most, so large analyses must run on my PC | USD 0 to 0.50 |
| **B. A container** (Container Apps or App Service B1) | Python and Stockfish in a Docker image | Runs can last longer, and I control the whole system | Needs a container registry and one more service | USD 0 to 13 |
| **C. Stockfish only on my PC** | Azure fetches games and compares the systems | No heavy work in Azure | The analysis does not run by itself | USD 0.05 to 0.50 |

**I chose option A.** One to ten lost games a day take less than a minute, and I avoid paying for a server that is always on.

## Estimated cost per month

The free trial blocks Flex Consumption (`FC1`), and gave no quota for Linux Consumption (`Y1`) in Norway East. Both the app and the free database were available in Sweden Central. I found this with `az deployment group validate`, before creating anything.

The estimate assumes one run a day of 30 to 60 seconds, about 8,700 games and up to ten analyses a day.

| Service | Setting | Estimated cost per month |
|---|---|---:|
| **Azure SQL Database** | Serverless `GP_S_Gen5_2` on the free offer: 100,000 vCore-seconds and 32 GB. `AutoPause` stops the database when the free amount is used | USD 0 |
| **Azure Functions** | Linux Consumption `Y1`. The free amount is 1,000,000 runs and 400,000 GB-seconds. I use about 2,700 GB-seconds | USD 0 |
| **Storage account** | `Standard_LRS`, needed by Azure Functions | USD 0.05 to 0.15 |
| **Application Insights** | A few log lines a day. The first 5 GB each month are free, and the template stops at 0.1 GB a day | USD 0 |
| **Key Vault** | One secret, read about 30 times | Less than USD 0.01 |
| **Total** | | **USD 0.06 to 0.50** |

On the free trial this was covered by the credit. **A budget alert does not stop spending.** [`budget.bicep`](../infra/budget.bicep) only sends an e-mail. What stops the database is `AutoPause`.

## Set it up

```powershell
# 1. Sign in and verify subscription offer & free-grant eligibility
az login
az account show --query "{name:name, id:id, state:state}"

# 2. Register required providers (free, creates no resources) and create resource group
az provider register --namespace Microsoft.Sql --wait
az provider register --namespace Microsoft.Web --wait
az provider register --namespace Microsoft.KeyVault --wait
az provider register --namespace Microsoft.Storage --wait
az provider register --namespace Microsoft.Insights --wait
az provider register --namespace Microsoft.OperationalInsights --wait
az group create --name <your-resource-group> --location swedencentral

# 3. Preview all changes first with what-if (creates nothing)
$upn = az ad signed-in-user show --query userPrincipalName -o tsv
$oid = az ad signed-in-user show --query id -o tsv

az deployment group what-if `
  --resource-group <your-resource-group> `
  --template-file infra/main.bicep `
  --parameters location=swedencentral sqlAdminLogin="$upn" sqlAdminObjectId="$oid" `
               chesscomUsername="<your-chesscom-username>" lichessStudyIds="<your-8char-study-id>"

# 4. Deploy infrastructure + subscription budget alert (only after reviewing what-if output)
az deployment group create `
  --resource-group <your-resource-group> `
  --template-file infra/main.bicep `
  --parameters location=swedencentral sqlAdminLogin="$upn" sqlAdminObjectId="$oid" `
               chesscomUsername="<your-chesscom-username>" lichessStudyIds="<your-8char-study-id>" `
               dailyLimit=2

az deployment sub create `
  --location swedencentral `
  --template-file infra/budget.bicep `
  --parameters resourceGroupName="<your-resource-group>" budgetAmount=50 `
               contactEmails='["<your-email>"]'

# 5. Store the Lichess token manually in Key Vault (never in Git, never echoed)
az keyvault secret set `
  --vault-name "<deployed-key-vault-name>" `
  --name "lichess-token" `
  --value "<your-lichess-token>" `
  --output none

# 6. Initialize dbo.* + report.* schema in Azure SQL and run infra/sql_grant_managed_identity.sql
#    as Entra ID admin. Then build the package with the Linux version of Stockfish, and deploy it:
.\.venv\Scripts\python.exe scripts\build_function_zip.py <path-to-stockfish-linux-x86-64-universal>

az storage blob upload --auth-mode login --overwrite `
  --account-name "<deployed-storage-account-name>" `
  --container-name function-packages `
  --name chess-review-function.zip `
  --file chess-review-function.zip

az functionapp restart `
  --resource-group <your-resource-group> `
  --name "<deployed-function-app-name>"
```

### Worth knowing
- **Logs:** Application Insights keeps the logs for 30 days, with a limit of 0.1 GB a day.
- **E-mail when a run fails:** add `alertEmail="<your-email>"` in step 4.
- **Storage without a key:** keys are turned off for the storage account. The app reads its package and keeps its state there with its own identity. Azure's own build step needs the key on this hosting plan, so the package script includes the Python packages for Linux instead.
- **Linux Managed Identity token acquisition (`chess_review/db.py`):** Azure Functions on Linux exposes Managed Identity via `IDENTITY_ENDPOINT` + `IDENTITY_HEADER` rather than VM IMDS (`169.254.169.254`). `SqlServerRepository.connect()` fetches an Entra ID token from `IDENTITY_ENDPOINT` (with transient retries) for `https://database.windows.net/` and passes it via `SQL_COPT_SS_ACCESS_TOKEN (1256)` to `mssql-python`, with automatic retries on transient `40613` and `TCP Provider: Timeout error [258]` Serverless auto-pause wakeups.
- **Portable Stockfish binary:** Bundling `stockfish-linux-x86-64-universal` under `bin/stockfish` avoids CPU instruction mismatch (`SIGILL`) across Azure Functions Linux host hardware.

## Delete everything

To delete every Azure resource created for this project (SQL Server, SQL Database, Key Vault, Storage Account, and Function App) in one step — **do NOT run unless you want to permanently remove the cloud deployment**:

```bash
az group delete --name <your-resource-group> --yes --no-wait
```

*(Optionally also delete the subscription-level budget with `az consumption budget delete --budget-name budget-<your-resource-group>-monthly`.)*
