// Subscription-scoped monthly cost budget alert for the Chess Review resource group.
// IMPORTANT: Azure Budget alerts notify by email only — they do NOT automatically stop spending.
targetScope = 'subscription'

@description('Resource group name to monitor.')
param resourceGroupName string

@description('Monthly budget threshold in the subscription billing currency (e.g. 50 NOK or 5 USD).')
@minValue(1)
param budgetAmount int = 50

@description('Email address(es) that will receive budget alerts (pass at deploy time; never commit).')
param contactEmails array

@description('First day of the budget start month in YYYY-MM-01 format.')
param startDate string = '${utcNow('yyyy-MM')}-01'

resource monthlyBudget 'Microsoft.Consumption/budgets@2023-11-01' = {
  name: 'budget-${resourceGroupName}-monthly'
  properties: {
    category: 'Cost'
    amount: budgetAmount
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: startDate
    }
    filter: {
      dimensions: {
        name: 'ResourceGroupName'
        operator: 'In'
        values: [
          resourceGroupName
        ]
      }
    }
    notifications: {
      Actual_50_Percent: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 50
        thresholdType: 'Actual'
        contactEmails: contactEmails
      }
      Actual_80_Percent: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 80
        thresholdType: 'Actual'
        contactEmails: contactEmails
      }
      Forecasted_100_Percent: {
        enabled: true
        operator: 'GreaterThan'
        threshold: 100
        thresholdType: 'Forecasted'
        contactEmails: contactEmails
      }
    }
  }
}

output budgetName string = monthlyBudget.name
