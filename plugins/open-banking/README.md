# Open Banking

Open banking standards, consent management, API security

## What's Included

### Agents
- **Open Banking Engineer** - Use this agent when implementing the protocol layer of Open Banking as a third-party provider: FAPI 1.0 Baseline and Advanced, dynamic client registration, consent state machines for account and payment access, and UK Open Banking, Berlin Group NextGenPSD2, or STET specifics.

### Commands
- `/open-banking` - Register a TPP, create consents, access account data, or initiate payments against an Open Banking API.

### Skills
- **Open Banking Patterns** - Open Banking code: the FAPI 1.0 Advanced authorization flow, consent persistence and renewal, and a consent event webhook handler, plus anti-patterns such as reused or unrevoked consents and plaintext tokens.

## Install

```
/plugin install open-banking --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install open-banking@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Register TPP with Barclays sandbox via DCR
/open-banking register --aspsp barclays --standard uk-ob --sandbox

# Create 90-day AIS consent for account aggregation
/open-banking consent --aspsp barclays --consent-type ais --standard uk-ob

# Fetch accounts using authorized consent
/open-banking accounts --consent-id aac-001234 --aspsp barclays

# Initiate GBP domestic payment
/open-banking payments --consent-id pip-001234 --aspsp barclays --standard uk-ob
```

## Key Patterns

- Pattern: FAPI 1.0 Advanced Authorization Flow
- Pattern: Consent Persistence and Renewal
- Pattern: Webhook Handler for Consent Events

## Related Plugins

Check the main README for related plugins in this collection.
