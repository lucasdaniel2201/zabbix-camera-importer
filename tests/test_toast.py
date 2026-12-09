"""Testes das notificacoes web ( Etapa 5 da migracao pywebview).

O widget Qt de app/toast.py sai no corte; o contrato que sobrevive e o do
frontend (app/web/app.js, app/web/app.css) mais o payload que a ponte
Python emite. Estes testes travam esse contrato sem abrir janela.
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.web_bridge import EventSink, WebSession  # noqa: E402

JS = (ROOT / "app" / "web" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "app" / "web" / "app.css").read_text(encoding="utf-8")


def _duration_ms(kind: str) -> int:
    match = re.search(rf"{kind}:\s*(\d+)", JS.split("TOAST_DEFAULT_MS")[1].split("}")[0])
    assert match, kind
    return int(match.group(1))


class FakeSink:
    """Registra eventos na mesma forma do EventSink real."""

    def __init__(self):
        self.events: list[tuple] = []

    def emit(self, kind, payload=None):
        self.events.append((kind, payload))


class TestToastWeb(unittest.TestCase):
    def test_duracao_por_gravidade(self):
        self.assertGreater(_duration_ms("error"), _duration_ms("info"))
        self.assertGreater(_duration_ms("warning"), _duration_ms("success"))

    def test_tipos_tem_icone(self):
        icons = re.search(r"TOAST_ICONS = \{([^}]+)\}", JS).group(1)
        for kind in ("success", "warning", "error", "info"):
            with self.subTest(kind=kind):
                self.assertRegex(icons, rf'{kind}:\s*"[^"]+"')

    def test_tipos_tem_cor_no_css(self):
        for kind in ("success", "warning", "error", "info"):
            with self.subTest(kind=kind):
                self.assertIn(f'.toast[data-kind="{kind}"]', CSS)

    def test_limite_de_itens_visiveis(self):
        match = re.search(r"children\.length > (\d+)", JS)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "5")

    def test_payload_da_ponte(self):
        sink = FakeSink()
        session = WebSession(sink)  # type: ignore[arg-type]
        session.toast("Mensagem", "error")
        self.assertEqual(
            sink.events,
            [("toast", {"message": "Mensagem", "kind": "error", "durationMs": None})],
        )

    def test_event_sink_enfileira_antes_do_ready(self):
        scripts: list[str] = []

        class FakeWindow:
            def evaluate_js(self, script):
                scripts.append(script)

        sink = EventSink()
        sink.set_window(FakeWindow())
        sink.emit("antes", {"n": 1})
        self.assertEqual(scripts, [])
        sink.set_ready()
        self.assertEqual(len(scripts), 1)
        self.assertIn('"antes"', scripts[0])
        sink.emit("depois", {"n": 2})
        self.assertEqual(len(scripts), 2)
        self.assertIn('"depois"', scripts[1])

    def test_event_sink_confirm_resolve(self):
        scripts: list[str] = []

        class FakeWindow:
            def evaluate_js(self, script):
                scripts.append(script)

        sink = EventSink()
        sink.set_window(FakeWindow())
        sink.set_ready()
        resultado: list[bool] = []
        import threading

        thread = threading.Thread(
            target=lambda: resultado.append(sink.confirm("T", "M")), daemon=True
        )
        thread.start()
        # Espera o dialog:confirm sair pela fila.
        for _ in range(100):
            if any("dialog:confirm" in s for s in scripts):
                break
            thread.join(timeout=0.05)
        self.assertTrue(any("dialog:confirm" in s for s in scripts))
        sink.resolve_dialog(1, True)
        thread.join(timeout=5)
        self.assertEqual(resultado, [True])


if __name__ == "__main__":
    unittest.main(verbosity=2)
