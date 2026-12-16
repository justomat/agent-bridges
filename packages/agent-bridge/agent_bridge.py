from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

from ruamel.yaml import YAML, YAMLError


TOOLS = {
    "claude": {
        "read": "Read", "bash": "Bash", "grep": "Grep", "find": "Glob",
        "ls": "Glob", "edit": "Edit", "write": "Write",
    },
    "agy": {
        "read": "view_file", "bash": "run_command", "grep": "grep_search",
        "find": "find_by_name", "ls": "list_dir", "edit": "replace_file_content",
        "write": "write_to_file",
    },
}
TARGETS = ("pi", "claude", "codex", "agy")
PI_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,63}\Z")
FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)", re.M | re.S)


@dataclass(frozen=True)
class Agent:
    source: Path
    name: str
    description: str
    metadata: dict
    body: str

    @classmethod
    def read(cls, path: Path) -> Agent:
        text = path.read_text(encoding="utf-8-sig")
        match = FRONTMATTER.match(text)
        if not match:
            raise ValueError(f"{path}: expected YAML frontmatter between '---' lines")
        try:
            metadata = YAML(typ="safe").load(match[1])
        except YAMLError as exc:
            raise ValueError(f"{path}: invalid or duplicate YAML frontmatter") from exc
        if not isinstance(metadata, dict):
            raise ValueError(f"{path}: frontmatter must be a mapping")
        name = metadata.get("name", path.stem)
        if not isinstance(name, str) or not PI_NAME.fullmatch(name):
            raise ValueError(f"{path}: name must use 1–64 ASCII letters, digits or hyphens, starting with a letter or digit")
        description = metadata.get("description")
        if not isinstance(description, str) or not description.strip():
            raise ValueError(f"{path}: description must be a nonempty string")
        body = text[match.end():]
        if not body.strip():
            raise ValueError(f"{path}: instructions must not be empty")
        return cls(path.resolve(strict=True), name, description, metadata, body)


class UnmappedPolicy(ValueError):
    pass


def tool_list(agent: Agent, target: str) -> list[str]:
    if agent.metadata.get("disallowed_tools") or agent.metadata.get("disallowedTools"):
        raise UnmappedPolicy("deny lists do not have a portable mapping")
    value = agent.metadata.get("tools")
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list) or not value or any(
        not isinstance(tool, str) or not tool.strip() for tool in value
    ):
        raise UnmappedPolicy("expected an explicit, nonempty tools allowlist")
    mapping = TOOLS[target]
    aliases = {"glob": "find", "multiedit": "edit"}
    names = [tool.strip().lower() for tool in value]
    normalized = [aliases.get(tool, tool) for tool in names]
    unknown = sorted(set(normalized) - mapping.keys())
    if unknown:
        raise UnmappedPolicy(f"cannot map tools: {', '.join(unknown)}")
    return list(dict.fromkeys(mapping[tool] for tool in normalized))


def quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def render(agent: Agent, target: str, codex_inherit: bool) -> str:
    name = quoted(agent.name.lower())
    description = quoted(agent.description)
    if target == "codex":
        if not codex_inherit:
            raise UnmappedPolicy("Codex inherits its parent's permissions; use --codex-inherit-permissions to opt in")
        return f"name = {name}\ndescription = {description}\ndeveloper_instructions = {quoted(agent.body)}\n"
    tools = "".join(f"  - {tool}\n" for tool in tool_list(agent, target))
    return f"---\nname: {name}\ndescription: {description}\ntools:\n{tools}---\n{agent.body}"


def env_path(name: str, default: Path) -> Path:
    return Path(os.environ.get(name) or default).expanduser().absolute()


def directories() -> dict[str, Path]:
    home = Path.home()
    return {
        "pi": env_path("PI_CODING_AGENT_DIR", home / ".pi/agent") / "agents",
        "claude": env_path("CLAUDE_CONFIG_DIR", home / ".claude") / "agents",
        "codex": env_path("CODEX_HOME", home / ".codex") / "agents",
        "agy": home / ".gemini/config/agents",
    }


