from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shlex
import sys
from tempfile import NamedTemporaryFile
from typing import Any

from ruamel.yaml import YAML, YAMLError
import tomlkit


TARGETS = ("pi", "claude", "codex", "agy")
MODES = ("ask", "accept-edits", "plan", "bypass")
COMMAND_ACTIONS = ("allow", "ask", "deny")

CLAUDE_MODES = {
    "ask": "default",
    "accept-edits": "acceptEdits",
    "plan": "plan",
    "bypass": "bypassPermissions",
}
CODEX_MODES = {
    "ask": ("untrusted", "workspace-write"),
    "accept-edits": ("on-request", "workspace-write"),
    "plan": ("on-request", "read-only"),
    "bypass": ("never", "danger-full-access"),
}
AGY_MODES = {
    "ask": "",
    "accept-edits": "accept-edits",
    "plan": "plan",
    "bypass": "auto",
}
CODEX_DECISIONS = {
    "allow": "allow",
    "ask": "prompt",
    "deny": "forbidden",
}

SENSITIVE_KEY = re.compile(
    r"(?i)(?:^|[_-])(?:token|secret|password|passwd|api[_-]?key|authorization|device[_-]?id|cookie|credential)s?(?:$|[_-])"
)
SENSITIVE_VALUE = re.compile(
    r"(?i)-----BEGIN\s+[^\n]*PRIVATE\s+KEY|(?:gh[pousr]_|glpat-|sk-|AKIA)[\w-]{16,}|bearer[ \t]+[\w.-]{8,}|https?://[^/\s]+:[^/\s]+@"
)


@dataclass(frozen=True)
class CommandRules:
    allow: tuple[tuple[str, ...], ...] = ()
    ask: tuple[tuple[str, ...], ...] = ()
    deny: tuple[tuple[str, ...], ...] = ()

    @property
    def empty(self) -> bool:
        return not (self.allow or self.ask or self.deny)


@dataclass(frozen=True)
class Config:
    source: Path
    mode: str | None
    commands: CommandRules | None
    hosts: dict[str, dict[str, Any]]

    @classmethod
    def read(cls, path: Path) -> Config:
        resolved = path.resolve(strict=True)
        if not resolved.is_file():
            raise ValueError(f"{path}: expected a YAML config file")
        try:
            raw = YAML(typ="safe").load(resolved.read_text(encoding="utf-8-sig"))
        except YAMLError as exc:
            raise ValueError(f"{path}: invalid or duplicate YAML") from exc
        if not isinstance(raw, dict):
            raise ValueError(f"{path}: top-level config must be a mapping")
        unknown_top = sorted(set(raw) - {"permissions", "hosts"})
        if unknown_top:
            raise ValueError(f"{path}: unknown top-level keys: {', '.join(unknown_top)}")

        mode: str | None = None
        commands: CommandRules | None = None
        if "permissions" in raw and raw["permissions"] is not None:
            perms = raw["permissions"]
            if not isinstance(perms, dict):
                raise ValueError(f"{path}: permissions must be a mapping")
            unknown_perms = sorted(set(perms) - {"mode", "commands"})
            if unknown_perms:
                raise ValueError(f"{path}: unknown permissions keys: {', '.join(unknown_perms)}")
            if "mode" in perms and perms["mode"] is not None:
                mode = perms["mode"]
                if not isinstance(mode, str) or mode not in MODES:
                    raise ValueError(f"{path}: permissions.mode must be one of {', '.join(MODES)}")
            if "commands" in perms and perms["commands"] is not None:
                commands = parse_commands(path, perms["commands"])

        hosts: dict[str, dict[str, Any]] = {}
        if "hosts" in raw and raw["hosts"] is not None:
            raw_hosts = raw["hosts"]
            if not isinstance(raw_hosts, dict):
                raise ValueError(f"{path}: hosts must be a mapping")
            unknown_hosts = sorted(set(raw_hosts) - set(TARGETS))
            if unknown_hosts:
                raise ValueError(f"{path}: unknown hosts: {', '.join(unknown_hosts)}")
            for host, settings in raw_hosts.items():
                if settings is None:
                    continue
                if not isinstance(settings, dict):
                    raise ValueError(f"{path}: hosts.{host} must be a mapping")
                check_safe_mapping(path, settings, f"hosts.{host}")
                hosts[host] = settings

        if mode is None and commands is None and not hosts:
            raise ValueError(f"{path}: config has no permissions or host settings")
        return cls(resolved, mode, commands, hosts)


