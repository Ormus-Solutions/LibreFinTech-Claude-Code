# Kyc Aml

Identity verification, sanctions screening, transaction monitoring

## What's Included

### Agents
- **Kyc Aml Engineer** - Use this agent when building customer onboarding with identity verification, risk-based due diligence tiers, sanctions and PEP screening, beneficial-owner resolution, AML transaction monitoring, or SAR and CTR filing workflows.

### Commands
- `/kyc-aml` - Build identity verification, sanctions screening, AML monitoring, or SAR and CTR filing workflows.

### Skills
- **Kyc Aml Patterns** - KYC and AML code: risk-based KYC tiering, UBO graph traversal, SAR filing automation with tipping-off prevention, and perpetual KYC triggers, plus anti-patterns such as one-time KYC and binary pass or fail decisions.

## Install

```
/plugin install kyc-aml --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install kyc-aml@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Run CDD verification for a new individual customer
/kyc-aml verify --customer-id CUST-001 --risk-level cdd

# Screen entity against all sanctions lists
/kyc-aml screen --customer-id ENTITY-001 --screen-lists all

# Run AML monitoring on a transaction pattern
/kyc-aml monitor --customer-id CUST-001 --transaction-id TXN-BATCH-001

# Prepare SAR for filing
/kyc-aml file --filing-type sar --customer-id CUST-001
```

## Key Patterns

- Pattern: Risk-Based KYC Tiering
- Pattern: UBO Graph Traversal
- Pattern: SAR Filing Automation with Tipping-Off Prevention
- Pattern: pKYC (Perpetual KYC) Event Triggers

## Related Plugins

Check the main README for related plugins in this collection.
