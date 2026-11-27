"""Public web reading with bounded responses and preserved source URLs."""

import ipaddress
import re
import socket
import ssl
import webbrowser
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from aura.models import Tool

WEBSITES = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "chatgpt": "https://chatgpt.com",
}


def public_url(url):
    if not isinstance(url, str) or len(url) > 2048:
        raise ValueError("A URL of at most 2048 characters is required.")
    parts = urlsplit(url)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username
        or parts.password
    ):
        raise PermissionError("Only public HTTP(S) URLs without credentials are allowed.")
    if parts.port not in (None, 80, 443):
        raise PermissionError("Only standard web ports are supported.")
    addresses = socket.getaddrinfo(
        parts.hostname,
        parts.port or (443 if parts.scheme == "https" else 80),
        type=socket.SOCK_STREAM,
    )
    if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
        raise PermissionError("Local, private and special-use network addresses are blocked.")
    return url


class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        public_url(new_url)
        return super().redirect_request(request, file_pointer, code, message, headers, new_url)


class PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden, self.parts, self.title_parts, self.in_title = 0, [], [], False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.hidden += 1
        if tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.hidden = max(0, self.hidden - 1)
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())
            if self.in_title:
                self.title_parts.append(data.strip())


class SearchResults(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results, self.current, self.label = [], None, []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = set(attributes.get("class", "").split())
        if tag == "a" and {"result__a", "result-link"} & classes:
            href = urljoin("https://duckduckgo.com", attributes.get("href", ""))
            parsed = urlsplit(href)
            href = parse_qs(parsed.query).get("uddg", [href])[0]
            target = urlsplit(href)
            if (
                target.scheme in ("http", "https")
                and target.hostname
                and not target.username
                and not target.password
            ):
                self.current, self.label = href, []

    def handle_data(self, data):
        if self.current:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.current:
            self.results.append(
                {"url": self.current, "title": " ".join("".join(self.label).split())}
            )
            self.current, self.label = None, []


class BrowserAgent:
    @staticmethod
    def tls_context():
        try:
            import truststore
        except ImportError:
            return ssl.create_default_context()
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

    def open(self, url):
        url = public_url(WEBSITES.get(url.lower(), url))
        if not webbrowser.open_new_tab(url):
            raise RuntimeError("The browser did not accept the request.")
        return {"message": f"Browser accepted navigation to {url}.", "url": url}

    def search(self, query):
        if not query.strip() or len(query) > 1000:
            raise ValueError("Search query must be 1-1000 characters.")
        return self.open("https://www.google.com/search?" + urlencode({"q": query}))

    def fetch(self, url):
        public_url(url)
        request = Request(
            url, headers={"User-Agent": "AURA/0.1 (+local personal research assistant)"}
        )
        try:
            with build_opener(SafeRedirect(), HTTPSHandler(context=self.tls_context())).open(
                request, timeout=20
            ) as response:
                media_type = response.headers.get_content_type()
                if media_type not in (
                    "text/html",
                    "text/plain",
                    "application/xhtml+xml",
                    "application/rss+xml",
                    "application/xml",
                    "text/xml",
                ):
                    raise ValueError("Only HTML and plain text are supported in this generation.")
                raw = response.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise ValueError("Web response exceeds the 2 MB limit.")
                encoding, final_url = (
                    response.headers.get_content_charset() or "utf-8",
                    response.geturl(),
                )
        except HTTPError as error:
            raise RuntimeError(f"Website returned HTTP {error.code}.") from error
        except URLError as error:
            raise ConnectionError(f"Could not read the website: {error.reason}") from error
        return raw.decode(encoding, errors="replace"), media_type, final_url

    def read(self, url):
        text, media_type, final_url = self.fetch(url)
        title = final_url
        if media_type != "text/plain":
            parser = PageText()
            parser.feed(text)
            text, title = "\n".join(parser.parts), " ".join(parser.title_parts) or final_url
        text = text[:12000]
        return {
            "message": f"Read {title}\nSource: {final_url}\n{text}",
            "text": text,
            "url": final_url,
            "title": title,
        }

    def search_sources(self, query, limit=5):
        if not query.strip() or len(query) > 1000 or type(limit) is not int or not 1 <= limit <= 5:
            raise ValueError("Use a query of 1-1000 characters and a result limit of 1-5.")
        url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query})
        terms = {word.casefold() for word in re.findall(r"\w+", query) if len(word) > 2}

        def relevant(result):
            words = set(re.findall(r"\w+", (result["title"] + " " + result["url"]).casefold()))
            return not terms or bool(terms & words)

        provider, errors, found = "DuckDuckGo HTML", [], []
        try:
            page, _, _ = self.fetch(url)
            parser = SearchResults()
            parser.feed(page)
            found = [result for result in parser.results if relevant(result)]
        except (OSError, ValueError, RuntimeError) as error:
            errors.append(str(error))
        if not found:
            provider = "Bing RSS"
            url = "https://www.bing.com/search?" + urlencode({"q": query, "format": "rss"})
            try:
                page, _, _ = self.fetch(url)
                root = ET.fromstring(page)
                for item in root.findall(".//item"):
                    link, title = item.findtext("link", ""), item.findtext("title", "")
                    parsed = urlsplit(link)
                    if (
                        parsed.scheme in ("http", "https")
                        and parsed.hostname
                        and not parsed.username
                        and not parsed.password
                    ):
                        candidate = {"url": link, "title": title}
                        if relevant(candidate):
                            found.append(candidate)
            except (OSError, ValueError, RuntimeError, ET.ParseError) as error:
                errors.append(str(error))
        unique, seen = [], set()
        for result in found:
            if result["url"] not in seen:
                unique.append(result)
                seen.add(result["url"])
            if len(unique) >= limit:
                break
        if not unique:
            raise RuntimeError(
                "Search returned no relevant readable results or a provider challenge. "
                "Supply source URLs directly." + (" " + "; ".join(errors) if errors else "")
            )
        return {
            "message": "\n".join(f"{item['title']}: {item['url']}" for item in unique),
            "results": unique,
            "urls": [item["url"] for item in unique],
            "query": query,
            "provider": provider,
            "search_url": url,
        }

    def collect(self, urls):
        if not 1 <= len(urls) <= 5 or any(not isinstance(url, str) for url in urls):
            raise ValueError("Provide 1-5 explicit source URLs.")
        sources, errors = [], []
        for url in urls:
            try:
                source = self.read(url)
                sources.append({key: source[key] for key in ("url", "title", "text")})
            except (OSError, ValueError, RuntimeError) as error:
                errors.append({"url": url, "error": str(error)})
        if not sources:
            raise RuntimeError(
                "No sources could be read: " + "; ".join(item["error"] for item in errors)
            )
        return {
            "message": f"Read {len(sources)} source(s); {len(errors)} source(s) failed.",
            "sources": sources,
            "errors": errors,
        }

    def tools(self):
        return [
            Tool(
                "browser.open",
                "Open a named website or public URL.",
                {"url": str},
                self.open,
                confirm=True,
            ),
            Tool(
                "browser.search",
                "Open a Google search; does not extract results.",
                {"query": str},
                self.search,
                confirm=True,
            ),
            Tool(
                "browser.read",
                "Read public HTML/plain text and retain the source URL.",
                {"url": str},
                self.read,
                confirm=True,
                retryable=True,
            ),
            Tool(
                "research.collect",
                "Read 1-5 explicit source URLs; report unreadable sources.",
                {"urls": list},
                self.collect,
                confirm=True,
            ),
            Tool(
                "research.search",
                "Discover source URLs using DuckDuckGo HTML/Bing RSS; results need verification.",
                {"query": str, "limit": int},
                self.search_sources,
                optional=frozenset({"limit"}),
                confirm=True,
                retryable=True,
            ),
        ]
