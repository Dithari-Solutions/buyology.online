"""Serves the Buyology landing site.

Page files live next to this script. The articles, the SEO tags, robots.txt and the sitemap come from
buyology-landing-backend. If that service is down, visitors still get every page, with the tags and text
that are written in the files, and search engines get a sitemap of these files.

Settings (environment variables):
  PORT         port to listen on                        (default 9080)
  CONTENT_URL  address of buyology-landing-backend      (default http://127.0.0.1:4005)
  SITE_URL     public address of this site              (default https://buyology.online)
"""

import json
import os
import re
import time
from functools import partial
from html import escape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, unquote, urlsplit
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("PORT", "9080"))
CONTENT_URL = os.environ.get("CONTENT_URL", "http://127.0.0.1:4005").rstrip("/")
SITE_URL = os.environ.get("SITE_URL", "https://buyology.online").rstrip("/")

FRESH_SECONDS = 30       # how long an answer is used before asking again
KEEP_SECONDS = 24 * 3600  # how long an old answer is used while the service is down
RETRY_SECONDS = 10       # how long to leave the service alone after it failed
TIMEOUT_SECONDS = 3
MAX_CACHED = 1000

MAIN_CONTENT = re.compile(r"<!-- content:start -->.*?<!-- content:end -->", re.S)
NOINDEX = re.compile(r"<meta\b[^>]*\bname=\"robots\"[^>]*\bnoindex\b", re.I)


class ContentService:
    """Asks buyology-landing-backend and remembers its answers."""

    def __init__(self):
        self.cache = {}
        self.lock = Lock()
        self.down_until = 0

    def get(self, path, skip_cache=False):
        """Returns (status, content type, body), or None when there is no answer at all."""
        now = time.monotonic()
        with self.lock:
            saved_at, answer = self.cache.get(path, (None, None))
            is_fresh = answer and now - saved_at < FRESH_SECONDS
            if (is_fresh and not skip_cache) or now < self.down_until:
                return answer if answer and now - saved_at < KEEP_SECONDS else None
        try:
            answer = self.fetch(path)
        except (URLError, OSError) as error:
            print(f"Content service not available: {error}", flush=True)
            with self.lock:
                self.down_until = now + RETRY_SECONDS
            return answer if answer and now - saved_at < KEEP_SECONDS else None
        with self.lock:
            if len(self.cache) >= MAX_CACHED:
                self.cache.clear()
            self.cache[path] = (now, answer)
        return answer

    @staticmethod
    def fetch(path):
        try:
            with urlopen(CONTENT_URL + path, timeout=TIMEOUT_SECONDS) as response:
                return response.status, response.headers["Content-Type"], response.read()
        except HTTPError as error:
            if error.code >= 500:
                raise
            return error.code, error.headers["Content-Type"], error.read()

    def page(self, path, skip_cache):
        answer = self.get(f"/public/page?path={quote(path)}", skip_cache)
        return json.loads(answer[2]) if answer and answer[0] == 200 else None


content = ContentService()


def without_tag(head, key):
    """Removes the tag that a new one is about to replace."""
    if key == "title":
        return re.sub(r"\s*<title>.*?</title>", "", head, flags=re.S | re.I)
    if key == "canonical":
        return re.sub(r"\s*<link\b[^>]*\brel=\"canonical\"[^>]*>", "", head, flags=re.I)
    return re.sub(rf"\s*<meta\b[^>]*\b(?:name|property)=\"{re.escape(key)}\"[^>]*>", "", head, flags=re.I)


def fill_page(html, page):
    """Puts the tags and text from the dashboard into a page."""
    start = html.index("</head>")
    head, rest = html[:start].rstrip(), html[start:]
    for tag in page["tags"]:
        head = without_tag(head, tag["key"])
    head += "".join(f"\n    {tag['html']}" for tag in page["tags"]) + "\n"
    if "main" in page:
        rest = MAIN_CONTENT.sub(lambda _: page["main"], rest, count=1)
    return head + rest


