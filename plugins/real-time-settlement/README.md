# Real Time Settlement

RTGS, instant payments, clearing, netting

## What's Included

### Agents
- **Settlement Engineer** - Use this agent when building payment settlement on RTGS or instant rails (Fedwire, FedNow, RTP, CHAPS, Faster Payments, SEPA Instant): ISO 20022 messages, idempotent submission with UETR, netting, nostro liquidity and payment queues, DvP, and settlement finality states.

### Commands
- `/settlement` - Submit a payment to an RTGS or instant rail, check its status, monitor positions, or reconcile confirmations.

### Skills
- **Settlement Patterns** - Settlement code: idempotent submission keyed by UETR, nostro reservation with rollback, a priority payment queue, and a settlement finality state machine, plus anti-patterns such as treating submission as settlement.

## Install

```
/plugin install real-time-settlement --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install real-time-settlement@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Submit urgent USD wire via Fedwire
/settlement submit --rail fedwire --currency USD --priority urgent

# Check status of a specific payment by UETR
/settlement status --uetr 550e8400-e29b-41d4-a716-446655440000

# View real-time USD Nostro position
/settlement position --currency USD

# Reconcile yesterday's EUR settlements via SEPA
/settlement reconcile --rail sepa-instant --currency EUR --value-date 2024-11-01
```

## Key Patterns

- Pattern: Idempotent Payment Submission with UETR
- Pattern: Nostro Reservation with Rollback
- Pattern: Payment Queue with Priority Processing
- Pattern: Settlement Finality State Machine

## Related Plugins

Check the main README for related plugins in this collection.
