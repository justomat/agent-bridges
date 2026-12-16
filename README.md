# Agent Bridges

Monorepo for bridging shared Markdown agents and Agent Skills across Pi, Claude Code, Codex, and Google Antigravity.

## Packages

- [`packages/agent-bridge`](packages/agent-bridge/README.md) (`agent-bridge`) — Edit one Markdown file for each custom agent. Links it into Pi and writes native definitions for Claude Code, Codex, and Antigravity.
- [`packages/skill-bridge`](packages/skill-bridge/README.md) (`skill-bridge`) — Maintain one Agent Skill directory per skill. Validates `SKILL.md` frontmatter and links the skill directory into `~/.agents`, Pi, Claude Code, Codex, and Antigravity.

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run either tool directly from GitHub:

```sh
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/agent-bridge' agent-bridge --dry-run ~/my-agents
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/skill-bridge' skill-bridge --dry-run ~/my-skills
```

## Development and tests

Run tests for both packages from the repo root:

```sh
uv run --package agent-bridge python -B -m unittest discover -s packages/agent-bridge -v
uv run --package skill-bridge python -B -m unittest discover -s packages/skill-bridge -v
```
