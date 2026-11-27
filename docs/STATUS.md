# AURA project status

Updated 13 November 2026. Version 0.2 adds a working local dashboard, document tools,
archives, and durable recovery. The complete fifteen-area blueprint remains in progress.

## Implemented

- Modular text/voice interfaces, local Ollama planning, strict tool contracts, and bounded workflows.
- Workspace file creation, reading, editing, copying, moving, search, and recoverable changes.
- Persistent conversation history, personal notes, and keyword knowledge retrieval with citations.
- Public page extraction, source discovery with provider fallback, and cited Markdown report drafting.
- Local tasks, deadlines, events, calendar export, daily briefings, and opt-in reminders while running.
- Approved application launching, window discovery/arrangement, system metrics, and screenshots.
- Confirmation policies, execution audits, cancellation between actions, and recovery checkpoints.
- Contributor guide, workflow examples, integration scripts, and a separate installed `.venv-aura`.
- Responsive dashboard with guided forms, plan review, live progress, approvals, and settings.
- File uploads/downloads, bounded ZIP archives, and SHA-256 duplicate discovery.
- Basic DOCX/PDF/PPTX/XLSX creation and document text extraction/previews.
- Manual durable resume preserving completed results and protecting uncertain retries.
- Persisted reminder settings and a one-click Windows launcher.

## Verification

87 automated tests pass. Ruff lint/format, JavaScript syntax, and dependency checks pass.
Diagnostics confirm Python 3.12.14, installed feature libraries, and reachable Llama 3.2 3B.
A real local Llama 3.2 3B
workflow created a folder and file, preserving the requested contents. Windows discovery
returned visible windows during a read-only check. Public HTTPS page extraction and
search-provider responses were verified, with certificate verification enabled.

Browser checks verified compact navigation, task creation/completion, calendar creation,
Word creation/preview, and approved text editing. Desktop and compact layouts render correctly.
Tests cover API permissions, scoped downloads, cancellation/shutdown, resumed results,
archive safety, and Office/PDF text round trips.

Search results are candidate sources: provider challenges, broad results, and relevance
limits still need handling by the research workflow. Retrieved evidence is not independent
fact verification. Microphone recognition, synthesized speech, screenshots, and actual
window movement still need an interactive hardware check; their software paths and
dependencies are present. No account calendar, email, or messaging service is connected.

Office exports are basic, with no advanced charts, formulas, or native application editing.
PDF creation supports Western European text; use Word for Hindi. Memory/checkpoints are
unencrypted. The dashboard has no multi-user login or independent security audit.
See [PRIVACY.md](PRIVACY.md).

## Start

Double-click `C:\AURA\StartAURA.cmd`, run `.\run_aura.ps1`, or execute
`.\.venv-aura\Scripts\python.exe -m aura --ui`. The dashboard runs at
`http://127.0.0.1:8765`. Repeated launches reuse it. Keep the launcher running.
Use `--doctor` for diagnostics, `--voice --wake-word` for speech, and `--reminders`
for local alerts. Voice requires a cached Whisper model or explicitly enabled model download.

See [README.md](../README.md) for commands and [ROADMAP.md](ROADMAP.md) for the next
generations, including advanced Office composition, connected calendars, vision,
IoT, and automatic workflow restart.
