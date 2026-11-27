import unittest
from unittest.mock import patch

from aura.config import Config
from aura.intelligence import Ollama


class ResearchDraftTests(unittest.TestCase):
    def setUp(self):
        self.model = Ollama(Config())
        self.sources = [{"url": "https://example.com", "title": "Example", "text": "Source text."}]

    def test_unknown_citation_is_rejected_before_saving(self):
        with patch.object(
            self.model, "chat", return_value="Claim [source](https://invented.example/article)"
        ):
            with self.assertRaises(ValueError):
                self.model.summarize("Topic", self.sources)

    def test_supplied_citation_is_retained(self):
        with patch.object(self.model, "chat", return_value="Claim [source](https://example.com)."):
            result = self.model.summarize("Topic", self.sources)
        self.assertIn("Retrieved sources", result["content"])
        self.assertEqual(result["sources"], ["https://example.com"])