def page_path(path):
    """/about.html, /about/ and /about are all the same page."""
    path = re.sub(r"(/index)?\.html$", "", path).rstrip("/")
    return "/" if path in ("", "/index") else path


def site_pages():
    """Every page that has a file here, and whether its code hides it from search engines."""
    files = ROOT.glob("[!.]*.html")
    return {page_path("/" + file.name): bool(NOINDEX.search(file.read_text(encoding="utf-8"))) for file in files}


def own_robots_txt():
    return f"User-agent: *\nDisallow:\n\nSitemap: {SITE_URL}/sitemap.xml\n"


def own_sitemap(pages):
    urls = "".join(f"<url><loc>{escape(SITE_URL + quote(path))}</loc></url>\n" for path, hidden in pages if not hidden)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n')


class SiteHandler(SimpleHTTPRequestHandler):

    def do_GET(self):
        self.answer()

    def do_HEAD(self):
        self.answer()

    def answer(self):
        url = urlsplit(self.path)
        path = unquote(url.path)

        if path == "/robots.txt":
            return self.send_robots_txt()
        if path == "/sitemap.xml":
            return self.send_sitemap()
        if path.startswith("/media/"):
            return self.send_picture(path)

        path = page_path(path)
        if path == "/blog" and "post" in parse_qs(url.query):
            return self.redirect("/blog/" + quote(parse_qs(url.query)["post"][0], safe=""))
        is_article = re.fullmatch(r"/blog/[^/]+", path)
        file = ROOT / ("blog.html" if is_article else "index.html" if path == "/" else path.lstrip("/") + ".html")
        if file.parent == ROOT and file.is_file():
            return self.send_page(path, file, bool(is_article))

        if self.command == "HEAD":
            return super().do_HEAD()
        return super().do_GET()

    def wants_newest(self):
        """A browser's hard refresh and the SEO check ask for the newest version."""
        return "no-cache" in self.headers.get("Cache-Control", "")

    def send_page(self, path, file, is_article):
        page = content.page(path, self.wants_newest())
        html = file.read_text(encoding="utf-8")
        if page is None:
            # Without the service, an article address only has the "try again" text to show.
            return self.send_body(503 if is_article else 200, "text/html; charset=utf-8", html.encode())
        if page["status"] == 301:
            return self.redirect(page["redirect"])
        self.send_body(page["status"], "text/html; charset=utf-8", fill_page(html, page).encode())

    def send_robots_txt(self):
        answer = content.get("/public/robots.txt", self.wants_newest())
        if answer is None or answer[0] != 200:
            return self.send_body(200, "text/plain; charset=utf-8", own_robots_txt().encode())
        self.send_answer(answer)

    def send_sitemap(self):
        pages = sorted(site_pages().items())
        names = quote(",".join(path for path, _ in pages))
        hidden_names = quote(",".join(path for path, hidden in pages if hidden))
        answer = content.get(f"/public/sitemap.xml?pages={names}&hidden={hidden_names}", self.wants_newest())
        if answer is None or answer[0] != 200:
            return self.send_body(200, "application/xml; charset=utf-8", own_sitemap(pages).encode())
        self.send_answer(answer)

    def send_picture(self, path):
        """Pictures are not remembered here: they are large, and Cloudflare and browsers keep them."""
        if not re.fullmatch(r"/media/[a-z0-9-]+\.webp", path):
            return self.send_error(404)
        try:
            self.send_answer(content.fetch(path), immutable=True)
        except (URLError, OSError):
            self.send_error(503)

    def send_answer(self, answer, immutable=False):
        status, content_type, body = answer
        if status != 200:
            return self.send_error(status)
        self.send_body(200, content_type, body, immutable)

    def send_body(self, status, content_type, body, immutable=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=31536000, immutable" if immutable else "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def redirect(self, location):
        self.send_response(301)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), partial(SiteHandler, directory=str(ROOT)))
    print(f"Buyology Website running on port {PORT}", flush=True)
    server.serve_forever()
