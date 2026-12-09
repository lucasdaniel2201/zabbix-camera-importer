"""Pre-visualiza a casca web (app/web/) numa janela pywebview local.

Uso (com o pywebview instalado na venv do spike):

    .\\.spike-env\\Scripts\\python tools/preview_web.py

Serve a raiz do projeto num HTTP local efêmero para que os caminhos
relativos (../assets/...) resolvam igual ao app empacotado. Ferramenta de
desenvolvimento temporária da migração — NÃO é o entrypoint do app.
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


class Api:
    """Stub de demonstracao (Etapas 2-3): respostas demo, nenhuma rede."""

    def ready(self) -> dict:
        return {
            "serverUrl": "https://howbe.clouditservice.com.br",
            "port": "10051",
            "theme": "dark",
            "version": "1.6.0",
        }

    def set_theme(self, mode: str) -> dict:
        return {"theme": mode}

    def set_options(self, options: dict) -> dict:
        return {"ok": True}

    def login(self, url: str, username: str, password: str) -> dict:
        print(f"[preview] login demo url={url} user={username!r}")
        return {"demo": True}

    def save_settings(self, url: str, port: str) -> dict:
        print(f"[preview] save_settings demo url={url} port={port}")
        return {"demo": True}


def main() -> int:
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    porta = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{porta}/app/web/index.html"
    try:
        webview.create_window(
            "Importador de Câmeras - Zabbix (prévia web)",
            url=url,
            js_api=Api(),
            width=1240,
            height=880,
            min_size=(960, 600),
        )
        webview.start(debug=True)
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
