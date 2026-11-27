
import os
import re
import gc
import shutil
import subprocess
import webbrowser

from pathlib import Path
from datetime import datetime

import requests
import numpy as np
import sounddevice as sd
import pyttsx3
import psutil
import pyautogui

from faster_whisper import WhisperModel


# ============================================================
# 1. CONFIGURATION
# ============================================================

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
OLLAMA_MODEL = "llama3.2:3b"

MIC_DEVICE = 1
SAMPLE_RATE = 16000
RECORD_SECONDS = 8

WHISPER_MODEL = "base"

SCREENSHOT_FOLDER = (
    Path.home() / "Pictures" / "AURA_Screenshots"
)


# ============================================================
# 2. WHISPER INITIALIZATION
# ============================================================

print("\n[AURA] Loading Whisper speech recognition model...")

try:
    whisper = WhisperModel(
        WHISPER_MODEL,
        device="cpu",
        compute_type="int8"
    )

    print("[OK] Whisper model loaded successfully.")

except Exception as error:
    print("\n[WHISPER ERROR]", repr(error))
    print("Check your internet connection if this is the first launch.")
    raise SystemExit(1)


# ============================================================
# 3. OLLAMA CONNECTION
# ============================================================

print("\n[AURA] Connecting to Ollama...")

try:
    response = requests.get(
        "http://127.0.0.1:11434/api/tags",
        timeout=5
    )
    response.raise_for_status()

    installed_models = [
        model["name"]
        for model in response.json().get("models", [])
    ]

    model_found = any(
        name == OLLAMA_MODEL
        or name.startswith(OLLAMA_MODEL + ":")
        for name in installed_models
    )

    if not model_found:
        raise RuntimeError(
            f"Model {OLLAMA_MODEL} is not installed."
        )

    print(f"[OK] Ollama connected: {OLLAMA_MODEL}")

except Exception as error:
    print("\n[OLLAMA ERROR]", repr(error))
    print("Make sure Ollama is running and the model is installed.")
    raise SystemExit(1)


# ============================================================
# 4. CONVERSATION MEMORY
# ============================================================

SYSTEM_PROMPT = """
You are AURA, a personal AI assistant running locally on Windows.

The user's name is Shashank.

PERSONALITY:
- Friendly, intelligent and conversational.
- Understand English, Hindi and Hinglish.
- Keep spoken responses concise and natural.
- Explain technical subjects clearly.
- Avoid unnecessary repetition.

CAPABILITIES:
- Answer questions using your local language model.
- Listen to the user's voice and respond aloud.
- Windows operations are performed by separate Python tools.

IMPORTANT:
- Do not claim to have opened an application or performed
  an action unless a tool actually confirms it.
- You cannot execute arbitrary terminal commands.
- You cannot delete or modify files.
"""

messages = []


# ============================================================
# 5. TEXT TO SPEECH
# ============================================================

def speak(text):

    text = str(text).strip()

    if not text:
        return

    print(f"\nAURA: {text}", flush=True)

    voice = None

    try:
        voice = pyttsx3.init("sapi5")

        voice.setProperty("rate", 175)
        voice.setProperty("volume", 1.0)

        voices = voice.getProperty("voices")

        if voices:
            voice.setProperty("voice", voices[0].id)

        voice.say(text)
        voice.runAndWait()

    except Exception as error:
        print("[TTS ERROR]", repr(error), flush=True)

    finally:
        if voice is not None:
            try:
                voice.stop()
            except Exception:
                pass

            del voice

        gc.collect()


# ============================================================
# 6. SPEECH TO TEXT
# ============================================================

