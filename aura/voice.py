"""Optional local speech interface; models are loaded only when voice mode starts."""

import multiprocessing
import re
import time


def _speak(text, voice_id):
    import pyttsx3

    engine = pyttsx3.init()
    try:
        engine.setProperty("rate", 175)
        if voice_id:
            engine.setProperty("voice", voice_id)
        engine.say(text)
        engine.runAndWait()
    finally:
        engine.stop()


class VoiceInterface:
    def __init__(self, config):
        try:
            import numpy
            import sounddevice
            from faster_whisper import WhisperModel
        except ImportError as error:
            raise RuntimeError(
                'Install voice extras: python -m pip install -e ".[voice]"'
            ) from error
        self.config, self.np, self.sd = config, numpy, sounddevice
        try:
            self.model = WhisperModel(
                config.whisper_model,
                device="cpu",
                compute_type="int8",
                local_files_only=not config.allow_model_download,
            )
        except Exception as error:
            raise RuntimeError(
                f"Could not load Whisper model {config.whisper_model!r}. "
                "Check its local cache, or explicitly enable allow_model_download in your config."
            ) from error
        self.active_until = 0.0

    def listen(self, wake_word=False):
        sample_rate = 16000
        try:
            audio = self.sd.rec(
                int(self.config.record_seconds * sample_rate),
                samplerate=sample_rate,
                channels=1,
                dtype="float32",
                device=self.config.microphone,
            )
            self.sd.wait()
        finally:
            self.sd.stop()
        if float(self.np.max(self.np.abs(audio))) < 0.005:
            return None
        segments, _ = self.model.transcribe(
            audio.flatten(), beam_size=1, vad_filter=True, language=self.config.language
        )
        text = " ".join(segment.text.strip() for segment in segments).strip()
        return self.accept_transcript(text, wake_word)

    def activate_follow_up(self):
        self.active_until = time.monotonic() + 30

    def accept_transcript(self, text, wake_word=False):
        if not text:
            return None
        if wake_word:
            match = re.match(r"^(?:hey\s+)?aura\b[\s,:.!]*", text, flags=re.IGNORECASE)
            if match:
                self.activate_follow_up()
                return text[match.end() :].strip() or "Hello"
            if time.monotonic() > self.active_until:
                return None
            self.activate_follow_up()
        return text

    def speak(self, text):
        # A separate process lets Ctrl+C interrupt a SAPI voice without hanging the main loop.
        process = multiprocessing.get_context("spawn").Process(
            target=_speak, args=(text, self.config.voice_id)
        )
        process.start()
        try:
            while process.is_alive():
                process.join(timeout=0.1)
        finally:
            if process.is_alive():
                process.terminate()
            process.join()
        if process.exitcode != 0:
            raise RuntimeError("Speech output failed. Check the configured system voice.")


def microphones():
    try:
        import sounddevice
    except ImportError as error:
        raise RuntimeError("Install voice extras to list microphones.") from error
    return str(sounddevice.query_devices())
