# AURA — Adaptive Unified Research Assistant

A local personal assistant with separate interfaces, intelligence, permissions, tools,
memory, and execution feedback. Version 0.2 adds a working dashboard, local document tools,
archives, and durable workflow recovery. The [roadmap](docs/ROADMAP.md) records remaining capabilities.
See [current status](docs/STATUS.md) for implemented features and verification limits.

## Start on Windows

Python 3.10 or newer is required. The core uses only the standard library; Ollama is a
separate local service. The original `.venv` may reference a missing Python installation;
create a fresh environment instead of replacing it:

```powershell
python -m venv .venv-aura
.\.venv-aura\Scripts\Activate.ps1
python -m pip install -e ".[dev,desktop,voice,research,documents]"
python -m aura --doctor
python -m aura --ui
```

This checkout now has a separate `.venv-aura` environment with the extras installed.
Double-click `StartAURA.cmd`, or run `.\run_aura.ps1`, to open the dashboard at
`http://127.0.0.1:8765`. Keep the launcher running; Ctrl+C closes the server.
Repeated launches open the existing dashboard. Use `--port 8767` if another app owns the port.
The PowerShell launcher accepts the same arguments, such as `--doctor` or `--voice`.
`python -m aura` still starts text mode; `--ui --no-browser` serves without opening a tab.

See [SETUP.md](SETUP.md) for a complete Windows installation and launch guide.

## Dashboard

- **Overview:** task counts, upcoming events, recent work, and guided shortcuts.
- **Assistant:** conversation, plan review, progress, and optional local voice transcription.
  Microphone input fills the composer so you can review it before sending.
- **Tasks & calendar:** create and complete tasks, add local events, and download calendar exports.
- **Workspace:** browse folders, upload files up to 5 MB, preview documents, edit text,
  download files, move/rename, create/extract ZIP archives, and find duplicates.
- **Research:** supply a topic and optional source URLs, then save a cited report.
- **Documents:** create Word, PDF, PowerPoint, or Excel files from text and CSV tables.
- **Activity:** inspect saved workflows, resume incomplete work, and restore file checkpoints.
- **Settings:** configure folders, your name, the local model, speech, and due-reminder alerts.

Guided local actions work without Ollama. The interface displays approvals for protected
actions and a Stop button during execution. Folder changes do not move existing data.
The dashboard binds only to loopback, requires a per-server API token, and checks request
origins. It is intended for the current computer user, with no remote or multi-user login.

Use `py -3` instead of `python` if the Windows launcher points to a working installation.
Alternatively, the package runs directly from this repository with a working Python
executable, without installation. Install extras only for the features you need:
`.[desktop]` enables system metrics/screenshots, `.[voice]` enables speech, and `.[dev]`
enables Ruff. Core file and memory commands work without these extras.
`.[research]` adds platform certificate-store support for HTTPS on managed networks.
`.[documents]` installs local Office/PDF creation and extraction libraries.
TLS certificate verification stays enabled. Search results must overlap the query text
before AURA accepts them as candidate sources; this basic filter does not verify claims.

For conversation and natural-language planning, start Ollama with `llama3.2:3b` installed.
All inference stays on the configured loopback server. Internet access is needed only
for explicit web tools and optional first-time model/package downloads.

## Use AURA

```powershell
python -m aura --command "create folder Hackathon then write file Hackathon/notes.md: Project notes"
python -m aura --command "remember project: Preparing for the hackathon"
python -m aura --command "search knowledge hackathon"
python -m aura --command "Create a folder called Demo and save a short project description inside it" --plan
python -m aura --offline --execute-plan examples/workspace_workflow.json
python -m aura --execute-plan examples/research_workflow.json
python -m aura --execute-plan examples/research_discovery_workflow.json
```

`--plan` prints the proposed JSON without executing tools. `--execute-plan` accepts the
same format and applies normal permissions. The workspace example creates files and
fails safely if its notes file already exists. Edit the research example to supply actual
sources; web access requires confirmation. AURA reads those sources, asks local Ollama
to draft a cited Markdown report, and saves it in the workspace. Web search currently
opens a search page. `find research sources TOPIC` discovers up to five source URLs
through DuckDuckGo HTML, with a Bing RSS fallback; the discovery workflow reads and summarizes them.
Provider challenges and unreadable sources are reported. Independent fact verification
is still required, and generated reports citing URLs outside the collected sources are rejected.

In text mode, use `/help`, `/tools`, `/runs`, `/stop`, and `/quit`. Multi-step requests
can reference previous results with `{"$ref": "read.content"}`. Unknown tools, malformed
arguments, forward references, and oversized plans are rejected. Each completed action
and failed tool attempt is recorded. A failed or denied step stops later actions; earlier
completed work remains listed in the report. Resume an incomplete workflow in Activity or
with `python -m aura --resume RUN_ID`. Completed steps are reused with their saved results.
An interrupted action that may have changed data requires approval before retrying.
Recovery is manual; there is no automatic rollback or background crash restart.