@dataclass(frozen=True)
class Install:
    host: str
    link: Path
    destination: Path
    action: str
    content: str | None = None
    reason: str = ""

    def apply(self, dry_run: bool) -> None:
        prefix = "would " if dry_run and self.action != "skip" else ""
        label = f"{self.host}: {prefix}{self.action} {self.link}"
        if self.reason:
            label += f" ({self.reason})"
        if not dry_run:
            if self.action == "withdraw":
                self.link.unlink()
            elif self.action in {"link", "refresh"}:
                if self.content is not None:
                    write_output(self.destination, self.content)
                if self.action == "link":
                    self.link.parent.mkdir(parents=True, exist_ok=True)
                    self.link.symlink_to(self.destination)
                elif self.link.is_symlink() and self.link.readlink() != self.destination:
                    self.link.unlink()
                    self.link.symlink_to(self.destination)
        print(label)


def write_output(path: Path, content: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_file() and path.read_text(encoding="utf-8") == content:
        return
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
        try:
            output.write(content)
            output.close()
            os.replace(output.name, path)
        finally:
            Path(output.name).unlink(missing_ok=True)


def plan(agent: Agent, host: str, folder: Path, data: Path, codex_inherit: bool) -> Install:
    if host == "pi":
        link = folder / f"{agent.name}.md"
        # Pi uses the name from frontmatter, even when the filename differs.
        # In-place sources do not get a second definition under another name.
        if folder.resolve() == agent.source.parent:
            link = agent.source
        if link.exists() and link.samefile(agent.source):
            return Install(host, link, agent.source, "keep")
        require_vacant(link)
        return Install(host, link, agent.source, "link")

    suffix = ".toml" if host == "codex" else ".md"
    filename = agent.name.lower() + suffix
    link = folder / filename
    destination = data / host / filename
    legacy_destination = data.parent / "agent-md-bridge" / host / filename
    owned = link.is_symlink() and link.readlink() in {destination, legacy_destination}
    # On a case-sensitive file system, a differently cased entry can still
    # collide in the host's name lookup. Do not install a second one.
    if folder.is_dir():
        for other in folder.iterdir():
            if other.name.lower() == filename and other.name != filename:
                require_vacant(other)
    try:
        content = render(agent, host, codex_inherit)
    except UnmappedPolicy as exc:
        return Install(host, link, destination, "withdraw" if owned else "skip", reason=str(exc))
    if not owned:
        require_vacant(link)
    if destination.is_symlink() or (destination.exists() and not destination.is_file()):
        raise ValueError(f"refusing to write through non-regular output: {destination}")
    return Install(host, link, destination, "refresh" if owned else "link", content)


def require_vacant(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise ValueError(f"refusing to replace an unmanaged file or link: {path}")


def load_agents(sources: list[Path]) -> list[Agent]:
    agents = {}
    for source in sources:
        paths = sorted(source.glob("*.md")) if source.is_dir() else [source]
        if not paths:
            raise ValueError(f"{source}: no Markdown agent files")
        for path in paths:
            agent = Agent.read(path)
            key = agent.name.lower()
            if key in agents:
                raise ValueError(f"duplicate agent name {key}: {agents[key].source} and {path}")
            agents[key] = agent
    return list(agents.values())


def main() -> int:
    parser = argparse.ArgumentParser(description="Install shared Markdown agents.")
    parser.add_argument("sources", nargs="+", type=Path, metavar="SOURCE", help="Markdown file or directory of Markdown agents")
    parser.add_argument("--target", action="append", choices=TARGETS, help="host to install for; repeat to select several (default: all)")
    parser.add_argument("--dry-run", action="store_true", help="show actions without writing any files")
    parser.add_argument("--codex-inherit-permissions", action="store_true", help="allow Codex agents to inherit all parent tools and permissions")
    args = parser.parse_args()
    try:
        hosts = directories()
        data = env_path("XDG_DATA_HOME", Path.home() / ".local/share") / "agent-bridge"
        targets = dict.fromkeys(args.target or TARGETS)
        actions = [plan(agent, host, hosts[host], data, args.codex_inherit_permissions)
                   for agent in load_agents(args.sources) for host in targets]
        for action in actions:
            action.apply(args.dry_run)
    except (OSError, ValueError) as exc:
        print(f"agent-bridge: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
