# Portfolio Management

Portfolio construction, rebalancing, asset allocation

## What's Included

### Agents
- **Portfolio Engineer** - Use this agent when building portfolio construction, rebalancing, tax-lot tracking, performance measurement (TWR, MWR), attribution, benchmarking, or GIPS reporting for asset managers, robo-advisors, or wealth platforms.

### Commands
- `/portfolio` - Analyze, rebalance, attribute performance for, or report on a portfolio.

### Skills
- **Portfolio Patterns** - Portfolio code: mean-variance optimization with transaction costs, drift-threshold rebalancing, tax-loss harvesting with wash sale avoidance, HIFO lot selection, and cash drag management, plus anti-patterns such as look-ahead bias.

## Install

```
/plugin install portfolio-management --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install portfolio-management@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Analyze portfolio drift and risk metrics
/portfolio analyze --portfolio-id PORT-001 --benchmark SPY

# Generate tax-aware rebalancing trades with 5% drift threshold
/portfolio rebalance --portfolio-id PORT-001 --threshold 0.05 --tax-aware

# Run Q3 performance attribution vs S&P 500
/portfolio attribute --portfolio-id PORT-001 --benchmark SPY --from 2024-07-01 --to 2024-09-30

# Generate annual GIPS-compliant performance report
/portfolio report --portfolio-id PORT-001 --from 2024-01-01 --to 2024-12-31
```

## Key Patterns

- Pattern: Mean-Variance Optimization with Transaction Cost Constraint
- Pattern: Threshold-Based Drift Monitoring
- Pattern: Tax-Loss Harvesting with Wash Sale Avoidance
- Pattern: HIFO Lot Selection for Selling
- Pattern: Cash Drag Management

## Related Plugins

Check the main README for related plugins in this collection.
