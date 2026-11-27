import unittest
from unittest.mock import patch

from aura.tools.windows import WindowAgent


class WindowTests(unittest.TestCase):
    def test_ambiguous_title_is_rejected(self):
        windows = {
            "windows": [{"id": 1, "title": "Project — Chrome"}, {"id": 2, "title": "Mail — Chrome"}]
        }
        with patch.object(WindowAgent, "list_windows", return_value=windows):
            with self.assertRaises(ValueError):
                WindowAgent().match("Chrome")

    def test_exact_title_takes_precedence(self):
        windows = {"windows": [{"id": 1, "title": "Chrome"}, {"id": 2, "title": "Mail — Chrome"}]}
        with patch.object(WindowAgent, "list_windows", return_value=windows):
            self.assertEqual(WindowAgent().match("Chrome")["id"], 1)

    def test_arrangement_side_validated_before_device_access(self):
        with self.assertRaises(ValueError):
            WindowAgent().arrange("Chrome", "up")