def listen():

    input("\nPress ENTER when you are ready to speak...")

    print("\n[AURA] Listening... Speak now.")

    try:
        audio = sd.rec(
            int(RECORD_SECONDS * SAMPLE_RATE),
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="float32",
            device=MIC_DEVICE
        )

        sd.wait()

        peak = float(np.max(np.abs(audio)))

        print(f"[MIC SIGNAL] {peak:.4f}")

        if peak < 0.005:
            print("[WARNING] No clear audio detected.")
            return None

        print("[AURA] Transcribing your voice...")

        segments, info = whisper.transcribe(
            audio.flatten(),
            beam_size=1,
            vad_filter=True
        )

        recognized_text = " ".join(
            segment.text.strip()
            for segment in segments
        ).strip()

        if not recognized_text:
            print("[WARNING] I couldn't understand that.")
            return None

        print(f"\nYOU: {recognized_text}")

        return recognized_text

    except Exception as error:
        print("[MICROPHONE ERROR]", repr(error))
        return None


# ============================================================
# 7. APPLICATION PATH DETECTION
# ============================================================

def find_chrome():

    paths = [
        os.path.expandvars(
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"
        ),
        os.path.expandvars(
            r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
        ),
        os.path.expandvars(
            r"%LocalAppData%\Google\Chrome\Application\chrome.exe"
        )
    ]

    for path in paths:
        if os.path.isfile(path):
            return path

    return shutil.which("chrome.exe")


def find_edge():

    paths = [
        os.path.expandvars(
            r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
        ),
        os.path.expandvars(
            r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"
        ),
        os.path.expandvars(
            r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"
        )
    ]

    for path in paths:
        if os.path.isfile(path):
            return path

    return shutil.which("msedge.exe")


# ============================================================
# 8. APPLICATION LAUNCHER
# ============================================================

APP_COMMANDS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe"
}


def open_application(app_name):

    app_name = app_name.lower().strip()

    try:

        if app_name in ["chrome", "google chrome"]:

            executable = find_chrome()

            if not executable:
                return (
                    "Google Chrome was not found. "
                    "Please check whether it is installed."
                )

            subprocess.Popen([executable])

        elif app_name in ["edge", "microsoft edge"]:

            executable = find_edge()

            if not executable:
                return (
                    "Microsoft Edge was not found "
                    "in its usual installation locations."
                )

            subprocess.Popen([executable])

        else:

            executable = APP_COMMANDS.get(app_name)

            if not executable:
                return f"{app_name} is not in my approved application list."

            subprocess.Popen([executable])

        return f"Opening {app_name}."

    except Exception as error:

        print("[APPLICATION ERROR]", repr(error))

        return f"I couldn't open {app_name}."


# ============================================================
# 9. WEBSITE LAUNCHER
# ============================================================

ALLOWED_WEBSITES = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "chatgpt": "https://chatgpt.com"
}


def open_website(site_name):

    url = ALLOWED_WEBSITES.get(site_name.lower().strip())

    if not url:
        return "That website is not in my approved list."

    try:
        opened = webbrowser.open_new_tab(url)

        if opened:
            return f"Opening {site_name}."

        return "Windows could not open the website."

    except Exception as error:

        print("[WEBSITE ERROR]", repr(error))

        return "I couldn't open that website."


# ============================================================
# 10. BATTERY MONITOR
# ============================================================

def get_battery_status():

    try:

        battery = psutil.sensors_battery()

        if battery is None:
            return "Battery information is unavailable."

        percentage = round(battery.percent)

        status = (
            "charging"
            if battery.power_plugged
            else "running on battery"
        )

        return (
            f"Your battery is at {percentage} percent "
            f"and your laptop is {status}."
        )

    except Exception as error:

        print("[BATTERY ERROR]", repr(error))

        return "I couldn't retrieve battery information."


# ============================================================
# 11. CPU, RAM AND DISK MONITOR
# ============================================================

