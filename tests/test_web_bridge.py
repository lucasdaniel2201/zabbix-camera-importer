"""Testes da ponte web (app/web_bridge.py) com cliente Zabbix falso.

Cobrem o caminho que o E2E manual exercitou: login (ok/falha), opcoes,
carga de planilha, importacao com relatorios e configuracoes. Nenhuma
rede de verdade: ZabbixApiClient e substituido por um dublê em memoria.
"""

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from webview.util import parse_file_type  # noqa: E402

from app import web_bridge as bridge  # noqa: E402

HEADER = "Name,IP,Vendor,Model,MAC address,Unidade,Tag,Descricao"


class FakeClient:
    fail_login = False
    created: list[str] = []

    def __init__(self, base_url=None, username=None, password=None):
        self.base_url = base_url
        self.username = username
        self.password = password

    def login(self):
        if FakeClient.fail_login:
            raise RuntimeError("Login failure: Incorrect user name or password.")
        return {"username": self.username}

    def fetch_options(self):
        return {
            "groups": [("10", "CFTV - Matriz"), ("11", "CFTV - Filiais")],
            "proxies": [("20", "Proxy - Unidade SP")],
            "templates": [("30", "Template ICMP Ping")],
        }

    def existing_hosts(self, names):
        return {"CAM-DOCA-01"} & set(names)

    def create_host(self, params):
        FakeClient.created.append(params["host"])
        return {"hostids": ["900"]}

    def close(self):
        pass


class FakeSink:
    def __init__(self):
        self.events: list[tuple] = []
        self._lock = threading.Lock()

    def emit(self, kind, payload=None):
        with self._lock:
            self.events.append((kind, payload))

    def kinds(self):
        with self._lock:
            return [k for k, _ in self.events]

    def payload(self, kind):
        with self._lock:
            for k, p in self.events:
                if k == kind:
                    return p
        return None

    def wait_kind(self, kind, timeout=10.0):
        fim = time.time() + timeout
        while time.time() < fim:
            if kind in self.kinds():
                return self.payload(kind)
            time.sleep(0.05)
        return None


