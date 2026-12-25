# Financial Security

PCI DSS, encryption, tokenization, secure transactions

## What's Included

### Agents
- **Finsec Engineer** - Use this agent when reducing PCI DSS scope, tokenizing card numbers, designing KMS or HSM key hierarchies and rotation, encrypting sensitive fields, hardening TLS for financial APIs, or scanning code and data for exposed cardholder data.

### Commands
- `/fin-security` - Audit PCI scope, tokenize card data, rotate encryption keys, or scan for exposed sensitive data.

### Skills
- **Fin Security Patterns** - Security code: PCI scope reduction with a hosted payment page, field-level encryption under a KMS key hierarchy, TLS hardening for financial APIs, and HSM key ceremony documentation, plus anti-patterns such as stored PANs and shared tenant keys.

## Install

```
/plugin install financial-security --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install financial-security@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Run PCI DSS gap assessment for a Level 2 merchant
/fin-security audit --pci-level 2 --saq-type d

# Tokenize a batch of PANs from legacy database migration
/fin-security tokenize --tokenization-method vault --path ./migration/pan-export.csv

# Rotate DEKs for the payments vault
/fin-security rotate-keys --key-type dek

# Scan application logs for inadvertent PAN exposure
/fin-security scan --path ./logs/
```

## Key Patterns

- Pattern: PCI Scope Reduction via Hosted Payment Page
- Pattern: Field-Level Encryption with KMS Key Hierarchy
- Pattern: TLS Configuration Hardening for Financial APIs
- Pattern: HSM-Backed Key Ceremony Documentation

## Related Plugins

Check the main README for related plugins in this collection.
