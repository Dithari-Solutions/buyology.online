
from functools import partial
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer


ROOT = Path(__file__).resolve().parent


class HtmlExtensionHandler(SimpleHTTPRequestHandler):

    def translate_path(self, path):
        translated = Path(super().translate_path(path))

        # Serve the exact file if it exists
        if translated.is_file():
            return str(translated)

        # Otherwise, try adding .html
        if not translated.suffix:
            html_file = translated.with_name(translated.name + ".html")

            if html_file.is_file():
                return str(html_file)

        return str(translated)


handler = partial(
    HtmlExtensionHandler,
    directory=str(ROOT)
)

server = ThreadingHTTPServer(
    ("127.0.0.1", 9080),
    handler
)

print("Buyology Website running on port 9080")

server.serve_forever()
