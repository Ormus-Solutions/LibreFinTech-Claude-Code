# Reconciliation

Transaction reconciliation, matching algorithms, exceptions

## What's Included

### Agents
- **Reconciliation Engineer** - Use this agent when matching internal ledger records against bank, custodian, processor, or exchange statements, designing matching rules and tolerances, classifying and aging breaks, or parsing MT940 and camt.053 files.

### Commands
- `/reconcile` - Run a reconciliation, list and classify breaks, resolve them, or produce an exception report.

### Skills
- **Reconciliation Patterns** - Reconciliation code: multi-pass matching with confidence scores, one-to-many matching for aggregated settlements, a break escalation state machine, and an MT940 and camt.053 parser, plus anti-patterns such as writing breaks off.

## Install

```
/plugin install reconciliation --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install reconciliation@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Reconcile USD Nostro account against SWIFT MT940 for today
/reconcile run --account NOSTRO-USD-001 --source bank --date 2024-11-01 --format mt940

# List all open breaks older than 3 days
/reconcile breaks --account NOSTRO-USD-001 --date 2024-11-01

# Resolve a timing difference break
/reconcile resolve --account NOSTRO-USD-001 --date 2024-11-01

# Generate sign-off report for controller
/reconcile report --account NOSTRO-USD-001 --date 2024-11-01
```

## Key Patterns

- Pattern: Multi-Pass Matching with Confidence Scoring
- Pattern: One-to-Many Matching for Aggregated Settlements
- Pattern: Break Escalation State Machine
- Pattern: MT940 / camt.053 Statement Parser

## Related Plugins

Check the main README for related plugins in this collection.
