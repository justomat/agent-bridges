# Config Bridge

Maintain one portable YAML file for default permissions, command rules, and non-secret host preferences. Config Bridge merges only the managed keys into Pi, Claude Code, Codex, and Google Antigravity configs without overwriting unrelated local settings, comments, or credentials.

## Usage

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then preview and apply your config:

```sh
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/config-bridge' config-bridge --dry-run ~/config.yaml
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/config-bridge' config-bridge ~/config.yaml
```

Use `--target pi`, `--target claude`, `--target codex`, or `--target agy` to select hosts. Without `--target`, Config Bridge considers all four hosts.

## Config format

```yaml
permissions:
  mode: accept-edits # ask | accept-edits | plan | bypass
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

hosts:
  claude:
    effortLevel: xhigh
    autoCompactEnabled: true
  codex:
    model_reasoning_effort: medium
  pi:
    quietStartup: true
    defaultThinkingLevel: medium
  agy:
    colorScheme: dark
```

## Permission mapping

| Portable mode | Claude Code (`permissions.defaultMode`) | Codex (`approval_policy` / `sandbox_mode`) | Antigravity (`agentMode`) | Pi |
| --- | --- | --- | --- | --- |
| `ask` | `default` | `untrusted` / `workspace-write` | `""` | skipped |
| `accept-edits` | `acceptEdits` | `on-request` / `workspace-write` | `accept-edits` | skipped |
| `plan` | `plan` | `on-request` / `read-only` | `plan` | skipped |
| `bypass` | `bypassPermissions` | `never` / `danger-full-access` | `auto` | skipped |

`permissions.mode: bypass` disables approval prompts, so Config Bridge skips it unless you explicitly pass `--allow-bypass`.

Command prefix rules under `permissions.commands.{allow, ask, deny}` map to:

- **Claude Code**: `Bash(<cmd>:*)` entries in `permissions.{allow, ask, deny}` (non-`Bash` rules are preserved).
- **Codex**: a managed Starlark rules file in `$XDG_DATA_HOME/config-bridge/codex/config-bridge.rules`, symlinked to `~/.codex/rules/config-bridge.rules`.
- **Antigravity & Pi**: skipped (no portable command-rule config).

## Safety

- Rejects sensitive keys (`token`, `secret`, `password`, `api_key`, etc.) and credential-like values before writing anything.
- Preserves unrelated keys in JSON files and comments/tables in `~/.codex/config.toml`.
- Refuses to write through symlinked config files or overwrite unmanaged Codex `.rules` files.
- Respects `PI_CODING_AGENT_DIR`, `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `AGY_CONFIG_DIR`, and `XDG_DATA_HOME`.

## Tests

Run the unit tests from the repo root with:

```sh
uv run --package config-bridge python -B -m unittest discover -s packages/config-bridge -v
```
