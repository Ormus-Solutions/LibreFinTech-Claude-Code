# Lending Platforms

Loan origination, credit scoring, servicing, collections

## What's Included

### Agents
- **Lending Engineer** - Use this agent when building loan origination, credit decisioning, amortization schedules and interest accrual, APR and payment disclosures, loan servicing, covenant monitoring, delinquency tracking, or collections workflows.

### Commands
- `/lending` - Build loan origination, amortization schedules, credit scoring, or collections workflows.

### Skills
- **Lending Patterns** - Lending code: actuarial amortization, daily simple-interest accrual, delinquency buckets with reserve provisioning, and APR disclosure calculation, plus anti-patterns such as compound versus simple interest confusion.

## Install

```
/plugin install lending-platforms --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install lending-platforms@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Generate full amortization schedule for a 5-year personal loan
/lending amortize --amount 25000 --rate 0.0799 --term 60 --day-count actual365

# Process new loan application through credit decisioning
/lending originate --product-type personal --amount 15000 --state CA

# Score applicant for BNPL product
/lending score --product-type bnpl

# Trigger collections workflow for 31-60 DPD bucket
/lending collect --loan-id LOAN-001234
```

## Key Patterns

- Pattern: Actuarial Amortization with Interest Accrual
- Pattern: Daily Interest Accrual (Simple Interest Loans)
- Pattern: Delinquency Bucket Management with Reserve Provisioning
- Pattern: TILA-Compliant APR Disclosure

## Related Plugins

Check the main README for related plugins in this collection.
