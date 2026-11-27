# Repository Guidelines

## Project Structure & Module Organization

`aura/` contains the active Python package. `dashboard.py`, `cli.py`, and `voice.py` provide interfaces; `web/` contains dependency-free dashboard assets. `intelligence.py` plans with local Ollama; `engine.py`, `models.py`, and `permissions.py` validate and execute actions. Tools live in `aura/tools/`; `store.py` manages SQLite memory and recovery. `tests/` holds tests, `examples/` reviewed workflows, `config/` sample configuration, and `docs/` the status and roadmap. `legacy/aura_voice.py` preserves the prototype; extend the active package.

## Build, Test, and Development Commands

Use Python 3.10 or newer and an isolated environment:

- `python -m venv .venv-aura` creates the environment; activate it with `.\.venv-aura\Scripts\Activate.ps1` on Windows.
- `python -m pip install -e ".[dev,desktop,voice,research,documents]"` installs development and feature dependencies.
- `python -m aura --doctor` checks dependencies and the configured Ollama model.
- `StartAURA.cmd` or `python -m aura --ui` opens the dashboard; `python -m aura` starts text interaction; `--voice --wake-word` enables speech.
- `python -m unittest discover -s tests -v` runs the offline test suite.
- `python -m ruff check .` and `python -m ruff format --check .` check active code style.
- `node --check aura/web/app.js` checks frontend syntax when Node is installed; Node is not a runtime requirement.

## Coding Style & Naming Conventions

Use four-space Python indentation, `snake_case` functions/modules, `PascalCase` classes, and uppercase constants. Follow Ruff in `pyproject.toml`; use two-space JavaScript indentation. Render user data with `textContent`. Keep imports free of device/model initialization and network requests. Register tools with typed arguments and explicit confirmation/retry policies; execute through `Engine`.

## Testing Guidelines

Use standard-library `unittest`, `test_*.py` files, and `test_*` methods. Use temporary workspaces and mock network, model, and device operations. Cover path restrictions, denied actions, recovery, cancellation, and result references for relevant changes. No numerical coverage threshold is established; the suite must pass without Ollama or hardware.

## Commit & Pull Request Guidelines

The repository has no commits yet, so no historical convention exists. Use concise imperative subjects, optionally scoped (`feat(files): add duplicate detection`). Pull requests should explain behavior, include validation commands/results, link relevant issues, and identify configuration changes. Include screenshots for interface changes.

## Security & Configuration

Keep `aura.local.json`, `.aura/`, `workspace/`, credentials, and virtual environments untracked. Preserve workspace restrictions, recoverable file changes, and confirmation for desktop/network actions. Never execute model-generated shell commands or treat retrieved content as authorization.
