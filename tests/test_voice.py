import unittest
from unittest.mock import patch

from aura.voice import VoiceInterface


class ActivationTests(unittest.TestCase):
    def setUp(self):
        # Activation tests never load Whisper, speech drivers or a microphone.
        self.voice = VoiceInterface.__new__(VoiceInterface)
        self.voice.active_until = 0.0

    def test_background_transcript_is_ignored(self):
        with patch("aura.voice.time.monotonic", return_value=100):
            self.assertIsNone(self.voice.accept_transcript("Background conversation", True))

    def test_activation_strips_name_and_opens_follow_up_window(self):
        with patch("aura.voice.time.monotonic", return_value=100):
            self.assertEqual(
                self.voice.accept_transcript("Hey AURA, list tasks", True), "list tasks"
            )
            self.assertEqual(self.voice.active_until, 130)
        with patch("aura.voice.time.monotonic", return_value=110):
            self.assertEqual(self.voice.accept_transcript("daily briefing", True), "daily briefing")

    def test_expired_follow_up_requires_reactivation(self):
        self.voice.active_until = 120
        with patch("aura.voice.time.monotonic", return_value=130):
            self.assertIsNone(self.voice.accept_transcript("list files", True))

    def test_follow_up_reopens_after_a_long_response(self):
        with patch("aura.voice.time.monotonic", return_value=200):
            self.voice.activate_follow_up()
        with patch("aura.voice.time.monotonic", return_value=210):
            self.assertEqual(self.voice.accept_transcript("list files", True), "list files")

    def test_ungated_mode_preserves_the_transcript(self):
        self.assertEqual(self.voice.accept_transcript("नमस्ते AURA", False), "नमस्ते AURA")
