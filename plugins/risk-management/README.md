# Risk Management

Market risk, credit risk, operational risk, VaR, stress testing

## What's Included

### Agents
- **Risk Engineer** - Use this agent when building risk systems: VaR and Expected Shortfall, VaR backtesting, credit risk metrics (PD, LGD, EAD, CECL, IFRS 9 staging), counterparty exposure and XVA, operational loss capture, stress testing, or real-time limit monitoring.

### Commands
- `/risk` - Calculate VaR, credit risk metrics, or stress test results, or monitor risk limits.

### Skills
- **Risk Patterns** - Risk code: VaR backtesting with the Basel traffic light, real-time limit monitoring, IFRS 9 stage migration tracking, and operational risk event capture, plus anti-patterns such as treating VaR as maximum loss.

## Install

```
/plugin install risk-management --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install risk-management@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Calculate 99% 10-day VaR using historical simulation
/risk var --portfolio-id PORT-001 --method historical --confidence 0.99 --horizon 10

# Compute CECL expected credit loss for loan portfolio
/risk credit --portfolio-id LOAN-BOOK-001

# Run DFAST severely adverse stress scenario
/risk stress --portfolio-id BANK-001 --scenario severely-adverse

# Check all risk limits for trading desk
/risk limits --portfolio-id EQUITY-DESK-001
```

## Key Patterns

- Pattern: VaR Backtesting (Basel Traffic Light)
- Pattern: Real-Time Risk Limit Monitoring
- Pattern: IFRS 9 Stage Migration Tracking
- Pattern: Operational Risk Event Capture

## Related Plugins

Check the main README for related plugins in this collection.