def parse_commands(path: Path, raw: Any) -> CommandRules:
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: permissions.commands must be a mapping")
    unknown = sorted(set(raw) - set(COMMAND_ACTIONS))
    if unknown:
        raise ValueError(f"{path}: unknown permissions.commands keys: {', '.join(unknown)}")
    parsed: dict[str, tuple[tuple[str, ...], ...]] = {}
    seen: dict[tuple[str, ...], str] = {}
    for action in COMMAND_ACTIONS:
        entries = raw.get(action)
        if entries is None:
            parsed[action] = ()
            continue
        if not isinstance(entries, list):
            raise ValueError(f"{path}: permissions.commands.{action} must be a list")
        tokens_list: list[tuple[str, ...]] = []
        for item in entries:
            if not isinstance(item, str) or not item.strip() or any(ch in item for ch in "\r\n\0"):
                raise ValueError(f"{path}: invalid command pattern in permissions.commands.{action}: {item!r}")
            try:
                tokens = tuple(shlex.split(item))
            except ValueError as exc:
                raise ValueError(f"{path}: malformed command pattern {item!r}: {exc}") from exc
            if not tokens:
                raise ValueError(f"{path}: empty command pattern in permissions.commands.{action}")
            if tokens in seen:
                raise ValueError(
                    f"{path}: duplicate command pattern {item!r} in {seen[tokens]} and {action}"
                )
            seen[tokens] = action
            tokens_list.append(tokens)
        parsed[action] = tuple(tokens_list)
    return CommandRules(parsed["allow"], parsed["ask"], parsed["deny"])


def check_safe_mapping(path: Path, data: Any, prefix: str) -> None:
    if isinstance(data, dict):
        for key, value in data.items():
            if not isinstance(key, str) or SENSITIVE_KEY.search(key):
                raise ValueError(f"{path}: refusing sensitive or invalid key {prefix}.{key}")
            check_safe_mapping(path, value, f"{prefix}.{key}")
    elif isinstance(data, list):
        for idx, item in enumerate(data):
            check_safe_mapping(path, item, f"{prefix}[{idx}]")
    elif isinstance(data, str):
        if "\0" in data or SENSITIVE_VALUE.search(data):
            raise ValueError(f"{path}: refusing sensitive value at {prefix}")


def env_path(name: str, default: Path) -> Path:
    return Path(os.environ.get(name) or default).expanduser().absolute()


def host_paths() -> dict[str, Path]:
    home = Path.home()
    return {
        "pi": env_path("PI_CODING_AGENT_DIR", home / ".pi/agent") / "settings.json",
        "claude": env_path("CLAUDE_CONFIG_DIR", home / ".claude") / "settings.json",
        "codex": env_path("CODEX_HOME", home / ".codex") / "config.toml",
        "agy": env_path("AGY_CONFIG_DIR", home / ".gemini/antigravity-cli") / "settings.json",
    }


def codex_rules_path() -> Path:
    return env_path("CODEX_HOME", Path.home() / ".codex") / "rules" / "config-bridge.rules"


def deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def deep_merge_toml(doc: Any, patch: dict[str, Any]) -> None:
    for key, value in patch.items():
        if isinstance(value, dict):
            existing = doc.get(key)
            if isinstance(existing, dict):
                deep_merge_toml(existing, value)
            else:
                table = tomlkit.table()
                deep_merge_toml(table, value)
                doc[key] = table
        else:
            doc[key] = value


def format_claude_bash(tokens: tuple[str, ...]) -> str:
    return f"Bash({shlex.join(tokens)}:*)"


def render_codex_rules(commands: CommandRules) -> str:
    lines = ["# Generated by config-bridge. Edit the source config, not this file."]
    for action in COMMAND_ACTIONS:
        decision = CODEX_DECISIONS[action]
        for tokens in getattr(commands, action):
            pattern = json.dumps(list(tokens), ensure_ascii=False)
            lines.append(f'prefix_rule(pattern={pattern}, decision="{decision}")')
    return "\n".join(lines) + "\n"


def check_regular_target(path: Path) -> None:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"refusing to write through non-regular file or symlink: {path}")


def write_output(path: Path, content: str, preserve_mode: bool = True) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    mode = (path.stat().st_mode & 0o777) if (preserve_mode and path.is_file()) else 0o600
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
        try:
            output.write(content)
            output.close()
            os.chmod(output.name, mode)
            os.replace(output.name, path)
        finally:
            Path(output.name).unlink(missing_ok=True)


