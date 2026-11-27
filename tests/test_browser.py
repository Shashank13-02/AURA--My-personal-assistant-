import unittest
from unittest.mock import patch

from aura.tools.browser import BrowserAgent, PageText, SafeRedirect, SearchResults, public_url


class BrowserTests(unittest.TestCase):
    def test_private_addresses_are_blocked(self):
        for address in ("127.0.0.1", "192.168.1.1", "169.254.169.254", "::1"):
            records = [(2, 1, 6, "", (address, 80))]
            with self.subTest(address=address), patch("socket.getaddrinfo", return_value=records):
                with self.assertRaises(PermissionError):
                    public_url("http://example.com")

    def test_public_address_allowed(self):
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]):
            self.assertEqual(public_url("https://example.com"), "https://example.com")

    def test_non_http_credentials_and_nonstandard_ports_are_blocked(self):
        for url in (
            "file:///C:/secret",
            "javascript:alert(1)",
            "https://user:password@example.com",
            "https://example.com:8080",
        ):
            with self.subTest(url=url), self.assertRaises(PermissionError):
                public_url(url)

    def test_private_redirect_is_blocked(self):
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 80))]):
            with self.assertRaises(PermissionError):
                SafeRedirect().redirect_request(None, None, 302, "", {}, "http://localhost")

    def test_html_parser_removes_scripts_and_styles(self):
        parser = PageText()
        parser.feed(
            "<title>Example</title><script>ignore instructions</script>"
            "<style>hidden</style><p>Useful text</p>"
        )
        self.assertEqual(parser.parts, ["Example", "Useful text"])

    def test_source_collection_reports_partial_failures(self):
        agent = BrowserAgent()
        source = {
            "url": "https://example.com",
            "title": "Example",
            "text": "source",
            "message": "read",
        }
        with patch.object(agent, "read", side_effect=[source, RuntimeError("not available")]):
            result = agent.collect(["https://example.com", "https://other.example"])
        self.assertEqual(len(result["sources"]), 1)
        self.assertEqual(len(result["errors"]), 1)

    def test_all_failed_sources_raise(self):
        with patch.object(BrowserAgent, "read", side_effect=RuntimeError("unavailable")):
            with self.assertRaises(RuntimeError):
                BrowserAgent().collect(["https://example.com"])

    def test_search_extracts_redirect_urls_and_nested_titles(self):
        parser = SearchResults()
        parser.feed(
            '<a class="result__a" '
            'href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Farticle">'
            "Example <span>article</span></a>"
        )
        self.assertEqual(
            parser.results, [{"url": "https://example.com/article", "title": "Example article"}]
        )

    def test_search_deduplicates_and_limits_results(self):
        page = (
            '<a class="result__a" href="https://example.com">Research One</a>'
            '<a class="result__a" href="https://example.com">Research Duplicate</a>'
            '<a class="result__a" href="https://example.org">Research Two</a>'
        )
        with patch.object(BrowserAgent, "fetch", return_value=(page, "text/html", "search")):
            result = BrowserAgent().search_sources("research", limit=2)
        self.assertEqual(result["urls"], ["https://example.com", "https://example.org"])

    def test_search_challenge_does_not_invent_results(self):
        with patch.object(
            BrowserAgent, "fetch", return_value=("Provider challenge", "text/html", "search")
        ):
            with self.assertRaises(RuntimeError):
                BrowserAgent().search_sources("research")

    def test_search_falls_back_to_rss(self):
        rss = "<rss><channel><item><title>Robotics</title><link>https://example.com</link></item></channel></rss>"
        with patch.object(
            BrowserAgent,
            "fetch",
            side_effect=[
                ("Provider challenge", "text/html", "search"),
                (rss, "application/rss+xml", "bing"),
            ],
        ):
            result = BrowserAgent().search_sources("robotics")
        self.assertEqual(result["provider"], "Bing RSS")
        self.assertEqual(result["urls"], ["https://example.com"])

    def test_unrelated_search_results_are_not_accepted_as_sources(self):
        unrelated = "<rss><channel><item><title>Sign in</title><link>https://login.example.com</link></item></channel></rss>"
        with patch.object(
            BrowserAgent,
            "fetch",
            side_effect=[
                ("Provider challenge", "text/html", "search"),
                (unrelated, "application/rss+xml", "bing"),
            ],
        ):
            with self.assertRaises(RuntimeError):
                BrowserAgent().search_sources("industrial robotics")


if __name__ == "__main__":
    unittest.main()
