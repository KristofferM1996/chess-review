@description('Azure region for all resources (Sweden Central worked on the free trial; Norway East gave no quota for the Consumption plan).')
param location string = resourceGroup().location

@description('Short unique environment suffix used to construct globally unique names.')
@minLength(3)
@maxLength(12)
param environmentSuffix string = take(uniqueString(resourceGroup().id), 12)

@description('Entra ID display name (UPN or group name) for the passwordless SQL Server administrator.')
param sqlAdminLogin string

@description('Entra ID object ID (GUID) of the SQL Server administrator.')
param sqlAdminObjectId string

@description('Chess.com username to sync (supply at deploy time; never commit to Git).')
param chesscomUsername string = ''

@description('Comma-separated 8-character Lichess study IDs (supply at deploy time; never commit to Git).')
param lichessStudyIds string = ''

@description('Stockfish search depth for daily incremental runs.')
@minValue(8)
@maxValue(20)
param analysisDepth int = 12

@description('Maximum lost games analyzed and published per daily timer run.')
@minValue(1)
@maxValue(25)
param dailyLimit int = 10

@description('Optional developer client IPv4 address for initial schema setup (leave empty to skip).')
param developerClientIp string = ''

@description('E-mail address for an alert when a run fails (leave empty for no alert).')
param alertEmail string = ''

var prefix = 'chessrev'
var sqlServerName = 'sql-${prefix}-${environmentSuffix}'
var sqlDatabaseName = 'ChessReview'
var keyVaultName = 'kv-${prefix}-${take(environmentSuffix, 10)}'
var storageAccountName = take(toLower('st${prefix}${replace(environmentSuffix, '-', '')}'), 24)
var planName = 'asp-${prefix}-${environmentSuffix}'
var functionAppName = 'func-${prefix}-${environmentSuffix}'
var insightsName = 'appi-${prefix}-${environmentSuffix}'

// Built-in Azure RBAC role definition IDs
var roleKeyVaultSecretsUser = '4633458b-17de-408a-b874-0445c86b69e6'
var roleStorageBlobDataContributor = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
var roleKeyVaultSecretsOfficer = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'
// Blob Data Owner, Queue Data Contributor and Table Data Contributor
var storageRoles = [
  'b7e6dc6d-f1e8-4753-8033-0f276bb0955b'
  '974c5e8b-45b9-4653-ba55-5f855dd0fb88'
  '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3'
]

// 1. Storage Account for Azure Functions Linux Consumption (Y1) host state and timer leases
resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageAccountName
  location: location
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
  }
}

// The app reads its package from here with its own identity
resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storageAccount
  name: 'default'
}

resource packageContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'function-packages'
}

// 2. Azure Key Vault (RBAC-only; the project owner adds the `lichess-token` secret manually)
resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: keyVaultName
  location: location
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    publicNetworkAccess: 'Enabled'
  }
}

// 3. Azure SQL Server (Entra ID-only authentication — no SQL password exists)
resource sqlServer 'Microsoft.Sql/servers@2023-08-01-preview' = {
  name: sqlServerName
  location: location
  properties: {
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    administrators: {
      administratorType: 'ActiveDirectory'
      azureADOnlyAuthentication: true
      login: sqlAdminLogin
      sid: sqlAdminObjectId
      tenantId: subscription().tenantId
      principalType: 'User'
    }
  }
}

// Allow Azure services (including Linux Consumption outbound IPs) to reach Azure SQL over TLS
resource sqlFirewallAzure 'Microsoft.Sql/servers/firewallRules@2023-08-01-preview' = {
  parent: sqlServer
  name: 'AllowAllWindowsAzureIps'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

resource sqlFirewallDeveloper 'Microsoft.Sql/servers/firewallRules@2023-08-01-preview' = if (!empty(developerClientIp)) {
  parent: sqlServer
  name: 'AllowDeveloperClientIp'
  properties: {
    startIpAddress: developerClientIp
    endIpAddress: developerClientIp
  }
}

// 4. Azure SQL Database — Free Offer + AutoPause when monthly free limit is reached
resource sqlDatabase 'Microsoft.Sql/servers/databases@2023-08-01-preview' = {
  parent: sqlServer
  name: sqlDatabaseName
  location: location
  sku: {
    name: 'GP_S_Gen5'
    tier: 'GeneralPurpose'
    family: 'Gen5'
    capacity: 2
  }
  properties: {
    minCapacity: json('0.5')
    autoPauseDelay: 60
    useFreeLimit: true
    freeLimitExhaustionBehavior: 'AutoPause'
  }
}

// 5. Azure Functions Linux Consumption Plan (Y1 Dynamic, Python 3.12 — Free Trial compatible)
resource appServicePlan 'Microsoft.Web/serverfarms@2024-04-01' = {
  name: planName
  location: location
  sku: {
    name: 'Y1'
    tier: 'Dynamic'
  }
  kind: 'linux'
  properties: {
    reserved: true
  }
}

// Logs are kept for 30 days. The daily cap is far above normal use and stops a loop from costing money.
resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${prefix}-${environmentSuffix}'
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
    workspaceCapping: {
      dailyQuotaGb: json('0.1')
    }
  }
}

