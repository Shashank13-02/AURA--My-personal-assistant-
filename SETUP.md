# AURA Setup Guide

AURA is a local-first personal assistant for Windows. It can use only local Python libraries for core file and memory tools, or add optional features such as desktop automation, voice, research, and document creation.

## 1. Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer
- PowerShell
- Internet access only for optional package downloads, Ollama model downloads, and web research

## 2. Clone the repository

```powershell
git clone https://github.com/Shashank13-02/AURA--My-personal-assistant-.git
cd AURA--My-personal-assistant-
```

## 3. Create a virtual environment

```powershell
python -m venv .venv-aura
.\.venv-aura\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev,desktop,voice,research,documents]"
```

If PowerShell blocks activation, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv-aura\Scripts\Activate.ps1
```

You can install only the features you need:

```powershell
python -m pip install -e .                  # Core features
python -m pip install -e ".[desktop]"       # System metrics and window automation
python -m pip install -e ".[voice]"        # Microphone and speech support
python -m pip install -e ".[research]"     # Managed-network certificate support
python -m pip install -e ".[documents]"    # Word, PDF, PowerPoint, and Excel support
python -m pip install -e ".[dev]"          # Ruff development checks
```

## 4. Configure local state

The included example configuration can be used as a starting point:

```powershell
Copy-Item config\aura.example.json aura.local.json
```

The default configuration separates the workspace and persistent AURA state:

- Workspace files: `workspace/`
- Memory, tasks, and recovery data: `.aura/`
- Local configuration: `aura.local.json`

Do not commit `aura.local.json`, `.aura/`, credentials, or the virtual environment.

## 5. Run AURA

Open the dashboard:

```powershell
python -m aura --ui
```

Or use one of the Windows launchers:

```powershell
.\StartAURA.cmd
# or
.\run_aura.ps1
```

Open `http://127.0.0.1:8765` if the browser does not open automatically.

Start text mode:

```powershell
python -m aura
```

Run a one-time command:

```powershell
python -m aura --command "create folder Demo then write file Demo/notes.md: Project notes"
```

## 6. Optional Ollama setup

AURA's dashboard and core file tools also work without Ollama. For local natural-language planning and reports:

1. Install Ollama.
2. Start the Ollama service.
3. Download a model:

```powershell
ollama pull llama3.2:3b
```

4. Verify the local setup:

```powershell
python -m aura --doctor
```

Inference stays on the configured local Ollama server. Ollama and web tools require network access only when those features are used.

## 7. Optional voice setup

Install the voice extras, then verify available microphones:

```powershell
python -m pip install -e ".[voice]"
python -m aura --list-microphones
python -m aura --voice
```

Enable wake-word mode:

```powershell
python -m aura --voice --wake-word
```

The Whisper model must already be cached. Set `allow_model_download` to `true` in configuration only if AURA should download the model automatically.

## 8. Development and verification

```powershell
python -m unittest discover -s tests -v
python -m ruff check .
python -m ruff format --check .
node --check aura\web\app.js
```

The unit test suite uses temporary workspaces and mocks model, network, and device operations.

## Troubleshooting

- **Python launcher is missing:** use `py -3` or verify `python --version`.
- **Port 8765 is occupied:** run `python -m aura --ui --port 8767`.
- **Activation is blocked:** use the process-level execution-policy command above.
- **Ollama model is unavailable:** run `ollama pull llama3.2:3b` and `python -m aura --doctor`.
- **Voice packages fail to install:** install voice extras separately and verify the microphone in Windows privacy settings.
- **Windows security blocks window automation:** use dashboard approvals and run only with access the user intends to grant.

See [README.md](README.md) for features, CLI usage, permissions, memory, and recovery behavior.