## Documents and archives

Document exports support headings, paragraphs, and bounded CSV tables. PowerPoint tables
are represented as text rows. Excel imports remain text rather than executable formulas.
These are basic exports; advanced templates, charts, formulas, document editing, and Office
application integration remain planned. PDF export supports Western European text; choose
Word for Hindi or other Unicode text. Extraction supports Office text and up to 100 PDF
pages; scanned PDFs need OCR, which is not implemented.

ZIP workflows refuse traversal, symlinks, encryption, conflicting paths, and overwrites.
Limits are 2,000 entries and 100 MB expanded content, with a 50 MB per-file limit.
Duplicate discovery hashes up to 100 MB of eligible workspace files; it never deletes them.

## Tasks, reminders, calendars, and windows

```powershell
python -m aura --command "add task Prepare report due 2026-11-20"
python -m aura --command "add event Hackathon at 2026-11-21T10:00:00+05:30"
python -m aura --command "export calendar to calendar/hackathon.ics"
python -m aura --command "daily briefing"
python -m aura --reminders
```

Tasks and events persist locally. `complete task ID` marks a task done. Dates without
a time are deadlines at 23:59:59 in the computer's local timezone; explicit ISO offsets
are accepted. `remind me TITLE at ISO_TIME` adds a due alert. `--reminders` checks overdue
open tasks every 15 seconds while the interactive application runs and prints each
alert once. The dashboard Settings toggle also enables reminders and persists that choice.
Completed tasks do not alert. AURA does not run reminders after it exits.

Calendar exports contain `VEVENT` entries and `VTODO` tasks in an RFC 5545 `.ics` file.
Import that file into a compatible calendar; task import support varies by calendar app.
These are local events, with no connection to Google Calendar or Outlook accounts.

`list windows` discovers visible window titles. `arrange TITLE on the left` or
`arrange TITLE on the right` places a uniquely matched window on half of the primary
desktop after confirmation and checks the resulting rectangle. Ambiguous titles are
rejected; use the full title shown by `list windows`.

## Voice and configuration

```powershell
python -m aura --list-microphones
python -m aura --config config/aura.example.json --voice --wake-word
```

Voice mode records successive eight-second chunks with CPU/int8 Whisper. With `--wake-word`,
transcribed requests must begin with “Hey AURA” or “AURA”; subsequent requests are accepted
for 30 seconds. This is transcription-based activation, with chunk latency, rather than
a dedicated wake-word detector. Replies use installed system voices. Ctrl+C interrupts
work and speech. Speaker authentication and simultaneous speech interruption are planned.

The Whisper model must already be cached. Set `allow_model_download` to `true` explicitly
to allow its first download. `language: null` enables language detection; `"hi"` or `"en"`
forces a language. Set `microphone` to an input device index and `voice_id` to an installed
voice identifier. No model or device is initialized on import or in text mode.

The example config resolves paths relative to its own directory. To create
`aura.local.json` at the repository root, use `"workspace": "workspace"` and
`"state_dir": ".aura"`. CLI path overrides are supported. Workspace and state must
be separate directories. `--offline` runs explicit local commands and JSON plans
without model planning or web tools; normal local Ollama inference also works without internet.

## Permissions, memory, and recovery

File tools operate only inside the configured workspace. Traversal, paths resolving outside
it, hidden paths, and Windows device names are blocked. New files do not overwrite existing
data. Overwriting, moving, removing, restoring, launching applications, screen capture,
and web access require approval for the concrete action (a dialog in the dashboard,
or typing `yes` in text mode). Noninteractive execution
denies actions requiring confirmation. The model cannot bypass this policy or execute a shell.

Memory, conversations, and audits are stored locally in `.aura/aura.sqlite3`. File recovery
data lives in `.aura/checkpoints/`. These are local plaintext data; avoid supplying secrets.
Removing a single file or overwriting it records a checkpoint. Use `restore CHECKPOINT_ID`
to recover it. Restoring a trashed/moved file fails if the original path is occupied.
Restoring an overwritten version checkpoints the current version first. Bulk deletion
and permanent deletion are unavailable.

Ctrl+C prevents subsequent actions. An action already submitted to Windows or an in-flight
file operation may finish; this is not an operating-system-wide emergency kill switch.
Retrieved pages and documents are data, not permission to act. Research reports are model
drafts with sources, not a guarantee of independent fact verification.
See [privacy and product boundaries](docs/PRIVACY.md) for how local data and external access work.

## Development

```powershell
python -m unittest discover -s tests -v
python -m ruff check .
python -m ruff format --check .
python -m scripts.verify_local_model
```

The last command is an opt-in integration check using a temporary workspace and local Ollama.
`python -m scripts.verify_research` checks public source discovery and page extraction using internet access.
See [AGENTS.md](AGENTS.md) for contributor guidance. The original script is retained in
`legacy/aura_voice.py`; `aura_voice.py` now launches the shared modular voice interface.
