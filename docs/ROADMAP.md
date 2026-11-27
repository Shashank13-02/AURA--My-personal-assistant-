# AURA capability roadmap

The pasted blueprint defines a six-generation Personal AI Operating System. This repository
implements an initial foundation, with early desktop/research capabilities. A category is
complete only after its listed behavior is implemented and verified; no entire category
is currently marked complete.

## Current architecture

```text
Local dashboard / text CLI / optional voice
    -> deterministic command router or local Ollama JSON planner
    -> schema validation and permission policy
    -> file / Windows / browser / research / knowledge tools
    -> result checks, SQLite audit, checkpoints and reporting
```

Tools return structured results and can pass them to later steps. New tools must declare
arguments, confirmation behavior, and whether retrying is safe. Only read operations with
transient failures may retry automatically. Writes are never retried automatically.

## Capability map

| Area | Current implementation | Still required |
| --- | --- | --- |
| Voice & conversation | Optional local Whisper, system TTS, activation phrase, persistent history, local Llama | Dedicated wake detector, speaker authorization, barge-in, measured multilingual accuracy |
| Windows control | Allowlisted launches, window discovery and verified primary-desktop arrangement; optional screenshots | Accessibility automation, settings and device control |
| Browser & research | Source discovery, public HTML/text reading, source collection, cited drafts with URL validation | Tab automation, independent claim verification, PDFs, robust search-provider adapters |
| File management | Scoped operations, uploads/downloads, bounded ZIP archives, duplicate discovery, and recovery | Bulk organization and scheduled backup |
| Office productivity | Basic DOCX/XLSX/PPTX/PDF creation and text extraction, dashboard previews | Advanced templates, formulas/charts, editing, Unicode PDF shaping, and Office rendering verification |
| Programming | Workspace code/text editing; no shell execution | Isolated command runner, Git/IDE integration, dependency and deployment workflows |
| Personal productivity | Persistent tasks, local events, opt-in due reminders, daily briefings and calendar export | Connected calendars, recurring schedules and reminders after application exit |
| Communications | No account integrations | Authorized read/draft adapters; explicit approval before sending/publishing |
| System monitoring | On-demand CPU/RAM/disk/battery via optional psutil | Enabled monitoring service, meaningful alerts, hardware/security metrics |
| IoT & smart home | No device integrations | MQTT, Home Assistant and ESP32/Arduino adapters |
| Visual intelligence | Optional screenshot capture | OCR, vision analysis and verified accessibility/UI actions |
| Creative studio | No generation integrations | Approved image/audio/video providers and lightweight local editing |
| Personal knowledge | Keyword search with citations; notes/history retrieval; standalone document extraction | Document indexing, embeddings, OCR and project relationships |
| Autonomous agents | Bounded plans, progress/approval handoffs, audited execution, safe retries and manual durable resume | Dynamic replanning, automatic restart, proactive orchestration |
| Security & privacy | Workspace boundaries, approvals, checkpoints, token/origin-protected loopback dashboard and inference | Encryption/credential vault, user authentication, isolated code execution and retention controls |

## Development generations

1. **Foundation:** harden the current text/voice loop, measure speech reliability, add a
   lightweight wake detector and validate safe execution under interruptions. Local tools
   must remain usable when Ollama or optional dependencies are unavailable.
2. **Desktop agent:** add Windows accessibility adapters, verified window operations,
   document generation, and screen understanding. Prefer official APIs and check outcomes.
3. **Research agent:** add search adapters, source comparison, PDF ingestion and a
   searchable personal knowledge index with provenance and deletion controls.
4. **Productivity agent:** add calendar/tasks/reminders, approved communication drafts,
   Office workflows and a restricted development runner. Sending and deployment remain approved actions.
5. **Physical agent:** integrate MQTT/Home Assistant and authorized devices. Add authenticated
   mobile/remote access without exposing unauthenticated desktop control.
6. **Autonomous AURA:** implement durable tasks, recovery/replanning, multimodal context,
   opt-in monitoring and proactive alerts. Preserve auditable action boundaries throughout.

## Next acceptance checks

- Test continuous speech, activation, and Ctrl+C on the intended Windows microphone and voices.
- Evaluate Llama 3.2 3B planning on representative English, Hindi and Hinglish workflows.
- Verify claims against retrieved evidence and add authenticated calendar adapters.
- Verify advanced Office layouts in their native applications and extend document composition.
- Keep agents lightweight on the HP 15s; load advanced models only when needed and make
  any cloud transfer explicit. Do not claim support for unimplemented integrations.
