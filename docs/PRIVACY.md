# AURA privacy and product boundaries

AURA is a local personal workspace assistant. It combines voice/text requests, research,
file tools, document creation, task management, project memory, and inspectable workflows.
Its current focus is work on a Windows computer. Siri has deeper phone, communication,
smart-home, and operating-system integrations; AURA does not yet offer feature parity.

## What stays local

- Ollama planning uses a configured loopback HTTP server and local model.
- Whisper transcribes microphone recordings locally; the dashboard records only when requested.
- Conversation, notes, tasks, calendar events, and workflow audits live in local SQLite.
- Created files and uploads remain in the selected workspace; checkpoints remain in the state folder.
- Guided file, task, calendar, and document actions can run without an AI model.

## What uses external access

Web research sends queries or page requests to search providers and source websites.
Opening an external site also exposes ordinary browser/network metadata to that site.
Installing packages and optionally downloading a speech model contact their providers.
Speech-model downloads are disabled by default. No cloud LLM, account calendar, messaging,
or IoT connection is configured by this dashboard.

## Current protections and limits

The dashboard listens only on `127.0.0.1`, checks Host/Origin, and requires a random API token.
File tools enforce workspace boundaries. Protected actions request approval. Audits and
checkpoints support inspection and recovery; Stop prevents subsequent actions, while an
in-flight operation may finish. Retrieved text is treated as data rather than permission.

Local state and recovery files are **unencrypted**. The dashboard relies on the computer's
user account and does not provide speaker authentication, multi-user login, or remote access.
Local storage alone does not protect against malware or someone with access to your account.
Use appropriate Windows account permissions and disk encryption. AURA has not received an
independent security audit, so claims of being categorically more secure than Siri are unwarranted.

Its distinctive design is the combination of local AI, persistent project context, research
and document tools, visible action plans, and recoverable workflow execution. These are
implemented design choices, not a claim that no other assistant offers similar features.
