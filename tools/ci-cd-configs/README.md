# CI/CD Configuration

This directory documents the continuous integration and deployment setup for the Agentic SDLC Framework.

## Workflows

### CI Pipeline (`.github/workflows/ci.yml`)

Runs on every push to `main`/`develop` and on pull requests targeting `main`.

| Job | Purpose |
|-----|---------|
| **lint** | Markdown lint (markdownlint-cli) + broken link check (lychee) |
| **validate-specs** | Ensures all specs have required sections via `validate-spec.py` |
| **security** | TruffleHog secret scanning on diffs; sensitive file detection |
| **structure** | Verifies `docs/`, `templates/`, `examples/`, `tools/` dirs and required files exist |
| **test** | Python syntax check (`py_compile`) on all guardrail scripts |

All jobs are non-blocking on `develop` but enforce on `main`.

### Security Scan (`.github/workflows/security-scan.yml`)

Runs daily at midnight UTC and on pushes to `main` that modify the workflow file.

| Job | Purpose |
|-----|---------|
| **dependency-scan** | SCA — checks for known vulnerabilities in Node.js and Python dependencies via `npm audit` and `pip-audit` |
| **secret-scan** | TruffleHog secret detection across the repository |
| **sensitive-files** | Detects accidentally committed secrets, keys, or credentials |

### Publish (`.github/workflows/publish.yml`)

Publishes the `agentic-sdlc` package to PyPI on GitHub release events.

## Local Development

Before pushing, you can run checks locally:

```bash
# Lint markdown
npx markdownlint-cli '**/*.md' --ignore node_modules --ignore CHANGELOG.md

# Validate specs
python tools/guardrail-scripts/validate-spec.py --dir ./specs

# Validate handoff packets
python tools/guardrail-scripts/check-handoff-packet.py --dir ./handoffs

# Run all guardrail checks (CI-equivalent)
agentic-sdlc check --all

# Syntax check all Python scripts
find tools/ -name '*.py' -exec python3 -m py_compile {} +
```

## Adding New Workflows

1. Create the YAML file in `.github/workflows/`
2. Follow the principle of least privilege for `permissions`
3. Use pinned action versions (SHA or tagged)
4. Never hardcode secrets — use GitHub Secrets for sensitive values
5. Document the new job in this README
