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
        self.agents_md = self.root / "AGENTS.md"
        self.agents_md.write_text("# Shared Instructions\n\nKeep replies concise.\n", encoding="utf-8")
        self.config = self.root / "config.yaml"
        self.config.write_text(
            "effort: high\n"
            "instructions: ./AGENTS.md\n"
            "permissions:\n"
            "  mode: accept-edits\n"
            "  additional_directories:\n"
            "    - /tmp\n"
            "    - ~/work\n"
            "  commands:\n"
            "    allow:\n"
            '      - "git status"\n'
            '      - "rg"\n'
            "    ask:\n"
            '      - "git push"\n'
            "    deny:\n"
            '      - "rm -rf /"\n'
            "mcp_servers:\n"
            "  docs:\n"
            "    url: https://mcp.example.com/sse\n"
            "    headers:\n"
            "      X-Mode: read\n"
            "  local-tools:\n"
            "    command: npx\n"
            "    args:\n"
            "      - -y\n"
            "      - '@example/mcp-tools'\n"
            "    env:\n"
            "      LOG_LEVEL: info\n"
            "hosts:\n"
            "  claude:\n"
            "    autoCompactEnabled: true\n"
            "  codex:\n"
            "    model: gpt-5\n"
            "  pi:\n"
            "    quietStartup: true\n"
            "  agy:\n"
            "    colorScheme: dark\n",
            encoding="utf-8",
        )
        self.claude = self.home / ".claude/settings.json"
        self.claude_mcp = self.home / ".claude.json"
        self.claude_inst = self.home / ".claude/CLAUDE.md"
        self.codex = self.home / ".codex/config.toml"
        self.codex_rules = self.home / ".codex/rules/config-bridge.rules"
        self.codex_inst = self.home / ".codex/AGENTS.md"
        self.pi = self.home / ".pi/agent/settings.json"
        self.pi_inst = self.home / ".pi/agent/AGENTS.md"
        self.agy = self.home / ".gemini/antigravity-cli/settings.json"
        self.agy_mcp = self.home / ".gemini/config/mcp_config.json"
        self.agy_inst = self.home / ".gemini/config/AGENTS.md"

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

    def test_applies_permissions_effort_mcp_instructions_and_host_prefs(self):
        self.assert_success(self.run_bridge())

        claude = json.loads(self.claude.read_text())
        self.assertEqual(claude["effortLevel"], "high")
        self.assertEqual(claude["autoCompactEnabled"], True)
        self.assertEqual(claude["permissions"]["defaultMode"], "acceptEdits")
        self.assertEqual(claude["permissions"]["additionalDirectories"], ["/tmp", "~/work"])
        self.assertEqual(claude["permissions"]["allow"], ["Bash(git status:*)", "Bash(rg:*)"])
        self.assertEqual(claude["permissions"]["ask"], ["Bash(git push:*)"])
        self.assertEqual(claude["permissions"]["deny"], ["Bash(rm -rf /:*)"])
        self.assertEqual(self.claude.stat().st_mode & 0o777, 0o600)

        claude_mcp = json.loads(self.claude_mcp.read_text())
        self.assertEqual(
            claude_mcp["mcpServers"]["docs"],
            {"type": "http", "url": "https://mcp.example.com/sse", "headers": {"X-Mode": "read"}},
        )
        self.assertEqual(
            claude_mcp["mcpServers"]["local-tools"],
            {"type": "stdio", "command": "npx", "args": ["-y", "@example/mcp-tools"], "env": {"LOG_LEVEL": "info"}},
        )

        codex = tomllib.loads(self.codex.read_text())
        self.assertEqual(codex["model_reasoning_effort"], "high")
        self.assertEqual(codex["model"], "gpt-5")
        self.assertEqual(codex["approval_policy"], "on-request")
        self.assertEqual(codex["sandbox_mode"], "workspace-write")
        self.assertEqual(
            codex["sandbox_workspace_write"]["writable_roots"],
            ["/tmp", str(self.home / "work")],
        )
        self.assertEqual(
            codex["mcp_servers"]["docs"],
            {"url": "https://mcp.example.com/sse", "http_headers": {"X-Mode": "read"}},
        )
        self.assertEqual(
            codex["mcp_servers"]["local-tools"],
            {"command": "npx", "args": ["-y", "@example/mcp-tools"], "env": {"LOG_LEVEL": "info"}},
        )
        self.assertTrue(self.codex_rules.is_symlink())
        rules_text = self.codex_rules.read_text()
        self.assertIn('prefix_rule(pattern=["git", "status"], decision="allow")', rules_text)
        self.assertIn('prefix_rule(pattern=["git", "push"], decision="prompt")', rules_text)
        self.assertIn('prefix_rule(pattern=["rm", "-rf", "/"], decision="forbidden")', rules_text)

        agy = json.loads(self.agy.read_text())
        self.assertEqual(agy["agentMode"], "accept-edits")
        self.assertEqual(agy["colorScheme"], "dark")
        agy_mcp = json.loads(self.agy_mcp.read_text())
        self.assertEqual(
            agy_mcp["mcpServers"]["docs"],
            {"url": "https://mcp.example.com/sse", "headers": {"X-Mode": "read"}},
        )
        self.assertEqual(
            agy_mcp["mcpServers"]["local-tools"],
            {"command": "npx", "args": ["-y", "@example/mcp-tools"], "env": {"LOG_LEVEL": "info"}},
        )

        pi = json.loads(self.pi.read_text())
        self.assertEqual(pi["defaultThinkingLevel"], "high")
        self.assertEqual(pi["quietStartup"], True)

        for link in (self.claude_inst, self.codex_inst, self.pi_inst, self.agy_inst):
            self.assertTrue(link.is_symlink(), link)
            self.assertEqual(link.resolve(), self.agents_md.resolve(), link)

        rerun = self.run_bridge()
        self.assert_success(rerun)
        for host in ("claude", "codex", "agy", "pi"):
            self.assertIn(f"{host}: keep ", rerun.stdout)

    def test_preserves_existing_unrelated_keys_and_toml_comments(self):
        self.claude.parent.mkdir(parents=True)
        self.claude.write_text(
            json.dumps({
                "theme": "dark",
                "permissions": {"allow": ["Read(/tmp/**)", "Bash(old:*)"]},
            })
        )
        self.claude_mcp.write_text(json.dumps({"mcpServers": {"existing": {"url": "https://old.example.com"}}}))
        self.codex.parent.mkdir(parents=True)
        self.codex.write_text('# keep my comment\nprofile = "default"\n')

        self.assert_success(self.run_bridge("--target", "claude", "--target", "codex"))

        claude = json.loads(self.claude.read_text())
        self.assertEqual(claude["theme"], "dark")
        self.assertEqual(
            claude["permissions"]["allow"],
            ["Read(/tmp/**)", "Bash(git status:*)", "Bash(rg:*)"],
        )
        claude_mcp = json.loads(self.claude_mcp.read_text())
        self.assertIn("existing", claude_mcp["mcpServers"])
        self.assertIn("docs", claude_mcp["mcpServers"])

        codex_text = self.codex.read_text()
        self.assertIn("# keep my comment", codex_text)
        codex = tomllib.loads(codex_text)
        self.assertEqual(codex["profile"], "default")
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
        self.assertIn("would link", result.stdout)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_withdraws_codex_rules_when_commands_emptied(self):
        self.assert_success(self.run_bridge("--target", "codex"))
        self.assertTrue(self.codex_rules.is_symlink())
        empty = self.root / "empty.yaml"
        empty.write_text("permissions:\n  mode: plan\n  commands:\n    allow: []\n")
        self.assert_success(self.run_bridge("--target", "codex", source=empty))
        self.assertFalse(self.codex_rules.exists())
        self.assertFalse(self.codex_rules.is_symlink())

    def test_rejects_sensitive_keys_values_and_unmanaged_instructions_before_writes(self):
        bad_key = self.root / "bad_key.yaml"
        bad_key.write_text("hosts:\n  claude:\n    api_key: dummy\n")
        self.assertNotEqual(self.run_bridge(source=bad_key).returncode, 0)
        self.assertEqual(list(self.home.iterdir()), [])

        bad_val = self.root / "bad_val.yaml"
        bad_val.write_text("hosts:\n  claude:\n    note: sk-1234567890abcdef1234\n")
        self.assertNotEqual(self.run_bridge(source=bad_val).returncode, 0)

        bad_mcp = self.root / "bad_mcp.yaml"
        bad_mcp.write_text("mcp_servers:\n  api:\n    url: https://mcp.example.com\n    headers:\n      Authorization: Bearer secret-token-12345\n")
        self.assertNotEqual(self.run_bridge(source=bad_mcp).returncode, 0)
        self.assertEqual(list(self.home.iterdir()), [])

        self.claude_inst.parent.mkdir(parents=True)
        self.claude_inst.write_text("unmanaged")
        self.assertNotEqual(self.run_bridge().returncode, 0)
        self.assertEqual(self.claude_inst.read_text(), "unmanaged")
        self.assertFalse(self.codex.exists())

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
            "CLAUDE_USER_CONFIG": str(self.root / "my-claude.json"),
            "CODEX_HOME": str(self.root / "my-codex"),
            "AGY_CONFIG_DIR": str(self.root / "my-agy-cli"),
            "AGY_GLOBAL_DIR": str(self.root / "my-agy-global"),
            "XDG_DATA_HOME": str(self.root / "my-data"),
        }
        self.assert_success(self.run_bridge(env=env))
        self.assertTrue((self.root / "my-claude/settings.json").is_file())
        self.assertTrue((self.root / "my-claude.json").is_file())
        self.assertEqual((self.root / "my-claude/CLAUDE.md").resolve(), self.agents_md.resolve())
        self.assertTrue((self.root / "my-codex/config.toml").is_file())
        self.assertEqual(
            (self.root / "my-codex/rules/config-bridge.rules").readlink(),
            self.root / "my-data/config-bridge/codex/config-bridge.rules",
        )
        self.assertTrue((self.root / "my-agy-cli/settings.json").is_file())
        self.assertTrue((self.root / "my-agy-global/mcp_config.json").is_file())
        self.assertEqual((self.root / "my-agy-global/AGENTS.md").resolve(), self.agents_md.resolve())
        self.assertTrue((self.root / "my-pi/settings.json").is_file())


if __name__ == "__main__":
    unittest.main()