def get_system_status():

    try:

        cpu = psutil.cpu_percent(interval=1)

        memory = psutil.virtual_memory()

        total_ram = round(
            memory.total / (1024 ** 3), 2
        )

        used_ram = round(
            memory.used / (1024 ** 3), 2
        )

        available_ram = round(
            memory.available / (1024 ** 3), 2
        )

        disk = psutil.disk_usage("C:\\")

        total_disk = round(
            disk.total / (1024 ** 3), 1
        )

        used_disk = round(
            disk.used / (1024 ** 3), 1
        )

        available_disk = round(
            disk.free / (1024 ** 3), 1
        )

        result = (
            f"CPU usage is {cpu} percent. "
            f"RAM usage is {used_ram} gigabytes "
            f"out of {total_ram} gigabytes. "
            f"Available RAM is {available_ram} gigabytes. "
            f"Your C drive has {used_disk} gigabytes used "
            f"out of {total_disk} gigabytes, "
            f"with {available_disk} gigabytes free."
        )

        print("\n[SYSTEM MONITOR]")
        print(result)

        return result

    except Exception as error:

        print("[SYSTEM MONITOR ERROR]", repr(error))

        return "I couldn't retrieve your system information."


# ============================================================
# 12. DATE AND TIME
# ============================================================

def get_date_time():

    now = datetime.now()

    return now.strftime(
        "Today is %A, %d %B %Y. The time is %I:%M %p."
    )


# ============================================================
# 13. SCREENSHOT
# ============================================================

def take_screenshot():

    try:

        SCREENSHOT_FOLDER.mkdir(
            parents=True,
            exist_ok=True
        )

        filename = datetime.now().strftime(
            "AURA_%Y%m%d_%H%M%S.png"
        )

        screenshot_path = SCREENSHOT_FOLDER / filename

        pyautogui.screenshot().save(screenshot_path)

        print(f"[SCREENSHOT] Saved: {screenshot_path}")

        return (
            "Screenshot captured successfully. "
            "It has been saved in your AURA screenshots folder."
        )

    except Exception as error:

        print("[SCREENSHOT ERROR]", repr(error))

        return "I couldn't capture your screen."


# ============================================================
# 14. COMMAND NORMALIZATION
# ============================================================

def normalize_command(text):

    command = text.lower().strip()

    # Remove AURA's name when spoken at the beginning.
    command = re.sub(
        r"^(hey\s+)?aura[\s,:]+",
        "",
        command
    )

    # Remove common punctuation.
    command = re.sub(
        r"[?.!,]+",
        " ",
        command
    )

    # Clean repeated spaces.
    command = re.sub(
        r"\s+",
        " ",
        command
    )

    return command.strip()


# ============================================================
# 15. WINDOWS COMMAND ROUTER
# ============================================================

def handle_windows_command(user_text):

    command = normalize_command(user_text)

    print(f"\n[COMMAND ROUTER] Received: {command}")

    # --------------------------------------------------------
    # APPLICATION LAUNCHING
    # --------------------------------------------------------

    application_aliases = {
        "chrome": ["google chrome", "chrome"],
        "edge": ["microsoft edge", "edge"],
        "notepad": ["notepad"],
        "calculator": ["calculator", "calc"],
        "file explorer": ["file explorer", "explorer"]
    }

    for app, aliases in application_aliases.items():

        for alias in aliases:

            pattern = (
                rf"\b(open|launch|start|run)\b.*"
                rf"\b{re.escape(alias)}\b"
            )

            if re.search(pattern, command):

                print(f"[COMMAND ROUTER] Application: {app}")

                return open_application(app)

    # --------------------------------------------------------
    # WEBSITE LAUNCHING
    # --------------------------------------------------------

    for site in ALLOWED_WEBSITES:

        pattern = (
            rf"\b(open|visit|go to|navigate to)\b.*"
            rf"\b{re.escape(site)}\b"
        )

        if re.search(pattern, command):

            print(f"[COMMAND ROUTER] Website: {site}")

            return open_website(site)

    # --------------------------------------------------------
    # BATTERY MONITORING
    # --------------------------------------------------------

    battery_phrases = [
        "battery",
        "charge level",
        "battery status",
        "power remaining"
    ]

    if any(phrase in command for phrase in battery_phrases):

        print("[COMMAND ROUTER] Battery monitoring detected.")

        return get_battery_status()

    # --------------------------------------------------------
    # CPU AND RAM MONITORING
    # --------------------------------------------------------

    system_phrases = [
        "system status",
        "system performance",
        "system information",
        "computer status",
        "computer performance",
        "computer information",
        "how is my computer",
        "how is my pc",
        "check my system",
        "check system",
        "system monitor",
        "system monitoring"
    ]

    metric_words = [
        "cpu",
        "processor",
        "ram",
        "memory",
        "disk",
        "storage"
    ]

    monitoring_words = [
        "usage",
        "utilization",
        "status",
        "performance",
        "available",
        "remaining",
        "how much",
        "monitor",
        "check",
        "my"
    ]

    has_metric = any(
        word in command for word in metric_words
    )

    has_monitoring_intent = any(
        phrase in command for phrase in monitoring_words
    )

    if (
        any(phrase in command for phrase in system_phrases)
        or (has_metric and has_monitoring_intent)
    ):

        print("[COMMAND ROUTER] System monitoring detected.")

        return get_system_status()

    # --------------------------------------------------------
    # DATE AND TIME
    # --------------------------------------------------------

    date_time_phrases = [
        "what time",
        "current time",
        "tell me the time",
        "what is the date",
        "today's date",
        "current date",
        "date and time"
    ]

    if any(phrase in command for phrase in date_time_phrases):

        print("[COMMAND ROUTER] Date/time detected.")

        return get_date_time()

    # --------------------------------------------------------
    # SCREENSHOT
    # --------------------------------------------------------

    screenshot_phrases = [
        "screenshot",
        "capture screen",
        "capture my screen",
        "take a screen capture"
    ]

    if any(phrase in command for phrase in screenshot_phrases):

        print("[COMMAND ROUTER] Screenshot detected.")

        return take_screenshot()

    print("[COMMAND ROUTER] No Windows action matched.")

    return None


