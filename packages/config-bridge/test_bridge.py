import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest


BRIDGE = Path(__file__).with_name("config_bridge.py")


class ConfigBridgeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.config = self.root / "config.yaml"
        self.config.write_text(
            "permissions:\n"
            "  mode: accept-edits\n"
            "  commands:\n"
            "    allow:\n"
            '      - "git status"\n'
            '      - "rg"\n'
            "    ask:\n"
            '      - "git push"\n'
            "    deny:\n"
            '      - "rm -rf /"\n'
            "hosts:\n"
            "  claude:\n"
            "    effortLevel: xhigh\n"
            "  codex:\n"
            "    model_reasoning_effort: medium\n"
            "  pi:\n"
            "    quietStartup: true\n"
            "  agy:\n"
            "    colorScheme: dark\n",
            encoding="utf-8",
        )
        self.claude = self.home / ".claude/settings.json"
        self.codex = self.home / ".codex/config.toml"
        self.codex_rules = self.home / ".codex/rules/config-bridge.rules"
        self.pi = self.home / ".pi/agent/settings.json"
        self.agy = self.home / ".gemini/antigravity-cli/settings.json"

    def run_bridge(self, *args, source=None, env=None):
        run_env = {"PATH": os.environ["PATH"], "HOME": str(self.home)}
        if env:
            run_env.update(env)
        return subprocess.run(
            [sys.executable, str(BRIDGE), *args, str(source or self.config)],
            env=run_env,
            text=True,
            capture_output=True,
        )

    def assert_success(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_applies_permissions_and_host_prefs_across_all_targets(self):
        self.assert_success(self.run_bridge())

        claude = json.loads(self.claude.read_text())
        self.assertEqual(claude["effortLevel"], "xhigh")
        self.assertEqual(claude["permissions"]["defaultMode"], "acceptEdits")
        self.assertEqual(claude["permissions"]["allow"], ["Bash(git status:*)", "Bash(rg:*)"])
        self.assertEqual(claude["permissions"]["ask"], ["Bash(git push:*)"])
        self.assertEqual(claude["permissions"]["deny"], ["Bash(rm -rf /:*)"])
        self.assertEqual(self.claude.stat().st_mode & 0o777, 0o600)

        codex = tomllib.loads(self.codex.read_text())
        self.assertEqual(codex["approval_policy"], "on-request")
        self.assertEqual(codex["sandbox_mode"], "workspace-write")
        self.assertEqual(codex["model_reasoning_effort"], "medium")
        self.assertTrue(self.codex_rules.is_symlink())
        rules_text = self.codex_rules.read_text()
        self.assertIn('prefix_rule(pattern=["git", "status"], decision="allow")', rules_text)
        self.assertIn('prefix_rule(pattern=["git", "push"], decision="prompt")', rules_text)
        self.assertIn('prefix_rule(pattern=["rm", "-rf", "/"], decision="forbidden")', rules_text)

        agy = json.loads(self.agy.read_text())
        self.assertEqual(agy["agentMode"], "accept-edits")
        self.assertEqual(agy["colorScheme"], "dark")

        pi = json.loads(self.pi.read_text())
        self.assertEqual(pi["quietStartup"], True)

        rerun = self.run_bridge()
        self.assert_success(rerun)
        self.assertIn("claude: keep ", rerun.stdout)
        self.assertIn("codex: keep ", rerun.stdout)
        self.assertIn("agy: keep ", rerun.stdout)
        self.assertIn("pi: keep ", rerun.stdout)

    def test_preserves_existing_unrelated_keys_and_toml_comments(self):
        self.claude.parent.mkdir(parents=True)
        self.claude.write_text(
            json.dumps({
                "theme": "dark",
                "permissions": {"allow": ["Read(/tmp/**)", "Bash(old:*)"]},
            })
        )
        self.codex.parent.mkdir(parents=True)
        self.codex.write_text('# keep my comment\nmodel = "gpt-5"\n')

        self.assert_success(self.run_bridge("--target", "claude", "--target", "codex"))

        claude = json.loads(self.claude.read_text())
        self.assertEqual(claude["theme"], "dark")
        self.assertEqual(
            claude["permissions"]["allow"],
            ["Read(/tmp/**)", "Bash(git status:*)", "Bash(rg:*)"],
        )

        codex_text = self.codex.read_text()
        self.assertIn("# keep my comment", codex_text)
        codex = tomllib.loads(codex_text)
        self.assertEqual(codex["model"], "gpt-5")
        self.assertEqual(codex["approval_policy"], "on-request")

    def test_bypass_mode_requires_explicit_flag(self):
        bypass = self.root / "bypass.yaml"
        bypass.write_text("permissions:\n  mode: bypass\n")

        skipped = self.run_bridge(source=bypass)
        self.assert_success(skipped)
        self.assertIn("--allow-bypass", skipped.stdout)
        self.assertFalse(self.claude.exists())
        self.assertFalse(self.codex.exists())
        self.assertFalse(self.agy.exists())

        self.assert_success(self.run_bridge("--allow-bypass", source=bypass))
        self.assertEqual(json.loads(self.claude.read_text())["permissions"]["defaultMode"], "bypassPermissions")
        self.assertEqual(tomllib.loads(self.codex.read_text())["approval_policy"], "never")
        self.assertEqual(tomllib.loads(self.codex.read_text())["sandbox_mode"], "danger-full-access")
        self.assertEqual(json.loads(self.agy.read_text())["agentMode"], "auto")

    def test_dry_run_makes_no_changes(self):
        result = self.run_bridge("--dry-run")
        self.assert_success(result)
        self.assertIn("would create", result.stdout)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_withdraws_codex_rules_when_commands_emptied(self):
        self.assert_success(self.run_bridge("--target", "codex"))
        self.assertTrue(self.codex_rules.is_symlink())
        empty = self.root / "empty.yaml"
        empty.write_text("permissions:\n  mode: plan\n  commands:\n    allow: []\n")
        self.assert_success(self.run_bridge("--target", "codex", source=empty))
        self.assertFalse(self.codex_rules.exists())
        self.assertFalse(self.codex_rules.is_symlink())

    def test_rejects_sensitive_keys_or_values_before_writes(self):
        bad_key = self.root / "bad_key.yaml"
        bad_key.write_text("hosts:\n  claude:\n    api_key: dummy\n")
        self.assertNotEqual(self.run_bridge(source=bad_key).returncode, 0)
        self.assertEqual(list(self.home.iterdir()), [])

        bad_val = self.root / "bad_val.yaml"
        bad_val.write_text("hosts:\n  claude:\n    note: sk-1234567890abcdef1234\n")
        self.assertNotEqual(self.run_bridge(source=bad_val).returncode, 0)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_refuses_symlinked_config_targets(self):
        self.claude.parent.mkdir(parents=True)
        real = self.root / "real.json"
        real.write_text("{}\n")
        self.claude.symlink_to(real)
        result = self.run_bridge()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(real.read_text(), "{}\n")
        self.assertFalse(self.codex.exists())

    def test_respects_env_overrides(self):
        env = {
            "PI_CODING_AGENT_DIR": str(self.root / "my-pi"),
            "CLAUDE_CONFIG_DIR": str(self.root / "my-claude"),
            "CODEX_HOME": str(self.root / "my-codex"),
            "AGY_CONFIG_DIR": str(self.root / "my-agy"),
            "XDG_DATA_HOME": str(self.root / "my-data"),
        }
        self.assert_success(self.run_bridge(env=env))
        self.assertTrue((self.root / "my-claude/settings.json").is_file())
        self.assertTrue((self.root / "my-codex/config.toml").is_file())
        self.assertEqual(
            (self.root / "my-codex/rules/config-bridge.rules").readlink(),
            self.root / "my-data/config-bridge/codex/config-bridge.rules",
        )
        self.assertTrue((self.root / "my-agy/settings.json").is_file())
        self.assertTrue((self.root / "my-pi/settings.json").is_file())


if __name__ == "__main__":
    unittest.main()
