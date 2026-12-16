import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest

from ruamel.yaml import YAML


BRIDGE = Path(__file__).with_name("agent_bridge.py")
BODY = 'Read "notes" at C:\\example.\n\nKeep this line.\n'


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.source = self.root / "Explore.md"
        self.source.write_text('---\ndescription: "Inspect: files"\nmodel: vendor/model\n'
                               'tools: read, grep, find, ls, bash\n---\n' + BODY)
        self.pi = self.home / ".pi/agent/agents/Explore.md"
        self.claude = self.home / ".claude/agents/explore.md"
        self.agy = self.home / ".gemini/config/agents/explore.md"
        self.codex = self.home / ".codex/agents/explore.toml"

    def run_bridge(self, *args, sources=None):
        return subprocess.run(
            [sys.executable, str(BRIDGE), *args, *map(str, sources or [self.source])],
            env={"PATH": os.environ["PATH"], "HOME": str(self.home)},
            text=True, capture_output=True,
        )

    def assert_success(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_installs_native_links_and_preserves_allowlists(self):
        self.assert_success(self.run_bridge())
        self.assertEqual(self.pi.resolve(), self.source)
        for path, tools in (
            (self.claude, ["Read", "Grep", "Glob", "Bash"]),
            (self.agy, ["view_file", "grep_search", "find_by_name", "list_dir", "run_command"]),
        ):
            self.assertTrue(path.is_symlink())
            self.assertEqual(path.resolve().stat().st_mode & 0o777, 0o600)
            _, header, body = path.read_text().split("---\n", 2)
            self.assertEqual(YAML(typ="safe").load(header), {
                "name": "explore", "description": "Inspect: files", "tools": tools,
            })
            self.assertEqual(body, BODY)
        self.assertFalse(self.codex.exists())

    def test_codex_requires_explicit_parent_permissions(self):
        skipped = self.run_bridge("--target", "codex")
        self.assert_success(skipped)
        self.assertIn("inherits its parent", skipped.stdout)
        self.assertFalse(self.codex.exists())
        self.assert_success(self.run_bridge("--target", "codex", "--codex-inherit-permissions"))
        self.assertTrue(self.codex.is_symlink())
        self.assertEqual(tomllib.loads(self.codex.read_text()), {
            "name": "explore", "description": "Inspect: files", "developer_instructions": BODY,
        })

    def test_preview_does_not_create_files(self):
        self.assert_success(self.run_bridge("--dry-run"))
        self.assertEqual(list(self.home.iterdir()), [])

    def test_refresh_updates_owned_output_without_touching_source(self):
        self.assert_success(self.run_bridge("--target", "agy"))
        old_link = self.agy.readlink()
        old_mtime = self.agy.stat().st_mtime_ns
        self.assert_success(self.run_bridge("--target", "agy"))
        self.assertEqual(old_mtime, self.agy.stat().st_mtime_ns)
        updated = self.source.read_text().replace("Keep", "Remove")
        self.source.write_text(updated)
        self.assert_success(self.run_bridge("--target", "agy"))
        self.assertEqual(old_link, self.agy.readlink())
        self.assertIn("Remove this line.", self.agy.read_text())
        self.assertEqual(updated, self.source.read_text())

    def test_migrates_legacy_agent_md_bridge_links(self):
        legacy = self.home / ".local/share/agent-md-bridge/claude/explore.md"
        legacy.parent.mkdir(parents=True)
        legacy.write_text("old")
        self.claude.parent.mkdir(parents=True)
        self.claude.symlink_to(legacy)

        self.assert_success(self.run_bridge("--target", "claude"))
        self.assertEqual(
            self.claude.readlink(),
            self.home / ".local/share/agent-bridge/claude/explore.md",
        )
        self.assertIn("Keep this line.", self.claude.read_text())

    def test_refuses_foreign_files_and_dangling_links(self):
        self.claude.parent.mkdir(parents=True)
        self.claude.write_text("unmanaged")
        self.agy.parent.mkdir(parents=True)
        self.agy.symlink_to(self.root / "missing")
        result = self.run_bridge()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.claude.read_text(), "unmanaged")
        self.assertEqual(self.agy.readlink(), self.root / "missing")
        self.assertFalse(self.pi.exists())

    def test_unknown_tools_are_not_silently_dropped(self):
        original = self.source.read_text()
        self.assert_success(self.run_bridge())
        self.source.write_text(original.replace("read, grep", "unknown, grep"))
        result = self.run_bridge()
        self.assert_success(result)
        self.assertIn("unknown", result.stdout)
        self.assertFalse(self.agy.is_symlink())
        self.assertFalse(self.claude.is_symlink())
        self.assertEqual(self.pi.resolve(), self.source)

    def test_shared_native_paths_can_use_env_overrides(self):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.home),
               "PI_CODING_AGENT_DIR": str(self.root / "my-pi"),
               "CLAUDE_CONFIG_DIR": str(self.root / "my-claude"),
               "CODEX_HOME": str(self.root / "my-codex"),
               "XDG_DATA_HOME": str(self.root / "my-data")}
        self.assert_success(subprocess.run(
            [sys.executable, str(BRIDGE), "--codex-inherit-permissions", str(self.source)],
            env=env, text=True, capture_output=True,
        ))
        self.assertEqual((self.root / "my-pi/agents/Explore.md").resolve(), self.source)
        self.assertEqual((self.root / "my-claude/agents/explore.md").resolve(),
                         self.root / "my-data/agent-bridge/claude/explore.md")
        self.assertTrue((self.root / "my-codex/agents/explore.toml").is_symlink())

    def test_rejects_duplicate_and_unsafe_names_before_writes(self):
        second = self.root / "second.md"
        for name in ("explore", "../outside"):
            second.write_text(f"---\nname: {name}\ndescription: example\n---\nBody\n")
            result = self.run_bridge(sources=[self.source, second])
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(list(self.home.iterdir()), [])

    def test_rejects_duplicate_yaml_properties(self):
        self.source.write_text(self.source.read_text().replace("tools: ", "tools: []\ntools: "))
        self.assertNotEqual(self.run_bridge().returncode, 0)
        self.assertEqual(list(self.home.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