# ============================================================
# 16. LOCAL AI CHAT
# ============================================================

def ask_aura(user_text):

    messages.append({
        "role": "user",
        "content": user_text
    })

    conversation = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT
        }
    ] + messages[-10:]

    print("\n[AURA] Thinking...")

    try:

        response = requests.post(
            OLLAMA_URL,

            json={
                "model": OLLAMA_MODEL,
                "messages": conversation,
                "stream": False,

                "options": {
                    "temperature": 0.7,
                    "num_ctx": 4096
                }
            },

            timeout=180
        )

        response.raise_for_status()

        answer = response.json()["message"]["content"].strip()

        messages.append({
            "role": "assistant",
            "content": answer
        })

        return answer

    except requests.exceptions.Timeout:

        return "My local AI model is taking too long to respond."

    except Exception as error:

        print("[OLLAMA ERROR]", repr(error))

        return "I am having trouble connecting to my local AI model."


# ============================================================
# 17. MAIN AURA LOOP
# ============================================================

def main():

    print("\n" + "=" * 50)
    print("          AURA PERSONAL ASSISTANT")
    print("=" * 50)

    speak(
        "Hello Shashank. "
        "AURA is online. "
        "Your personal assistant is ready."
    )

    while True:

        # Listen to the user's voice.
        user_text = listen()

        if not user_text:
            continue

        command = normalize_command(user_text)

        # ----------------------------------------------------
        # EXIT COMMANDS
        # ----------------------------------------------------

        if command in [
            "exit",
            "quit",
            "stop aura",
            "shutdown aura",
            "goodbye"
        ]:

            speak(
                "Goodbye Shashank. "
                "AURA is shutting down."
            )

            break

        # ----------------------------------------------------
        # FIRST: CHECK WINDOWS ACTIONS
        # ----------------------------------------------------

        action_result = handle_windows_command(user_text)

        if action_result is not None:

            speak(action_result)

            continue

        # ----------------------------------------------------
        # SECOND: NORMAL AI CONVERSATION
        # ----------------------------------------------------

        answer = ask_aura(user_text)

        speak(answer)


# ============================================================
# 18. START AURA
# ============================================================

if __name__ == "__main__":

    try:

        main()

    except KeyboardInterrupt:

        print("\n\n[AURA] Assistant stopped.")

    except Exception as error:

        print("\n[FATAL ERROR]", repr(error))
