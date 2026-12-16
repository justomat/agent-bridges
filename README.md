# Agent Bridges

Monorepo for bridging shared Markdown agents, Agent Skills, and portable configs/permissions across Pi, Claude Code, Codex, and Google Antigravity.

## Packages

- [`packages/agent-bridge`](packages/agent-bridge/README.md) (`agent-bridge`) — Edit one Markdown file for each custom agent. Links it into Pi and writes native definitions for Claude Code, Codex, and Antigravity.
- [`packages/skill-bridge`](packages/skill-bridge/README.md) (`skill-bridge`) — Maintain one Agent Skill directory per skill. Validates `SKILL.md` frontmatter and links the skill directory into `~/.agents`, Pi, Claude Code, Codex, and Antigravity.
- [`packages/config-bridge`](packages/config-bridge/README.md) (`config-bridge`) — Maintain one YAML file for default permissions, command rules, and portable host settings. Merges managed keys into Pi, Claude Code, Codex, and Antigravity configs without overwriting local state.

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run any tool directly from GitHub:

```sh
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/agent-bridge' agent-bridge --dry-run ~/my-agents
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/skill-bridge' skill-bridge --dry-run ~/my-skills
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/config-bridge' config-bridge --dry-run ~/config.yaml
```

## Development and tests

Run tests for all packages from the repo root:

```sh
uv run --package agent-bridge python -B -m unittest discover -s packages/agent-bridge -v
uv run --package skill-bridge python -B -m unittest discover -s packages/skill-bridge -v
uv run --package config-bridge python -B -m unittest discover -s packages/config-bridge -v
```
