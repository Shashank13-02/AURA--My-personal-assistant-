"""Opt-in, read-only integration check for public research discovery and page extraction."""

import json

from aura.tools.browser import BrowserAgent


def main():
    agent = BrowserAgent()
    source = agent.read("https://example.com")
    if not source["text"].strip() or not source["url"].startswith("https://example.com"):
        raise AssertionError("Source text or provenance is missing.")
    print(f"Public source extraction verified: {source['title']} ({source['url']}).", flush=True)
    found = agent.search_sources("industrial robotics manufacturers", limit=2)
    print(json.dumps({key: found[key] for key in ("provider", "results")}, indent=2), flush=True)


if __name__ == "__main__":
    main()
