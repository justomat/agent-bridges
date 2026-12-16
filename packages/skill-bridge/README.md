# Skill Bridge

Maintain one Agent Skill directory per skill. Skill Bridge validates each `SKILL.md` and links the skill directory into `~/.agents`, Pi, Claude Code, Codex, and Google Antigravity. It does not copy files, add hooks, or run code from a skill.

## Install skills

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and the coding tools that you use. Run the bridge with one or more skill directories, `SKILL.md` files, or parent directories of skills. Add `--dry-run` to preview actions first.

```sh
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/skill-bridge' skill-bridge --dry-run ~/my-skills
uvx --from 'git+https://github.com/justomat/agent-bridges#subdirectory=packages/skill-bridge' skill-bridge ~/my-skills
```

Use `--target agents`, `--target pi`, `--target claude`, `--target codex`, or `--target agy` to select a host. Repeat `--target` to select several hosts. Without `--target`, the bridge links all five hosts.

## Skill layout and validation

Each skill lives in a directory containing `SKILL.md` and optional helper folders such as `scripts/`, `references/`, or `examples/`. `SKILL.md` must start with YAML frontmatter between `---` lines and include:

- `name`: 1–64 lowercase ASCII letters, digits, or hyphens, starting with a letter or digit (defaults to the directory name).
- `description`: a nonempty string.
- Optional `disable-model-invocation`: must be a top-level boolean, not nested under `metadata`.
- Nonempty Markdown instructions after the frontmatter.

```markdown
---
name: release-check
description: Verify build artifacts and changelog entries before tagging a release.
---
Run the release checklist and report any missing items.
```

The bridge validates all inputs and plans all links before writing anything. It rejects duplicate skill names, duplicate YAML keys, and broken symlinks.

## Paths and updates

| Target | Default load path |
| --- | --- |
| Shared (`agents`) | `~/.agents/skills/<name>` |
| Pi (`pi`) | `~/.pi/agent/skills/<name>` |
| Claude Code (`claude`) | `~/.claude/skills/<name>` |
| Codex (`codex`) | `~/.codex/skills/<name>` |
| Antigravity (`agy`) | `~/.gemini/config/skills/<name>` |

The bridge respects `PI_CODING_AGENT_DIR`, `CLAUDE_CONFIG_DIR`, and `CODEX_HOME`. Every target links directly to the resolved skill directory, so edits to the source apply everywhere immediately.

Existing links that already resolve to the same skill directory are kept as-is. The bridge refuses to replace unmanaged files, directories, or foreign/dangling links. If you rename or delete a source skill, remove its old links manually.

## Tests

Run the unit tests from the repo root with:

```sh
uv run --package skill-bridge python -B -m unittest discover -s packages/skill-bridge -v
```
