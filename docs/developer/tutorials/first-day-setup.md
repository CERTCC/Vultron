---
stakeholder_type: [project-contributor]
---

# First day maintainer setup

By the end of this tutorial, we will have a working local maintainer environment: dependencies installed, baseline tests running, and local docs available.

## Prerequisites

- Python 3.14+
- `uv`
- Git

## Step 1: clone and enter the repo

Run:

```bash
git clone https://github.com/CERTCC/Vultron.git
cd Vultron
```

Notice that the repository root contains `vultron/`, `test/`, `docs/`, `notes/`, and `specs/`.

## Step 2: install the dev environment

Run:

```bash
uv sync --dev --group ontology
```

Notice that `.venv/` is created and synced.
The `ontology` group holds `rdflib`, which the ontology generators and their tests need and no deployed image carries.

## Step 3: check the checkout by running the unit suite once

Run:

```bash
uv run pytest -n auto --tb=short > /tmp/last-test-run.log 2>&1; rc=$?; tail -5 /tmp/last-test-run.log; printf '\nexit: %s\n' "$rc"; (exit $rc)
```

Notice that the final lines report the pytest summary.

This is a one-off check that your checkout works, not the gate a pull request runs.
That gate is the targeted set — see [How to run maintainer tests](../how-to/run-tests.md).

## Step 4: run local docs with maintainer pages enabled

Run:

```bash
uv run mkdocs serve
```

Now open <http://127.0.0.1:8000/developer/>.

Notice that the maintainer docs under `docs/developer/` are available locally.

## Step 5: optional Docker docs path

If you prefer containerized docs development, create the `.env` file that Docker Compose reads, if you have not created it yet, then start the `docs` service:

```bash
cp docker/.env.example docker/.env
docker compose -f docker/docker-compose.yml up docs
```

Then open <http://127.0.0.1:8000/developer/>.

## What we accomplished

We now have a local maintainer setup that supports code changes, test runs, and dev-only maintainer docs.

## Troubleshooting

- If `uv sync --dev --group ontology` fails, verify Python 3.14+ and run it again.
- If `mkdocs serve` starts but `/developer/` is missing, confirm you are running `mkdocs serve` (not `mkdocs build`) — draft pages are served locally but excluded from production builds.
- If Docker docs do not include maintainer pages, ensure you started the `docs` service from `docker/docker-compose.yml`.
