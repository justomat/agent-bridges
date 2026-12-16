from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import re
import sys

from ruamel.yaml import YAML, YAMLError


TARGETS = ("agents", "pi", "claude", "codex", "agy")
SKILL_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z")
FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)", re.M | re.S)


@dataclass(frozen=True)
class Skill:
    source: Path
    name: str
    description: str

    @classmethod
    def read(cls, directory: Path) -> Skill:
        resolved = directory.resolve(strict=True)
        if not resolved.is_dir():
            raise ValueError(f"{directory}: expected a skill directory")
        skill_file = resolved / "SKILL.md"
        if not skill_file.is_file():
            raise ValueError(f"{directory}: missing SKILL.md")
        text = skill_file.read_text(encoding="utf-8-sig")
        match = FRONTMATTER.match(text)
        if not match:
            raise ValueError(f"{skill_file}: expected YAML frontmatter between '---' lines")
        try:
            metadata = YAML(typ="safe").load(match[1])
        except YAMLError as exc:
            raise ValueError(f"{skill_file}: invalid or duplicate YAML frontmatter") from exc
        if not isinstance(metadata, dict):
            raise ValueError(f"{skill_file}: frontmatter must be a mapping")
        name = metadata.get("name", directory.name)
        if not isinstance(name, str) or not SKILL_NAME.fullmatch(name):
            raise ValueError(
                f"{skill_file}: name must use 1–64 lowercase ASCII letters, digits or hyphens, "
                "starting with a letter or digit"
            )
        description = metadata.get("description")
        if not isinstance(description, str) or not description.strip():
            raise ValueError(f"{skill_file}: description must be a nonempty string")
        flag = "disable-model-invocation"
        nested = metadata.get("metadata")
        if (isinstance(nested, dict) and flag in nested) or (
            flag in metadata and not isinstance(metadata[flag], bool)
        ):
            raise ValueError(f"{skill_file}: {flag} must be a top-level boolean")
        body = text[match.end():]
        if not body.strip():
            raise ValueError(f"{skill_file}: instructions must not be empty")
        return cls(resolved, name, description)


def env_path(name: str, default: Path) -> Path:
    return Path(os.environ.get(name) or default).expanduser().absolute()


def directories() -> dict[str, Path]:
    home = Path.home()
    return {
        "agents": home / ".agents/skills",
        "pi": env_path("PI_CODING_AGENT_DIR", home / ".pi/agent") / "skills",
        "claude": env_path("CLAUDE_CONFIG_DIR", home / ".claude") / "skills",
        "codex": env_path("CODEX_HOME", home / ".codex") / "skills",
        "agy": home / ".gemini/config/skills",
    }


@dataclass(frozen=True)
class Install:
    host: str
    link: Path
    destination: Path
    action: str

    def apply(self, dry_run: bool) -> None:
        prefix = "would " if dry_run and self.action != "keep" else ""
        if not dry_run and self.action == "link":
            self.link.parent.mkdir(parents=True, exist_ok=True)
            self.link.symlink_to(self.destination, target_is_directory=True)
        print(f"{self.host}: {prefix}{self.action} {self.link}")


def require_vacant(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise ValueError(f"refusing to replace an unmanaged file or link: {path}")


def plan(skill: Skill, host: str, folder: Path) -> Install:
    link = folder / skill.name
    if link.exists() and link.samefile(skill.source):
        return Install(host, link, skill.source, "keep")
    if folder.is_dir():
        for other in folder.iterdir():
            if other.name.lower() == skill.name and other.name != skill.name:
                require_vacant(other)
    require_vacant(link)
    return Install(host, link, skill.source, "link")


def discover(source: Path) -> list[Path]:
    if source.is_file() and source.name == "SKILL.md":
        return [source.parent]
    if source.is_symlink() and not source.exists():
        raise ValueError(f"{source}: broken symlink")
    if not source.is_dir():
        raise ValueError(f"{source}: expected a skill directory, SKILL.md, or directory of skills")
    if (source / "SKILL.md").is_file():
        return [source]
    entries: list[Path] = []
    for child in sorted(source.iterdir()):
        if child.name.startswith("."):
            continue
        if child.is_symlink() and not child.exists():
            raise ValueError(f"{child}: broken symlink")
        if child.is_dir():
            entries.append(child)
    if not entries:
        raise ValueError(f"{source}: no skill directories found")
    return entries


def load_skills(sources: list[Path]) -> list[Skill]:
    skills: dict[str, Skill] = {}
    for source in sources:
        for path in discover(source):
            skill = Skill.read(path)
            if skill.name in skills:
                raise ValueError(
                    f"duplicate skill name {skill.name}: {skills[skill.name].source} and {path}"
                )
            skills[skill.name] = skill
    return list(skills.values())


def main() -> int:
    parser = argparse.ArgumentParser(description="Install shared Agent Skills.")
    parser.add_argument(
        "sources",
        nargs="+",
        type=Path,
        metavar="SOURCE",
        help="Skill directory, SKILL.md file, or directory of skills",
    )
    parser.add_argument(
        "--target",
        action="append",
        choices=TARGETS,
        help="host to install for; repeat to select several (default: all)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show actions without writing any files",
    )
    args = parser.parse_args()
    try:
        hosts = directories()
        targets = dict.fromkeys(args.target or TARGETS)
        actions = [
            plan(skill, host, hosts[host])
            for skill in load_skills(args.sources)
            for host in targets
        ]
        for action in actions:
            action.apply(args.dry_run)
    except (OSError, ValueError) as exc:
        print(f"skill-bridge: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
