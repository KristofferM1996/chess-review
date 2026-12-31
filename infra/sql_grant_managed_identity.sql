-- Run once against the Azure SQL database `ChessReview` as the Entra ID SQL administrator
-- after deploying infra/main.bicep. Replace <FUNCTION_APP_NAME> with the deployed Function App name.
--
-- Grants the Function App's System-Assigned Managed Identity passwordless read/write access
-- to dbo.* tables and report.* views without creating any SQL login or password.

CREATE USER [<FUNCTION_APP_NAME>] FROM EXTERNAL PROVIDER;
ALTER ROLE db_datareader ADD MEMBER [<FUNCTION_APP_NAME>];
ALTER ROLE db_datawriter ADD MEMBER [<FUNCTION_APP_NAME>];
-- Grant DDL only if the Function App runs schema migrations on startup; otherwise omit db_ddladmin
-- and run `python -m chess_review --init-db` from your Entra-authenticated workstation instead.
-- ALTER ROLE db_ddladmin ADD MEMBER [<FUNCTION_APP_NAME>];
