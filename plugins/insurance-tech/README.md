# Insurance Tech

Claims processing, underwriting, policy management

## What's Included

### Agents
- **Insurtech Engineer** - Use this agent when building insurance systems for carriers or MGAs: quoting and binding, policy versioning and endorsements, claims intake and reserving, underwriting rule engines, premium rating, actuarial data feeds, or reinsurance tracking.

### Commands
- `/insurtech` - Generate a quote, bind a policy, process a claim, or produce an insurance regulatory report.

### Skills
- **Insurtech Patterns** - Insurance code: policy versioning with an endorsement trail, an FNOL claims workflow with reserve adequacy, a defensible underwriting rule engine, and reinsurance cession tracking, plus anti-patterns such as mutable policy terms.

## Install

```
/plugin install insurance-tech --marketplace Ormus-Solutions/LibreFinTech-Claude-Code
```

This works in one step on Claude Code 2.1.275 or later; if you already added the `libre-fintech` marketplace, run this instead:

```
/plugin install insurance-tech@libre-fintech
```

## Quick Start

1. Install the plugin (see Install above)
2. Use the agent for guided, multi-step workflows
3. Use the command for quick, targeted operations
4. Reference the skill for patterns and best practices

## Usage Examples

```
# Generate auto insurance quote for Texas applicant
/insurtech quote --line-of-business auto --state TX

# Bind quoted policy after acceptance
/insurtech bind --policy-id Q-2024-001234

# Open new claim for property damage
/insurtech claim --policy-id POL-2024-001234 --line-of-business property

# Generate 5-year loss run for reinsurance renewal
/insurtech report --line-of-business property --format pdf
```

## Key Patterns

- Pattern: Policy Versioning with Endorsement Trail
- Pattern: Claims FNOL Workflow with Reserve Adequacy
- Pattern: Underwriting Rule Engine with Regulatory Defensibility
- Pattern: Reinsurance Cession Tracking

## Related Plugins

Check the main README for related plugins in this collection.
