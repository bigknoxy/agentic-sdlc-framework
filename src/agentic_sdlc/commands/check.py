"""agentic-sdlc check — Run guardrail checks (CI-friendly, exits 1 on failure)."""

import os
import re
import sys
from pathlib import Path
from typing import List, Tuple

import click

from agentic_sdlc.core.config import load_config, find_config_file
from agentic_sdlc.core.validation import validate_spec_directory, validate_handoff_directory
from agentic_sdlc.utils.output import success, info, error, warn, header


# Common secret patterns to scan for
SECRET_PATTERNS = [
    (r"(?i)(api[_-]?key|apikey)\s*[=:]\s*['\"]?[A-Za-z0-9+/]{20,}['\"]?", "API key"),
    (r"(?i)(secret[_-]?key|secret)\s*[=:]\s*['\"]?[A-Za-z0-9+/]{20,}['\"]?", "Secret key"),
    (r"(?i)(password|passwd|pwd)\s*[=:]\s*['\"]?.{8,}['\"]?", "Password"),
    (r"(?i)(token|auth[_-]?token|access[_-]?token)\s*[=:]\s*['\"]?[A-Za-z0-9+/._-]{20,}['\"]?", "Auth token"),
    (r"AKIA[0-9A-Z]{16}", "AWS Access Key ID"),
    (r"(?i)aws[_-]?secret[_-]?access[_-]?key\s*[=:]\s*['\"]?[A-Za-z0-9+/]{40}['\"]?", "AWS Secret Key"),
    (r"-----BEGIN (RSA|EC|DSA|OPENSSH) PRIVATE KEY-----", "Private key"),
    (r"(?i)(database[_-]?url|db[_-]?url)\s*[=:]\s*['\"]?[A-Za-z]+://[^\s'\"]{10,}['\"]?", "Database URL"),
    (r"ghp_[A-Za-z0-9]{36}", "GitHub Personal Access Token"),
    (r"xoxb-[0-9]+-[A-Za-z0-9]+", "Slack Bot Token"),
]

# File extensions to scan for secrets
SCAN_EXTENSIONS = {".py", ".js", ".ts", ".yaml", ".yml", ".json", ".env", ".sh", ".bash", ".toml", ".cfg", ".ini"}

# Directories/files to always skip
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".mypy_cache", ".pytest_cache", "tests"}


@click.command("check")
@click.option("--all", "run_all", is_flag=True, default=False, help="Run all available checks.")
@click.option("--secrets", is_flag=True, default=False, help="Scan for hardcoded secrets.")
@click.option("--specs", is_flag=True, default=False, help="Validate all specs in specs/.")
@click.option("--handoffs", is_flag=True, default=False, help="Validate all handoffs in handoffs/.")
@click.option(
    "--specs-dir",
    default=None,
    help="Override the specs directory (default: specs/).",
)
@click.option(
    "--handoffs-dir",
    default=None,
    help="Override the handoffs directory (default: handoffs/).",
)
def check(
    run_all: bool,
    secrets: bool,
    specs: bool,
    handoffs: bool,
    specs_dir: str,
    handoffs_dir: str,
) -> None:
    """Run guardrail checks against the project.

    Returns exit code 1 if any check fails (CI-friendly).

    \b
    Examples:
        agentic-sdlc check --all
        agentic-sdlc check --secrets
        agentic-sdlc check --specs --handoffs
    """
    if not any([run_all, secrets, specs, handoffs]):
        click.echo(click.get_current_context().get_help())
        sys.exit(0)

    cfg = load_config()
    overall_pass = True
    config_path = find_config_file()
    project_root = config_path.parent if config_path else Path.cwd()

    # --all enables everything
    run_secrets = run_all or secrets
    run_specs = run_all or specs
    run_handoffs = run_all or handoffs

    # Secrets check
    if run_secrets:
        header("Secrets Scan")
        info(f"Scanning: {project_root}")
        findings = _scan_secrets(project_root)
        if findings:
            overall_pass = False
            error(f"Found {len(findings)} potential secret(s):")
            for fpath, lineno, label, snippet in findings:
                click.echo(
                    f"  {click.style('x', fg='red')} [{label}] {fpath}:{lineno}  {snippet[:80]}"
                )
        else:
            success("No secrets detected.")
        click.echo("")

    templates_cfg = cfg.get("templates", {})

    if run_specs:
        specs_path = _resolve_dir(specs_dir, project_root, templates_cfg.get("specs_dir", "specs"))
        if not _run_dir_validation("Spec Validation", "spec", specs_path, validate_spec_directory):
            overall_pass = False

    if run_handoffs:
        handoffs_path = _resolve_dir(handoffs_dir, project_root, templates_cfg.get("handoffs_dir", "handoffs"))
        if not _run_dir_validation("Handoff Validation", "handoff packet", handoffs_path, validate_handoff_directory):
            overall_pass = False

    # Summary
    if overall_pass:
        success("All checks passed.")
    else:
        error("One or more checks failed.")
        sys.exit(1)


def _resolve_dir(override: str | None, project_root: Path, default: str) -> Path:
    """Resolve a directory path: absolute override → use as-is; relative → anchor to project_root."""
    if override is None:
        return project_root / default
    p = Path(override)
    return p if p.is_absolute() else project_root / p


def _run_dir_validation(title: str, label: str, dir_path: Path, validator) -> bool:
    """Run a directory validator and report results. Returns True on pass."""
    header(title)
    if not dir_path.exists():
        warn(f"{label.capitalize()} directory not found: {dir_path} — skipping.")
        click.echo("")
        return True

    total, passed, all_errors = validator(dir_path)
    result = True
    if total == 0:
        warn(f"No {label} files found.")
    elif passed == total:
        success(f"All {total} {label}(s) passed.")
    else:
        result = False
        error(f"{total - passed}/{total} {label}(s) failed:")
        for msg in all_errors:
            click.echo(f"  {click.style('x', fg='red')} {msg}")
    click.echo("")
    return result


# ---------------------------------------------------------------------------
# Secret scanning helpers
# ---------------------------------------------------------------------------

def _scan_secrets(root: Path) -> List[Tuple[Path, int, str, str]]:
    """Scan files under root for secret patterns.

    Returns list of (path, line_number, label, snippet) tuples.
    """
    findings: List[Tuple[Path, int, str, str]] = []
    compiled = [(re.compile(pat), label) for pat, label in SECRET_PATTERNS]
    example_tokens = ("example", "placeholder", "your_", "<", "xxx")

    for fpath in _iter_files(root):
        try:
            lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue

        for lineno, line in enumerate(lines, start=1):
            stripped = line.lstrip()
            if stripped.startswith(("#", "//")):
                continue
            lowered = line.lower()
            if any(tok in lowered for tok in example_tokens):
                continue
            for pattern, label in compiled:
                if pattern.search(line):
                    findings.append((fpath.relative_to(root), lineno, label, line.strip()))
                    break

    return findings


def _iter_files(root: Path):
    """Yield non-skipped files with scannable extensions."""
    extra_names = {".env", ".envrc"}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames
            if d not in SKIP_DIRS and not d.startswith(".")
        ]
        dir_path = Path(dirpath)
        for name in filenames:
            fpath = dir_path / name
            if fpath.suffix.lower() in SCAN_EXTENSIONS or name in extra_names:
                yield fpath
