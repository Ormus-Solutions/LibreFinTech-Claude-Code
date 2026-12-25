# Market Data

Market data feeds, tick data, OHLCV, normalization

## What's Included

### Agents
- **Market Data Engineer** - Use this agent when integrating market data feeds, storing tick data, building OHLCV bars, adjusting for splits and dividends, detecting gaps and bad prints, parsing FIX/FAST, or managing reference data for backtesting, risk, or reporting.

### Commands
- `/market-data` - Subscribe to feeds, query historical prices, normalize tick data, or backfill corporate action adjustments.

### Skills
- **Market Data Patterns** - Market data code: split-adjusted price series, gap detection against an exchange calendar, outlier detection, and tick-to-OHLCV aggregation, plus anti-patterns such as mixing adjusted and unadjusted prices.

## Install

```
/plugin install market-data --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install market-data@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Subscribe to real-time quotes for S&P 500 ETF via Bloomberg
/market-data subscribe --symbols SPY,QQQ,IWM --provider bloomberg

# Get 5 years of daily OHLCV for Apple, adjusted for corporate actions
/market-data query --symbols AAPL --from 2020-01-01 --to 2024-12-31 --frequency 1d --adjusted

# Normalize a raw feed file from Refinitiv
/market-data normalize --provider refinitiv --path ./raw-ticks/refinitiv-2024-11-01.csv

# Backfill Apple after loading new dividend data
/market-data backfill --symbols AAPL --from 2020-01-01
```

## Key Patterns

- Pattern: Split-Adjusted Price Series
- Pattern: Time Series Gap Detection
- Pattern: Outlier Detection for Price Validation
- Pattern: Tick Aggregation to OHLCV Bars

## Related Plugins

Check the main README for related plugins in this collection.
