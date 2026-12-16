import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


BRIDGE = Path(__file__).with_name("skill_bridge.py")


def make_skill(root: Path, dirname: str, name: str | None = None,
               description: str = "Inspect files and report findings.",
               extra: str = "", body: str = "# Instructions\n\nFollow these steps.\n") -> Path:
    folder = root / dirname
    folder.mkdir(parents=True, exist_ok=True)
    header = f"name: {name}\n" if name is not None else ""
    (folder / "SKILL.md").write_text(
        f"---\n{header}description: {description}\n{extra}---\n{body}",
        encoding="utf-8",
    )
    return folder


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.skills_dir = self.root / "skills"
        self.skill = make_skill(self.skills_dir, "code-check", name="code-check")
        (self.skill / "scripts").mkdir()
        (self.skill / "scripts/run.sh").write_text("#!/bin/sh\necho ok\n")
        self.targets = {
            "agents": self.home / ".agents/skills/code-check",
            "pi": self.home / ".pi/agent/skills/code-check",
            "claude": self.home / ".claude/skills/code-check",
            "codex": self.home / ".codex/skills/code-check",
            "agy": self.home / ".gemini/config/skills/code-check",
        }

    def run_bridge(self, *args, sources=None, env=None):
        run_env = {"PATH": os.environ["PATH"], "HOME": str(self.home)}
        if env:
            run_env.update(env)
        return subprocess.run(
            [sys.executable, str(BRIDGE), *args, *map(str, sources or [self.skills_dir])],
            env=run_env,
            text=True,
            capture_output=True,
        )

    def assert_success(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_installs_links_for_all_targets_and_keeps_on_rerun(self):
        self.assert_success(self.run_bridge())
        for host, path in self.targets.items():
            self.assertTrue(path.is_symlink(), host)
            self.assertEqual(path.resolve(), self.skill.resolve(), host)
            self.assertTrue((path / "scripts/run.sh").is_file(), host)

        rerun = self.run_bridge()
        self.assert_success(rerun)
        for host in self.targets:
            self.assertIn(f"{host}: keep ", rerun.stdout)

    def test_accepts_single_skill_dir_or_skill_md_or_symlinked_skill(self):
        plugin_skill = make_skill(self.root / "plugins", "ext-skill", name="ext-skill")
        linked_entry = self.skills_dir / "ext-skill"
        linked_entry.symlink_to(plugin_skill, target_is_directory=True)

        self.assert_success(self.run_bridge("--target", "claude", sources=[self.skills_dir]))
        self.assertEqual(
            (self.home / ".claude/skills/ext-skill").resolve(),
            plugin_skill.resolve(),
        )
        self.assert_success(
            self.run_bridge("--target", "agy", sources=[self.skill / "SKILL.md"])
        )
        self.assertEqual(self.targets["agy"].resolve(), self.skill.resolve())

    def test_preview_does_not_create_files(self):
        result = self.run_bridge("--dry-run")
        self.assert_success(result)
        self.assertIn("would link", result.stdout)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_keeps_existing_chained_symlink_to_same_source(self):
        agents_link = self.targets["agents"]
        agents_link.parent.mkdir(parents=True)
        agents_link.symlink_to(self.skill, target_is_directory=True)
        pi_link = self.targets["pi"]
        pi_link.parent.mkdir(parents=True)
        pi_link.symlink_to(agents_link, target_is_directory=True)

        result = self.run_bridge()
        self.assert_success(result)
        self.assertIn("agents: keep ", result.stdout)
        self.assertIn("pi: keep ", result.stdout)
        self.assertEqual(pi_link.readlink(), agents_link)
        self.assertTrue(self.targets["claude"].is_symlink())

    def test_refuses_foreign_files_dirs_and_dangling_links_before_writes(self):
        self.targets["claude"].mkdir(parents=True)
        (self.targets["claude"] / "SKILL.md").write_text("unmanaged")
        self.targets["agy"].parent.mkdir(parents=True)
        self.targets["agy"].symlink_to(self.root / "missing")

        result = self.run_bridge()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.targets["claude"] / "SKILL.md").read_text(), "unmanaged")
        self.assertEqual(self.targets["agy"].readlink(), self.root / "missing")
        self.assertFalse(self.targets["agents"].exists())
        self.assertFalse(self.targets["pi"].exists())

    def test_respects_env_overrides(self):
        env = {
            "PI_CODING_AGENT_DIR": str(self.root / "my-pi"),
            "CLAUDE_CONFIG_DIR": str(self.root / "my-claude"),
            "CODEX_HOME": str(self.root / "my-codex"),
        }
        self.assert_success(self.run_bridge(env=env))
        self.assertEqual((self.root / "my-pi/skills/code-check").resolve(), self.skill.resolve())
        self.assertEqual((self.root / "my-claude/skills/code-check").resolve(), self.skill.resolve())
        self.assertEqual((self.root / "my-codex/skills/code-check").resolve(), self.skill.resolve())

    def test_rejects_duplicate_names_and_invalid_frontmatter_before_writes(self):
        dup = make_skill(self.root / "other", "dup", name="code-check")
        result = self.run_bridge(sources=[self.skill, dup])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(self.home.iterdir()), [])

        bad_name = make_skill(self.root / "bad1", "Bad_Name", name="Bad_Name")
        self.assertNotEqual(self.run_bridge(sources=[bad_name]).returncode, 0)

        bad_flag = make_skill(
            self.root / "bad2",
            "bad-flag",
            name="bad-flag",
            extra='disable-model-invocation: "yes"\n',
        )
        self.assertNotEqual(self.run_bridge(sources=[bad_flag]).returncode, 0)

        nested_flag = make_skill(
            self.root / "bad3",
            "nested-flag",
            name="nested-flag",
            extra="metadata:\n  disable-model-invocation: true\n",
        )
        self.assertNotEqual(self.run_bridge(sources=[nested_flag]).returncode, 0)

        dup_yaml = make_skill(
            self.root / "bad4",
            "dup-yaml",
            name="dup-yaml",
            extra="description: second\n",
        )
        self.assertNotEqual(self.run_bridge(sources=[dup_yaml]).returncode, 0)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_rejects_broken_symlink_in_source_dir(self):
        (self.skills_dir / "broken").symlink_to(self.root / "nonexistent")
        result = self.run_bridge()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(self.home.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
