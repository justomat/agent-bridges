# Agent Bridge

Edit one Markdown file for each custom agent. Agent Bridge links it into Pi and writes native definitions for Claude Code, Codex, and Google Antigravity. It does not add hooks or run code from an agent file.

## Install agents

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and the coding tools that you use. Run the bridge with your Markdown files or a directory of agent files. Add `--dry-run` to see the planned changes first.

```sh
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/agent-bridge' agent-bridge --dry-run ~/my-agents
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/agent-bridge' agent-bridge ~/my-agents
```

Use `--target pi`, `--target claude`, `--target codex`, or `--target agy` to select a tool. Repeat `--target` to select several tools. Without `--target`, the bridge considers all four tools. Install `@tintinweb/pi-subagents` once if you use Pi:

```sh
pi install npm:@tintinweb/pi-subagents
```

## Write an agent file

Start with YAML frontmatter, which is the block between the two `---` lines. Follow it with the agent instructions. Set `description` and use `name` or the filename without `.md` for the agent name.

```markdown
---
name: file-reviewer
description: Find references to a file or symbol and report the results.
tools: read, grep, find, ls
---
Return the matching paths and line numbers. Do not change files.
```

Pi reads the original file with all its settings. The other tools use the same description and instructions, with a lowercase name. They do not inherit Pi model names, skills, extensions, session settings, or extra frontmatter.

## Tool access

For Claude Code and Antigravity, use an explicit `tools` list. Separate entries with commas or use a YAML list. The bridge maps `read`, `grep`, `find`, `ls`, `bash`, `edit`, and `write` to native tools. It skips a definition if a tool or deny list has no supported mapping. An allowlist does not make `bash` read-only.

Codex has no equivalent allowlist for custom agents. It uses the parent session's tools and permissions. The bridge skips Codex by default. If you accept the parent session's permissions, install with:

```sh
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/agent-bridge' agent-bridge \
  --target codex --codex-inherit-permissions ~/my-agents
```

Use the appropriate parent sandbox and approvals in Codex. Use the Antigravity definitions as delegated subagents. Do not use `agy --agent` as a way to restrict the top-level session's tool access.

## Paths and updates

| Tool | Default load path |
| --- | --- |
| Pi | `~/.pi/agent/agents/*.md` |
| Claude Code | `~/.claude/agents/*.md` |
| Codex | `~/.codex/agents/*.toml` |
| Antigravity | `~/.gemini/config/agents/*.md` |

The bridge respects `PI_CODING_AGENT_DIR`, `CLAUDE_CONFIG_DIR`, and `CODEX_HOME`. Pi links to the source. The other tools link to generated files in `$XDG_DATA_HOME/agent-bridge` or `~/.local/share/agent-bridge`. Only the source is for editing.

After a source edit, run the same command again to refresh the generated files. The bridge refuses to replace unmanaged files or links (existing symlinks from legacy `agent-md-bridge` are migrated automatically). If a selected agent no longer meets its host's tool policy, the bridge removes its own link for that host. If you rename or delete a source, remove its old links manually.

## Verify the install

Open `/agents` in Pi. In Antigravity, run `agy -p '/agents'`. In Claude Code, the `system` initialization event in print mode with `--output-format stream-json --verbose` includes the registered agent names. In Codex, ask the parent session to delegate to your custom agent.

Run the adapter tests from the repo root with:

```sh
uv run --package agent-bridge python -B -m unittest discover -s packages/agent-bridge -v
```
