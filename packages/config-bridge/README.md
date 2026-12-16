# Config Bridge

Maintain one portable YAML file for default permissions, command rules, reasoning effort, extra directories, MCP servers, shared instructions, and non-secret host preferences. Config Bridge merges only managed keys into Pi, Claude Code, Codex, and Google Antigravity configs without overwriting unrelated local settings, comments, or credentials.

## Usage

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then preview and apply your config:

```sh
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/config-bridge' config-bridge --dry-run ~/config.yaml
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/config-bridge' config-bridge ~/config.yaml
```

Use `--target pi`, `--target claude`, `--target codex`, or `--target agy` to select hosts. Without `--target`, Config Bridge considers all four hosts.

## Config format

```yaml
effort: high # low | medium | high | xhigh
instructions: ./AGENTS.md

permissions:
  mode: accept-edits # ask | accept-edits | plan | bypass
  additional_directories:
    - /tmp
    - ~/src
  commands:
    allow:
      - "git status"
      - "git diff"
      - "rg"
    ask:
      - "git push"
    deny:
      - "rm -rf /"
      - "git push --force"

mcp_servers:
  docs:
    url: https://mcp.example.com/sse
    headers:
      X-Mode: read
  local-tools:
    command: npx
    args: ["-y", "@example/mcp-tools"]
    env:
      LOG_LEVEL: info

hosts:
  claude:
    autoCompactEnabled: true
  codex:
    model: gpt-5
  pi:
    quietStartup: true
  agy:
    colorScheme: dark
```

## Mappings

### Permission mode (`permissions.mode`)

| Portable mode | Claude Code (`permissions.defaultMode`) | Codex (`approval_policy` / `sandbox_mode`) | Antigravity (`agentMode`) | Pi |
| --- | --- | --- | --- | --- |
| `ask` | `default` | `untrusted` / `workspace-write` | `""` | skipped |
| `accept-edits` | `acceptEdits` | `on-request` / `workspace-write` | `accept-edits` | skipped |
| `plan` | `plan` | `on-request` / `read-only` | `plan` | skipped |
| `bypass` | `bypassPermissions` | `never` / `danger-full-access` | `auto` | skipped |

`permissions.mode: bypass` disables approval prompts, so Config Bridge skips it unless you explicitly pass `--allow-bypass`.

### Other portable keys

| Config key | Claude Code | Codex | Antigravity | Pi |
| --- | --- | --- | --- | --- |
| `effort` | `effortLevel` | `model_reasoning_effort` | skipped (`--effort`) | `defaultThinkingLevel` |
| `permissions.commands` | `permissions.{allow,ask,deny}` (`Bash(<cmd>:*)`) | `~/.codex/rules/config-bridge.rules` symlink | skipped | skipped |
| `permissions.additional_directories` | `permissions.additionalDirectories` | `sandbox_workspace_write.writable_roots` | skipped (`--add-dir`) | skipped |
| `mcp_servers` | `~/.claude.json` (`mcpServers`) | `~/.codex/config.toml` (`[mcp_servers.*]`) | `~/.gemini/config/mcp_config.json` (`mcpServers`) | skipped |
| `instructions` | `~/.claude/CLAUDE.md` symlink | `~/.codex/AGENTS.md` symlink | `~/.gemini/config/AGENTS.md` symlink | `~/.pi/agent/AGENTS.md` symlink |

## Safety

- Rejects sensitive keys (`token`, `secret`, `password`, `api_key`, etc.) and credential-like values (including tokens in MCP headers/args/URLs) before writing anything.
- Preserves unrelated keys in JSON files and comments/tables in `~/.codex/config.toml`.
- Refuses to write through symlinked config files or overwrite unmanaged instruction files or Codex `.rules` files.
- Respects `PI_CODING_AGENT_DIR`, `CLAUDE_CONFIG_DIR`, `CLAUDE_USER_CONFIG`, `CODEX_HOME`, `AGY_CONFIG_DIR`, `AGY_GLOBAL_DIR`, and `XDG_DATA_HOME`.

## Tests

Run the unit tests from the repo root with:

```sh
uv run --package config-bridge python -B -m unittest discover -s packages/config-bridge -v
```
