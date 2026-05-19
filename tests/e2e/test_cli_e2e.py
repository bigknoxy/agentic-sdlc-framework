"""E2E smoke tests for the installed agentic-sdlc CLI entrypoint.

These tests run against the installed package (not editable source),
verifying that the CLI entrypoint works after wheel install.

Run with: pytest tests/e2e/ --no-cov -v
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest


def run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["agentic-sdlc"] + args,
        capture_output=True,
        text=True,
        cwd=str(cwd) if cwd else None,
    )


class TestEntrypoint:
    def test_help_exits_zero(self):
        result = run(["--help"])
        assert result.returncode == 0, result.stderr
        assert "agentic" in result.stdout.lower() or "usage" in result.stdout.lower()

    def test_init_help(self):
        result = run(["init", "--help"])
        assert result.returncode == 0


class TestInitCommand:
    def test_init_creates_structure(self, tmp_path):
        result = run(["init", "test-project"], cwd=tmp_path)
        assert result.returncode == 0, result.stderr
        assert (tmp_path / "test-project" / "specs").is_dir()
        assert (tmp_path / "test-project" / "handoffs").is_dir()
        assert (tmp_path / "test-project" / "adrs").is_dir()
        assert (tmp_path / "test-project" / ".agentic-sdlc.yaml").exists()

    def test_init_inplace(self, tmp_path):
        result = run(["init", "."], cwd=tmp_path)
        assert result.returncode == 0, result.stderr
        assert (tmp_path / "specs").is_dir()
        assert (tmp_path / ".agentic-sdlc.yaml").exists()


class TestSpecCommand:
    def test_spec_create_and_validate(self, tmp_path):
        run(["init", "."], cwd=tmp_path)
        result = run(["spec", "create", "--title", "E2E Smoke Test Feature"], cwd=tmp_path)
        assert result.returncode == 0, result.stderr

        specs = list((tmp_path / "specs").glob("SPEC-*.md"))
        assert len(specs) == 1, f"Expected 1 spec, found: {specs}"

        # Fresh spec from template will have unfilled placeholders — expect non-zero
        result = run(["spec", "validate", str(specs[0])], cwd=tmp_path)
        # Either passes or fails with helpful error output — just assert it doesn't crash
        assert result.returncode in (0, 1), f"Unexpected exit code: {result.returncode}\n{result.stderr}"

    def test_spec_list_exits_zero(self, tmp_path):
        run(["init", "."], cwd=tmp_path)
        result = run(["spec", "list"], cwd=tmp_path)
        assert result.returncode == 0


class TestCheckCommand:
    def test_check_all_on_init_project_exits_zero(self, tmp_path):
        run(["init", "."], cwd=tmp_path)
        result = run(["check", "--all"], cwd=tmp_path)
        # Empty project has no specs or handoffs — check should warn but not fail
        assert result.returncode == 0, result.stderr

    def test_check_secrets_exits_zero_on_clean_project(self, tmp_path):
        run(["init", "."], cwd=tmp_path)
        result = run(["check", "--secrets"], cwd=tmp_path)
        assert result.returncode == 0, result.stderr

    def test_check_all_from_subdirectory(self, tmp_path):
        """check --all from a subdirectory should find the project root, not scan subdir."""
        run(["init", "."], cwd=tmp_path)
        subdir = tmp_path / "specs"
        result = run(["check", "--all"], cwd=subdir)
        # Should find project root via .agentic-sdlc.yaml walk, not fail on missing dirs
        assert result.returncode == 0, result.stderr
