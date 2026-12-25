# Regulatory Compliance

SOX, MiFID II, Dodd-Frank, regulatory reporting

## What's Included

### Agents
- **Compliance Engineer** - Use this agent when engineering systems for financial regulatory obligations: SOX control evidence, MiFID II transaction reporting, Dodd-Frank swap reporting, GDPR retention, Basel III or BSA reporting, gap analysis, or compliance monitoring.

### Commands
- `/compliance` - Run a compliance gap analysis, build a regulatory report, set up breach monitoring, or collect control evidence.

### Skills
- **Compliance Patterns** - Compliance engineering code: an idempotent regulatory reporting pipeline, SOX control test evidence capture, GDPR retention enforcement, and a monitoring dashboard feed, plus anti-patterns such as spreadsheet controls.

## Install

```
/plugin install regulatory-compliance --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install regulatory-compliance@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Run MiFID II gap analysis for EU investment firm
/compliance gap-analysis --regulation mifid2 --entity-id ENTITY-001

# Generate T+1 transaction reports for ARM submission
/compliance report --regulation mifid2 --report-type arm --from 2024-11-01 --to 2024-11-01

# Run daily compliance monitoring checks
/compliance monitor --regulation mifid2 --entity-id ENTITY-001

# Generate SOX evidence package for user access review control
/compliance evidence --regulation sox --control-id UAR-001 --from 2024-07-01 --to 2024-09-30
```

## Key Patterns

- Pattern: Regulatory Reporting Pipeline with Idempotency
- Pattern: SOX Control Testing Evidence Capture
- Pattern: GDPR Data Retention Enforcement
- Pattern: Compliance Monitoring Dashboard Feed

## Related Plugins

Check the main README for related plugins in this collection.
