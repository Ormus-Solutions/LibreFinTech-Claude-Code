# Audit Trails

Immutable audit logs, event sourcing for finance, compliance

## What's Included

### Agents
- **Audit Engineer** - Use this agent when designing immutable audit logging for a financial system: append-only or hash-chained audit tables, event sourcing, tamper evidence, WORM archival, forensic queries, or audit exports for SOX, PCI DSS, or GDPR reviews.

### Commands
- `/audit-trail` - Generate an audit log schema, verify chain integrity, query audit history, or export audit records for a regulatory review.

### Skills
- **Audit Trail Patterns** - Audit trail code: append-only tables with hash chaining, an event store with projection rebuild, WORM storage offload, distributed trace correlation, and Splunk or ELK audit search, plus anti-patterns such as mutable audit fields and PII in logs.

## Install

```
/plugin install audit-trails --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install audit-trails@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Generate audit schema for a payments service
/audit-trail generate --table payment_audit_log --regulation pci

# Verify integrity of Q1 audit log before SOX submission
/audit-trail verify --table financial_audit_log --from 2024-01-01 --to 2024-03-31

# Query all actions on account ACC-001234 this week
/audit-trail query --entity-id ACC-001234 --from 2024-11-01 --format csv

# Export PCI DSS audit records for QSA review
/audit-trail export --regulation pci --from 2024-10-01 --to 2024-10-31 --format csv
```

## Key Patterns

- Pattern: Append-Only Table with Hash Chaining
- Pattern: Event Store with Projection Rebuild
- Pattern: WORM Storage Offload
- Pattern: Distributed Trace Correlation
- Pattern: Splunk/ELK Financial Audit Search

## Related Plugins

Check the main README for related plugins in this collection.
