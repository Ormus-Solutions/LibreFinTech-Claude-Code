# Banking Apis

Open banking APIs, PSD2, account aggregation

## What's Included

### Agents
- **Banking Api Engineer** - Use this agent when integrating bank data or payment initiation through Plaid, TrueLayer, Tink, Finicity, or a bank's Open Banking API.

### Commands
- `/banking-api` - Connect bank accounts, fetch accounts and transactions, initiate payments, or debug consent flows through an aggregation or Open Banking API.

### Skills
- **Banking Api Patterns** - Bank API code: PSD2 SCA, the FAPI 1.0 Advanced profile, a consent state machine, and Plaid integration with webhook-driven updates, plus anti-patterns such as stored bank credentials and missing refresh token rotation.

## Install

```
/plugin install banking-apis --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install banking-apis@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Generate Plaid Link token for account connection
/banking-api connect --provider plaid --sandbox

# Fetch accounts after UK Open Banking consent
/banking-api accounts --provider custom --standard uk-ob --consent-id aac-00001

# Get last 30 days transactions for specific account
/banking-api transactions --account-id 22289 --from 2024-10-01 --to 2024-10-31

# Initiate a domestic GBP payment via UK Open Banking PIS
/banking-api payments --provider custom --standard uk-ob
```

## Key Patterns

- Pattern: PSD2 Strong Customer Authentication (SCA)
- Pattern: FAPI 1.0 Advanced Security Profile
- Pattern: Consent State Machine
- Pattern: Plaid Integration with Webhook-Driven Updates

## Related Plugins

Check the main README for related plugins in this collection.
