# Cryptocurrency

Blockchain integration, wallet management, smart contracts

## What's Included

### Agents
- **Crypto Engineer** - Use this agent when building wallet generation or key custody, signing blockchain transactions, deploying or calling smart contracts, or integrating DeFi protocols on Ethereum-compatible chains or Bitcoin.

### Commands
- `/crypto` - Generate a wallet, sign a transaction, deploy a contract, or verify on-chain state.

### Skills
- **Crypto Patterns** - Crypto code: HD wallet derivation with secure randomness, EIP-1559 gas estimation, safe ERC-20 transfers, Safe multisig transactions, and private mempool MEV protection, plus key-handling anti-patterns.

## Install

```
/plugin install cryptocurrency --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install cryptocurrency@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Generate new Ethereum mainnet wallet
/crypto wallet --network mainnet

# Sign a Bitcoin transaction offline
/crypto sign --network bitcoin --tx <unsigned-psbt>

# Deploy ERC-20 token to Sepolia testnet
/crypto deploy --network sepolia --contract ./artifacts/MyToken.json

# Verify transaction confirmation and status
/crypto verify --network mainnet --tx 0xabc123...
```

## Key Patterns

- Pattern: HD Wallet Derivation with Secure Randomness
- Pattern: EIP-1559 Gas Estimation
- Pattern: ERC-20 Safe Transfer with Approval Check
- Pattern: Multisig Transaction via Safe (Gnosis Safe)
- Pattern: MEV Protection via Private Mempool

## Related Plugins

Check the main README for related plugins in this collection.
