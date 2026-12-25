# Financial Reporting

Financial statements, GAAP/IFRS, automated reporting

## What's Included

### Agents
- **Financial Reporter** - Use this agent when generating financial statements from ledger data, automating the period-end close, translating multi-currency results, mapping accounts to GAAP or IFRS presentation, or producing XBRL output.

### Commands
- `/fin-report` - Generate, reconcile, validate, or export financial statements for a period, including XBRL output.

### Skills
- **Fin Reporting Patterns** - Reporting code: double-entry checks inside reports, a period-end close sequence, IAS 21 FX translation, and XBRL taxonomy mapping, plus anti-patterns such as hardcoded FX rates and silent rounding.

## Install

```
/plugin install financial-reporting --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install financial-reporting@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Generate Q3 2024 P&L for entity E001 in USD (GAAP)
/fin-report generate --period 2024-09 --entity E001 --framework gaap --currency USD

# Run period-close reconciliation checks before close
/fin-report reconcile --period 2024-12 --entity E001

# Export full-year 10-K in iXBRL for SEC EDGAR submission
/fin-report export --period 2024-12 --entity E001 --format ixbrl --framework gaap

# Validate balance sheet integrity
/fin-report validate --period 2024-09 --entity E001 --comparative
```

## Key Patterns

- Pattern: Double-Entry Verification in Reports
- Pattern: Period-End Close Sequence
- Pattern: Multi-Currency FX Translation (IAS 21)
- Pattern: XBRL Taxonomy Mapping

## Related Plugins

Check the main README for related plugins in this collection.