@dataclass(frozen=True)
class Action:
    host: str
    target: Path
    kind: str  # create, update, keep, skip, link, refresh, withdraw
    content: str | None = None
    destination: Path | None = None
    reason: str = ""

    def apply(self, dry_run: bool) -> None:
        prefix = "would " if dry_run and self.kind not in {"keep", "skip"} else ""
        label = f"{self.host}: {prefix}{self.kind} {self.target}"
        if self.reason:
            label += f" ({self.reason})"
        if not dry_run:
            if self.kind in {"create", "update"}:
                assert self.content is not None
                write_output(self.target, self.content, preserve_mode=(self.kind == "update"))
            elif self.kind == "withdraw":
                self.target.unlink()
            elif self.kind in {"link", "refresh"}:
                assert self.destination is not None and self.content is not None
                if not (self.destination.is_file() and self.destination.read_text(encoding="utf-8") == self.content):
                    write_output(self.destination, self.content, preserve_mode=False)
                if self.kind == "link":
                    self.target.parent.mkdir(parents=True, exist_ok=True)
                    self.target.symlink_to(self.destination)
        print(label)


def plan_json_host(host: str, target: Path, patch: dict[str, Any], skip_reason: str = "") -> Action:
    if not patch:
        return Action(host, target, "skip", reason=skip_reason or "no settings for this host")
    check_regular_target(target)
    if target.exists():
        raw = target.read_text(encoding="utf-8")
        try:
            current = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{target}: invalid JSON") from exc
        if not isinstance(current, dict):
            raise ValueError(f"{target}: expected a JSON object")
        merged = deep_merge(current, patch)
        if merged == current:
            return Action(host, target, "keep")
        rendered = json.dumps(merged, indent=2, ensure_ascii=False) + "\n"
        return Action(host, target, "update", content=rendered)
    rendered = json.dumps(patch, indent=2, ensure_ascii=False) + "\n"
    return Action(host, target, "create", content=rendered)