def write_csv(directory: Path, rows: list[str], name="cameras.csv") -> Path:
    path = directory / name
    path.write_text(HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


ROW_OK = "CAM-ENTRADA-PRINCIPAL,10.0.0.10,Hikvision,DS-2CD1,AA-BB-CC-00-00-01,AME-STP2,site:MATRIZ,Portao"
ROW_EXISTING = "CAM-DOCA-01,10.0.0.15,Intelbras,VIP-1,AA-BB-CC-00-00-06,CD-LOG,site:CD,Doca"
ROW_BAD_IP = "CAM-RUIM,abc,Hikvision,DS-2CD1,AA-BB-CC-00-00-09,AME-STP2,,Ruim"


class WebBridgeTestCase(unittest.TestCase):
    def setUp(self):
        FakeClient.created = []
        FakeClient.fail_login = False
        self.sink = FakeSink()
        self.session = bridge.WebSession(self.sink)  # type: ignore[arg-type]
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        patcher = mock.patch.object(bridge.core, "ZabbixApiClient", FakeClient)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def connect_ok(self):
        self.session.connect_async("http://zabbix.falso", "analista.teste", "segredo")
        self.assertIsNotNone(self.sink.wait_kind("session:connected"))
        self.assertIsNotNone(self.sink.wait_kind("options:ready"))


class TestLogin(WebBridgeTestCase):
    def test_connect_sucesso_emite_connected_e_opcoes(self):
        self.connect_ok()
        options = self.sink.payload("options:ready")
        self.assertEqual(options["groups"][0], ["10", "CFTV - Matriz"])
        state = self.sink.payload("session:state")
        self.assertTrue(state["connected"])
        self.assertEqual(state["username"], "analista.teste")

    def test_connect_falha_emite_login_error(self):
        FakeClient.fail_login = True
        self.session.connect_async("http://zabbix.falso", "analista", "errada")
        payload = self.sink.wait_kind("login:error")
        self.assertIsNotNone(payload)
        self.assertTrue(str(payload).startswith("Falha na conexão:"))

    def test_logout_emite_disconnected(self):
        self.connect_ok()
        self.session.logout()
        self.assertIn("session:disconnected", self.sink.kinds())


class TestPlanilhaEImportacao(WebBridgeTestCase):
    def test_load_sheet_com_erro(self):
        path = write_csv(self.dir, [ROW_OK, ROW_BAD_IP])
        self.session.load_sheet(str(path))
        payload = self.sink.payload("sheet:loaded")
        self.assertIsNotNone(payload)
        self.assertEqual(len(payload["rows"]), 2)
        self.assertTrue(payload["hasErrors"])
        self.assertIn("COM ERRO", payload["summary"])
        self.assertEqual(payload["rows"][1]["kind"], "danger")
        self.assertEqual(payload["rows"][1]["line"], 3)

    def test_import_fluxo_completo(self):
        self.connect_ok()
        path = write_csv(self.dir, [ROW_OK, ROW_EXISTING])
        self.session.load_sheet(str(path))
        reports = self.dir / "reports"
        reports.mkdir()
        with mock.patch.object(bridge, "report_dir_path", lambda: reports):
            self.session.import_async(
                {"groups": ["10"], "templates": ["30"], "proxy": "", "prefix": "", "suffix": ""}
            )
            finished = self.sink.wait_kind("import:finished", timeout=15)
        self.assertIsNotNone(finished)
        self.assertEqual(FakeClient.created, ["CAM-ENTRADA-PRINCIPAL"])
        results = {r["line"]: r for r in finished["results"]}
        self.assertEqual(results[2]["kind"], "success")
        self.assertEqual(results[3]["kind"], "warning")
        self.assertEqual(finished["summary"]["created"], 1)
        self.assertEqual(finished["summary"]["exists"], 1)
        self.assertTrue(list(reports.glob("*.log")))
        self.assertTrue(list(reports.glob("*.json")))
        self.assertTrue(list(reports.glob("*.csv")))
        self.assertIn("import:progress", self.sink.kinds())
        self.assertIn("dialog:info", self.sink.kinds())


class TestConfiguracoes(WebBridgeTestCase):
    def test_initial_state(self):
        state = self.session.initial_state()
        self.assertEqual(state["serverUrl"], bridge.DEFAULT_URL)
        self.assertEqual(state["port"], bridge.DEFAULT_PORT)
        self.assertIn(state["theme"], ("dark", "light"))

    def test_save_settings_emite_e_anuncia(self):
        result = self.session.save_settings("https://outro.zabbix.local/", "10052")
        self.assertEqual(result["port"], "10052")
        self.assertIn("server:changed", self.sink.kinds())
        toasts = [p["message"] for k, p in self.sink.events if k == "toast"]
        self.assertIn("Conexão salva.", toasts)


class _FakeNativeControl:
    """Simula o Form WinForms do pywebview: so executa via Invoke."""

    def __init__(self):
        self.inside_invoke = False
        self.invoke_calls = 0

    def Invoke(self, delegate):  # noqa: N802 - espelho da API .NET
        self.invoke_calls += 1
        self.inside_invoke = True
        try:
            delegate.DynamicInvoke()
        finally:
            self.inside_invoke = False


class _FakeDialogWindow:
    """Janela cujo dialogo nativo exige a thread de UI (como o WinForms)."""

    def __init__(self, result):
        self.native = _FakeNativeControl()
        self._result = result
        self.calls = []

    def create_file_dialog(self, dialog_type, **kwargs):
        if not self.native.inside_invoke:
            raise RuntimeError("ShowDialog fora da thread de UI")
        for f in kwargs.get("file_types", ()):
            parse_file_type(f)  # formato exigido pelo pywebview real
        self.calls.append((dialog_type, kwargs))
        return self._result


class TestDialogosNaThreadDeUI(WebBridgeTestCase):
    def test_pick_file_abre_dialogo_via_invoke(self):
        import clr  # noqa: F401 - inicializa o pythonnet (System.Func/Type)

        window = _FakeDialogWindow(("/fake/cameras.csv",))
        api = bridge.Api(self.session, self.sink)
        api.window = window  # type: ignore[assignment]
        loaded: list[str] = []
        self.session.load_sheet = lambda p: loaded.append(p)  # type: ignore[method-assign]
        result = api.pick_file()
        self.assertEqual(result, {"ok": True})
        self.assertEqual(window.native.invoke_calls, 1)
        fim = time.time() + 2
        while time.time() < fim and not loaded:
            time.sleep(0.05)
        self.assertEqual(loaded, ["/fake/cameras.csv"])

    def test_download_template_abre_dialogo_via_invoke_e_salva(self):
        import clr  # noqa: F401 - inicializa o pythonnet (System.Func/Type)

        destino = self.dir / "modelo_cameras.xlsx"
        window = _FakeDialogWindow((str(destino),))
        self.session.download_template(window)  # type: ignore[arg-type]
        self.assertEqual(window.native.invoke_calls, 1)
        self.assertTrue(destino.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
