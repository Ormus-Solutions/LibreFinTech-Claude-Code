# Trading Systems

Order management, matching engines, FIX protocol

## What's Included

### Agents
- **Trading Engineer** - Use this agent when designing trading infrastructure: order management and order state machines, FIX sessions and sequence recovery, matching engines, smart order routing, TWAP and VWAP algorithms, pre-trade risk checks, market microstructure, or best execution analysis.

### Commands
- `/trading` - Submit or cancel orders, check order status, or run post-trade transaction cost analysis.

### Skills
- **Trading Patterns** - Trading code: an idempotent order state machine, VWAP execution, a price-time priority order book, and FIX sequence number recovery, plus anti-patterns such as reused ClOrdIDs and skipped pre-trade checks.

## Install

```
/plugin install trading-systems --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install trading-systems@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Submit a 10,000-share limit buy order on Nasdaq
/trading order --symbol AAPL --side buy --quantity 10000 --order-type limit --price 185.50 --venue XNAS

# Route a large order using VWAP algo to minimize market impact
/trading order --symbol MSFT --side sell --quantity 50000 --algo vwap --from 2024-11-01T14:00:00Z

# Cancel an open order
/trading cancel --clordid 1730500000000-abc123def456

# Run TCA for all orders executed yesterday
/trading tca --from 2024-10-31 --symbol AAPL
```

## Key Patterns

- Pattern: Idempotent Order State Machine
- Pattern: VWAP Algorithm Execution
- Pattern: Price-Time Priority Order Book
- Pattern: FIX Session Sequence Number Recovery

## Related Plugins

Check the main README for related plugins in this collection.
