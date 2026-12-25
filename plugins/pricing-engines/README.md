# Pricing Engines

Dynamic pricing, fee calculation, interest computation

## What's Included

### Agents
- **Pricing Engineer** - Use this agent when implementing fee schedules, interest calculations with day-count conventions, options pricing and Greeks, volatility surfaces, insurance premium rating, or real-time spread management.

### Commands
- `/pricing` - Calculate fees, interest, option prices, or insurance premiums with explicit precision and day-count rules.

### Skills
- **Pricing Patterns** - Pricing code: compound interest with correct day counts, implied volatility surface interpolation, fee audit trails, and Black-Scholes Greeks, plus anti-patterns such as floats for money.

## Install

```
/plugin install pricing-engines --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install pricing-engines@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Calculate quarterly AUM fee for $2.5M portfolio
/pricing fee --product subscription --principal 2500000

# Compute 90-day ACT/360 interest on $500k at 5.25%
/pricing interest --principal 500000 --rate 0.0525 --day-count ACT/360 --from 2024-01-15 --to 2024-04-15

# Price a call option: SPY $480, 45 DTE, 18% IV, 5.25% risk-free
/pricing option --product option --principal 480 --strike 480 --vol 0.18 --from 2024-01-01 --to 2024-02-15

# Calculate commercial property insurance premium
/pricing premium --product insurance --principal 1000000 --rate 0.003
```

## Key Patterns

- Pattern: Compound Interest with Correct Day Count
- Pattern: Implied Volatility Surface Interpolation
- Pattern: Fee Audit Trail
- Pattern: Black-Scholes Greeks for Risk Management

## Related Plugins

Check the main README for related plugins in this collection.