def plan_claude(config: Config, target: Path, allow_bypass: bool) -> Action:
    patch: dict[str, Any] = dict(config.hosts.get("claude", {}))
    reasons: list[str] = []
    perms_patch: dict[str, Any] = {}

    if config.mode is not None:
        if config.mode == "bypass" and not allow_bypass:
            reasons.append("bypass mode disables approval prompts; pass --allow-bypass to opt in")
        else:
            perms_patch["defaultMode"] = CLAUDE_MODES[config.mode]

    if config.commands is not None:
        existing_perms: dict[str, Any] = {}
        if target.exists():
            check_regular_target(target)
            try:
                loaded = json.loads(target.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{target}: invalid JSON") from exc
            if isinstance(loaded, dict) and isinstance(loaded.get("permissions"), dict):
                existing_perms = loaded["permissions"]
        for action in COMMAND_ACTIONS:
            existing_list = existing_perms.get(action, [])
            if not isinstance(existing_list, list):
                existing_list = []
            non_bash = [entry for entry in existing_list if not (isinstance(entry, str) and entry.startswith("Bash("))]
            rendered_bash = [format_claude_bash(tokens) for tokens in getattr(config.commands, action)]
            combined = list(dict.fromkeys([*non_bash, *rendered_bash]))
            if combined or action in existing_perms:
                perms_patch[action] = combined

    if perms_patch:
        patch = deep_merge(patch, {"permissions": perms_patch})

    action = plan_json_host("claude", target, patch, skip_reason="; ".join(reasons))
    if reasons and action.kind != "skip":
        return Action(action.host, action.target, action.kind, action.content, action.destination, "; ".join(reasons))
    return action


def plan_codex(config: Config, target: Path, rules_link: Path, data: Path, allow_bypass: bool) -> list[Action]:
    actions: list[Action] = []
    patch: dict[str, Any] = dict(config.hosts.get("codex", {}))
    reasons: list[str] = []

    if config.mode is not None:
        if config.mode == "bypass" and not allow_bypass:
            reasons.append("bypass mode disables approval prompts; pass --allow-bypass to opt in")
        else:
            approval, sandbox = CODEX_MODES[config.mode]
            patch["approval_policy"] = approval
            patch["sandbox_mode"] = sandbox

    if not patch:
        actions.append(Action("codex", target, "skip", reason="; ".join(reasons) or "no settings for this host"))
    else:
        check_regular_target(target)
        if target.exists():
            raw = target.read_text(encoding="utf-8")
            try:
                doc = tomlkit.parse(raw)
            except Exception as exc:
                raise ValueError(f"{target}: invalid TOML") from exc
            before = doc.unwrap()
            deep_merge_toml(doc, patch)
            if doc.unwrap() == before:
                actions.append(Action("codex", target, "keep", reason="; ".join(reasons)))
            else:
                rendered = tomlkit.dumps(doc)
                if not rendered.endswith("\n"):
                    rendered += "\n"
                actions.append(Action("codex", target, "update", content=rendered, reason="; ".join(reasons)))
        else:
            doc = tomlkit.document()
            deep_merge_toml(doc, patch)
            rendered = tomlkit.dumps(doc)
            if not rendered.endswith("\n"):
                rendered += "\n"
            actions.append(Action("codex", target, "create", content=rendered, reason="; ".join(reasons)))

    rules_dest = data / "codex" / "config-bridge.rules"
    owned = rules_link.is_symlink() and rules_link.readlink() == rules_dest
    if config.commands is not None and not config.commands.empty:
        if not owned and (rules_link.exists() or rules_link.is_symlink()):
            raise ValueError(f"refusing to replace an unmanaged file or link: {rules_link}")
        check_regular_target(rules_dest)
        rules_content = render_codex_rules(config.commands)
        actions.append(Action("codex", rules_link, "refresh" if owned else "link", content=rules_content, destination=rules_dest))
    elif config.commands is not None and owned:
        actions.append(Action("codex", rules_link, "withdraw", destination=rules_dest, reason="commands list is empty"))

    return actions


def plan_agy(config: Config, target: Path, allow_bypass: bool) -> Action:
    patch: dict[str, Any] = dict(config.hosts.get("agy", {}))
    reasons: list[str] = []

    if config.mode is not None:
        if config.mode == "bypass" and not allow_bypass:
            reasons.append("bypass mode disables approval prompts; pass --allow-bypass to opt in")
        else:
            patch["agentMode"] = AGY_MODES[config.mode]

    if config.commands is not None and not config.commands.empty:
        reasons.append("Antigravity has no portable command-rule config")

    action = plan_json_host("agy", target, patch, skip_reason="; ".join(reasons))
    if reasons and action.kind != "skip":
        return Action(action.host, action.target, action.kind, action.content, action.destination, "; ".join(reasons))
    return action


def plan_pi(config: Config, target: Path) -> Action:
    patch: dict[str, Any] = dict(config.hosts.get("pi", {}))
    reasons: list[str] = []
    if config.mode is not None or (config.commands is not None and not config.commands.empty):
        reasons.append("Pi has no built-in approval mode or command-rule config")
    action = plan_json_host("pi", target, patch, skip_reason="; ".join(reasons))
    if reasons and action.kind != "skip":
        return Action(action.host, action.target, action.kind, action.content, action.destination, "; ".join(reasons))
    return action


def plan_all(config: Config, targets: list[str], allow_bypass: bool) -> list[Action]:
    paths = host_paths()
    data = env_path("XDG_DATA_HOME", Path.home() / ".local/share") / "config-bridge"
    actions: list[Action] = []
    for host in targets:
        if host == "claude":
            actions.append(plan_claude(config, paths["claude"], allow_bypass))
        elif host == "codex":
            actions.extend(plan_codex(config, paths["codex"], codex_rules_path(), data, allow_bypass))
        elif host == "agy":
            actions.append(plan_agy(config, paths["agy"], allow_bypass))
        elif host == "pi":
            actions.append(plan_pi(config, paths["pi"]))
    return actions


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync portable permissions and settings across coding agents.")
    parser.add_argument("source", type=Path, metavar="CONFIG", help="YAML config file")
    parser.add_argument(
        "--target",
        action="append",
        choices=TARGETS,
        help="host to update; repeat to select several (default: all)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show planned actions without writing any files",
    )
    parser.add_argument(
        "--allow-bypass",
        action="store_true",
        help="allow permissions.mode: bypass (disables approval prompts)",
    )
    args = parser.parse_args()
    try:
        config = Config.read(args.source)
        targets = list(dict.fromkeys(args.target or TARGETS))
        actions = plan_all(config, targets, args.allow_bypass)
        for action in actions:
            action.apply(args.dry_run)
    except (OSError, ValueError) as exc:
        print(f"config-bridge: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