resource insights 'Microsoft.Insights/components@2020-02-02' = {
  name: insightsName
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
  }
}

resource alertGroup 'Microsoft.Insights/actionGroups@2023-01-01' = if (!empty(alertEmail)) {
  name: 'ag-${prefix}-${environmentSuffix}'
  location: 'global'
  properties: {
    groupShortName: prefix
    enabled: true
    emailReceivers: [
      {
        name: 'owner'
        emailAddress: alertEmail
        useCommonAlertSchema: true
      }
    ]
  }
}

resource failedRunAlert 'Microsoft.Insights/metricAlerts@2018-03-01' = if (!empty(alertEmail)) {
  name: 'alert-${prefix}-failed-run'
  location: 'global'
  properties: {
    description: 'A run failed, or the systems did not match.'
    severity: 2
    enabled: true
    scopes: [
      insights.id
    ]
    evaluationFrequency: 'PT15M'
    windowSize: 'PT1H'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'FailedRuns'
          criterionType: 'StaticThresholdCriterion'
          metricNamespace: 'microsoft.insights/components'
          metricName: 'requests/failed'
          operator: 'GreaterThan'
          threshold: 0
          timeAggregation: 'Count'
        }
      ]
    }
    actions: [
      {
        actionGroupId: alertGroup.id
      }
    ]
  }
}

// 6. Function App with System-Assigned Managed Identity, Key Vault reference, and passwordless SQL
resource functionApp 'Microsoft.Web/sites@2024-04-01' = {
  name: functionAppName
  location: location
  kind: 'functionapp,linux'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: appServicePlan.id
    httpsOnly: true
    siteConfig: {
      linuxFxVersion: 'Python|3.12'
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: [
        {
          name: 'AzureWebJobsStorage__accountName'
          value: storageAccount.name
        }
        {
          name: 'WEBSITE_RUN_FROM_PACKAGE'
          value: '${storageAccount.properties.primaryEndpoints.blob}${packageContainer.name}/chess-review-function.zip'
        }
        {
          name: 'WEBSITE_RUN_FROM_PACKAGE_BLOB_MI_RESOURCE_ID'
          value: 'SystemAssigned'
        }
        {
          name: 'FUNCTIONS_EXTENSION_VERSION'
          value: '~4'
        }
        {
          name: 'FUNCTIONS_WORKER_RUNTIME'
          value: 'python'
        }
        {
          name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
          value: insights.properties.ConnectionString
        }
        {
          name: 'CHESSCOM_USERNAME'
          value: chesscomUsername
        }
        {
          name: 'LICHESS_STUDY_IDS'
          value: lichessStudyIds
        }
        {
          name: 'LICHESS_TOKEN'
          value: '@Microsoft.KeyVault(SecretUri=${keyVault.properties.vaultUri}secrets/lichess-token)'
        }
        {
          name: 'SQL_CONNECTION_STRING'
          value: 'Server=tcp:${sqlServer.properties.fullyQualifiedDomainName},1433;Database=${sqlDatabaseName};Encrypt=yes;TrustServerCertificate=no;Authentication=ActiveDirectoryMsi;'
        }
        {
          name: 'STOCKFISH_PATH'
          value: '/home/site/wwwroot/bin/stockfish'
        }
        {
          name: 'ANALYSIS_DEPTH'
          value: string(analysisDepth)
        }
        {
          name: 'DAILY_LIMIT'
          value: string(dailyLimit)
        }
      ]
    }
  }
}

// 7. Least-privilege RBAC assignments for Key Vault
resource kvSecretsUserRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(keyVault.id, functionApp.id, roleKeyVaultSecretsUser)
  scope: keyVault
  properties: {
    principalId: functionApp.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKeyVaultSecretsUser)
  }
}

resource storageRoleAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for role in storageRoles: {
    name: guid(storageAccount.id, functionApp.id, role)
    scope: storageAccount
    properties: {
      principalId: functionApp.identity.principalId
      principalType: 'ServicePrincipal'
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', role)
    }
  }
]

// Allow the human owner to upload the package without a key
resource ownerPackageRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(storageAccount.id, sqlAdminObjectId, roleStorageBlobDataContributor)
  scope: storageAccount
  properties: {
    principalId: sqlAdminObjectId
    principalType: 'User'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleStorageBlobDataContributor)
  }
}

// Allow the human owner to add/rotate the `lichess-token` secret in this RBAC-only Key Vault
resource kvAdminSecretsOfficerRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(keyVault.id, sqlAdminObjectId, roleKeyVaultSecretsOfficer)
  scope: keyVault
  properties: {
    principalId: sqlAdminObjectId
    principalType: 'User'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleKeyVaultSecretsOfficer)
  }
}

output functionAppName string = functionApp.name
output functionAppPrincipalId string = functionApp.identity.principalId
output sqlServerFqdn string = sqlServer.properties.fullyQualifiedDomainName
output sqlDatabaseName string = sqlDatabase.name
output keyVaultName string = keyVault.name
output storageAccountName string = storageAccount.name
