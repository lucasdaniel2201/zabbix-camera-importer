"""Entrada do app web (pywebview): python -m app.web_main.

Serve a raiz do projeto (ou o _MEIPASS do .exe) num HTTP local efemero e
abre a janela com o frontend de app/web/. E o entrypoint da Etapa 4 da
migracao; `app/main.py` (Qt) so e trocado no corte da Etapa 6.
"""

from __future__ import annotations

import functools
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import webview  # noqa: E402

from app.web_bridge import Api, EventSink, WebSession, web_root  # noqa: E402

WINDOW_W, WINDOW_H = 1240, 880
MIN_W, MIN_H = 960, 600


class _QuietHandler(SimpleHTTPRequestHandler):
    """Silencia o log de requests: em producao nao ha console mesmo."""

    def log_message(self, format, *args):  # noqa: A002 - nome da stdlib
        pass


def _serve(root: Path) -> ThreadingHTTPServer:
    handler = functools.partial(_QuietHandler, directory=str(root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main() -> int:
    sink = EventSink()
    session = WebSession(sink)
    api = Api(session, sink)

    server = _serve(web_root())
    porta = server.server_address[1]
    url = f"http://127.0.0.1:{porta}/app/web/index.html"

    x = y = None
    screens = getattr(webview, "screens", None) or []
    if screens:
        scr = screens[0]
        x = max(0, (scr.width - WINDOW_W) // 2)
        y = max(0, (scr.height - WINDOW_H) // 2)

    window = webview.create_window(
        "Importador de Câmeras - Zabbix",
        url=url,
        js_api=api,
        width=WINDOW_W,
        height=WINDOW_H,
        min_size=(MIN_W, MIN_H),
        x=x,
        y=y,
    )
    api.window = window
    sink.set_window(window)
    window.events.closing += lambda: session.begin_shutdown()
    try:
        webview.start(debug=False)
    finally:
        session.begin_shutdown()
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
