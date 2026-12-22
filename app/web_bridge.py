"""Ponte entre o frontend web (pywebview) e o nucleo Python.

Substitui o SessionWorker do Qt (mesma sessao unica com um ZabbixApiClient,
mesma thread dedicada para rede) por threading + fila de eventos:

- JS -> Python: metodos de `Api`, expostos como `window.pywebview.api.*`.
- Python -> JS: `EventSink.emit(kind, payload)`, que chama
  `window.App.emit(kind, payload)` via evaluate_js. Eventos emitidos antes
  de o JS avisar `api.ready()` ficam enfileirados e sao descarregados na
  abertura (licao do spike da Etapa 0: evaluate_js pre-load quebra).

Nenhum import de PySide6 aqui: este modulo e o coracao da Etapa 4 e o
substituo do par main_window/session na Etapa 6.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import webview  # noqa: E402

import zabbix_importer as core  # noqa: E402
from app import preferences  # noqa: E402
from app.paths import output_dir, resource_path  # noqa: E402
from app.spreadsheet import (  # noqa: E402
    parse_tags,
    read_file,
    template_columns,
    write_example_template,
)

# Espelhos de main_window.py (Qt) ate o corte definitivo da Etapa 6.
DEFAULT_URL = "https://howbe.clouditservice.com.br"
DEFAULT_PORT = core.DEFAULT_PORT
APP_VERSION = "1.7.1"
SLOW_HINT_MS = 6000


def report_dir_path() -> Path:
    """Pasta de relatorios (ao lado do .exe quando empacotado)."""
    return output_dir("reports")


def _create_file_dialog(window, dialog_type: int, **kwargs):
    """Abre o dialogo nativo na thread de UI do pywebview (WinForms).

    No backend WinForms, `create_file_dialog` chama `ShowDialog(owner)` na
    thread chamadora. As chamadas JS chegam por threads do js_api (fora da
    thread de UI/STA), e ai o dialogo nao abre - falha silenciosa: o
    pywebview engole a excecao e devolve None. Marshalar via `Invoke` do
    controle nativo executa o dialogo na thread de UI, como o proprio
    pywebview faz para as demais operacoes de janela. Sem `Invoke`
    (testes/outras plataformas), chama direto.
    """
    native = getattr(window, "native", None)
    invoke = getattr(native, "Invoke", None) if native is not None else None
    if invoke is None:
        return window.create_file_dialog(dialog_type, **kwargs)
    import clr  # noqa: F401 - inicializa o pythonnet (System.Func/Type)
    from System import Func, Type

    box: list = []

    def _call() -> None:
        box.append(window.create_file_dialog(dialog_type, **kwargs))

    invoke(Func[Type](_call))
    return box[0] if box else None


class EventSink:
    """Fila Python -> JS com handshake de prontidao e respostas de dialogos."""

    def __init__(self) -> None:
        self._window = None
        self._ready = False
        self._pending: list[tuple[str, object]] = []
        self._lock = threading.Lock()
        self._dialog_results: dict[int, threading.Event] = {}
        self._dialog_values: dict[int, bool] = {}
        self._next_dialog_id = 1

    def set_window(self, window) -> None:
        with self._lock:
            self._window = window

    def set_ready(self) -> None:
        """Chamado por api.ready(): libera a fila na ordem emitida."""
        with self._lock:
            self._ready = True
            pending, self._pending = self._pending, []
        for kind, payload in pending:
            self._send(kind, payload)

    def emit(self, kind: str, payload: object = None) -> None:
        with self._lock:
            ready = self._ready and self._window is not None
            if not ready:
                self._pending.append((kind, payload))
        if ready:
            self._send(kind, payload)

    def _send(self, kind: str, payload: object) -> None:
        window = self._window
        if window is None:
            return
        script = (
            "window.App && window.App.emit("
            + json.dumps(kind, ensure_ascii=False)
            + ", "
            + json.dumps(payload, ensure_ascii=False)
            + ")"
        )
        try:
            window.evaluate_js(script)
        except Exception:
            with self._lock:
                self._pending.append((kind, payload))

    def confirm(self, title: str, message: str, confirm_text: str = "OK",
                cancel_text: str = "Cancelar") -> bool:
        """Modal sincrono para a thread worker: espera o clique no JS."""
        with self._lock:
            dialog_id = self._next_dialog_id
            self._next_dialog_id += 1
            done = threading.Event()
            self._dialog_results[dialog_id] = done
        self.emit("dialog:confirm", {
            "id": dialog_id,
            "title": title,
            "message": message,
            "confirmText": confirm_text,
            "cancelText": cancel_text,
        })
        done.wait()
        with self._lock:
            return self._dialog_values.pop(dialog_id, False)

    def resolve_dialog(self, dialog_id: int, value: bool) -> None:
        with self._lock:
            done = self._dialog_results.pop(dialog_id, None)
            self._dialog_values[dialog_id] = bool(value)
        if done is not None:
            done.set()


def _status_for_row(row) -> tuple[str, str]:
    """Mesma classificacao visual de MainWindow._status_for_row (Qt)."""
    if row.issues:
        return ("ERRO: " + " | ".join(row.issues), "danger")
    if row.warnings:
        return ("aviso: " + " | ".join(row.warnings), "warning")
    return ("OK", "success")


class WebSession:
    """Dono da sessao Zabbix e da planilha, fora da thread de UI.

    Cada operacao de rede roda na propria thread filha; um lock serializa
    login/refresh/import para o token nunca ser usado por duas operacoes
    ao mesmo tempo (o SessionWorker do Qt fazia isso com uma QThread so).
    """

    def __init__(self, sink: EventSink) -> None:
        self._sink = sink
        self._client: core.ZabbixApiClient | None = None
        self._url = DEFAULT_URL
        self._port = DEFAULT_PORT
        self._username = ""
        self._sheet = None
        self._proxy_names: dict[str, str] = {}
        self._proxy_id = core.DEFAULT_PROXY_ID
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self.importing = False

    # ------------------------------------------------------------- eventos
    def _emit(self, kind: str, payload: object = None) -> None:
        self._sink.emit(kind, payload)

    def toast(self, message: str, kind: str = "info",
              duration_ms: int | None = None) -> None:
        self._emit("toast", {
            "message": message, "kind": kind, "durationMs": duration_ms,
        })

    def _state_payload(self) -> dict:
        return {
            "connected": self._client is not None,
            "username": self._username,
            "serverUrl": self._url,
            "port": self._port,
            "proxyId": self._proxy_id,
            "proxyName": self._proxy_names.get(self._proxy_id, "") if self._proxy_id else "",
            "version": "?",
        }

    def _emit_state(self) -> None:
        self._emit("session:state", self._state_payload())

    def initial_state(self) -> dict:
        return {
            "serverUrl": self._url,
            "port": self._port,
            "theme": preferences.theme_mode(),
            "version": APP_VERSION,
        }

    def set_theme(self, mode: str) -> str:
        theme = mode if mode in preferences.VALID_THEMES else preferences.theme_mode()
        preferences.set_theme_mode(theme)
        return theme

    def save_settings(self, url: str, port: str) -> dict:
        new_url = (url or "").strip() or DEFAULT_URL
        changed = new_url != self._url
        self._url = new_url
        self._port = str(port or DEFAULT_PORT)
        self._emit("server:changed", {"url": self._url, "port": self._port})
        self._emit_state()
        if changed:
            self.toast("URL do Zabbix atualizada.", "info")
        self.toast("Conexão salva.", "success")
        return {"url": self._url, "port": self._port}

    def set_options(self, options: dict) -> None:
        """JS avisa a selecao atual (o proxy alimenta o Ambiente)."""
        if not isinstance(options, dict):
            return
        proxy_id = str(options.get("proxy") or "")
        if proxy_id != self._proxy_id:
            self._proxy_id = proxy_id
            self._emit_state()

    # --------------------------------------------------------------- login
    def connect_async(self, url: str, username: str, password: str) -> None:
        threading.Thread(
            target=self._connect, args=(url, username, password), daemon=True
        ).start()

    def _connect(self, url: str, username: str, password: str) -> None:
        with self._lock:
            self._emit("login:loading", {"url": url})
            try:
                client = core.ZabbixApiClient(
                    base_url=url, username=username, password=password
                )
                client.login()
            except Exception as exc:
                self._emit("login:error", f"Falha na conexão: {exc}")
                self.toast(f"Falha na conexão: {exc}", "error")
                return
            self._client = client
            self._url = url.rstrip("/")
            self._username = username
            self._cancel.clear()
            self._emit("session:connected", {"username": username})
            self._emit_state()
            self.toast(f"Conectado ao Zabbix como {username}.", "success")
            self._refresh()

    def refresh_async(self) -> None:
        threading.Thread(target=self._refresh_guarded, daemon=True).start()

    def _refresh_guarded(self) -> None:
        with self._lock:
            self._refresh()

    def _refresh(self) -> None:
        client = self._client
        if client is None:
            self._emit("options:error", "Não há sessão conectada.")
            return
        try:
            opts = client.fetch_options()
        except Exception as exc:
            message = f"Falha ao buscar as listas do servidor: {exc}"
            self._emit("options:error", message)
            self.toast(message, "error")
            return
        self._proxy_names = {pid: name for pid, name in opts["proxies"]}
        self._emit("options:ready", {
            "groups": [[str(i), str(n)] for i, n in opts["groups"]],
            "proxies": [[str(i), str(n)] for i, n in opts["proxies"]],
            "templates": [[str(i), str(n)] for i, n in opts["templates"]],
        })
        self._emit_state()

    def logout(self) -> None:
        with self._lock:
            if self._client is not None:
                try:
                    self._client.close()
                except Exception:
                    pass
            self._client = None
            self._username = ""
            self._proxy_names = {}
            self._proxy_id = core.DEFAULT_PROXY_ID
            self._cancel.clear()
        self._emit("session:disconnected", {})
        self._emit_state()
        self.toast("Sessão encerrada.", "info")

    def begin_shutdown(self) -> None:
        """Fechamento da janela: cancela a importacao e fecha a sessao."""
        self._cancel.set()
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass

    # ------------------------------------------------------------- planilha
    def load_sheet(self, path_str: str) -> None:
        path = Path(path_str)
        try:
            sheet = read_file(path)
        except Exception as exc:
            self._sheet = None
            self._emit("sheet:error", {"message": f"Planilha inválida: {exc}"})
            self.toast(f"Planilha inválida: {exc}", "error")
            return
        self._sheet = sheet
        valid = len(sheet.valid_rows)
        errors = len(sheet.rows_with_errors)
        ignored = sheet.skipped_empty + sheet.skipped_trocas
        rows = []
        for row in sheet.rows:
            status_text, kind = _status_for_row(row)
            rows.append({
                "line": row.row_number,
                "original": row.name_original,
                "normalized": row.name_normalized,
                "ip": row.cells.get("IP", ""),
                "mac": row.cells.get("MAC address", ""),
                "vendor": row.cells.get("Vendor", ""),
                "model": row.cells.get("Model", ""),
                "tag": row.cells.get("Tag", ""),
                "description": row.cells.get("Description", ""),
                "unit": row.cells.get("Unidade", ""),
                "status": status_text,
                "kind": kind,
            })
        if errors:
            summary = (
                f"Linhas válidas: {valid} | COM ERRO: {errors} | ignoradas: {ignored}. "
                "Corrija os erros na planilha e carregue novamente."
            )
            self.toast(
                f"{path.name}: {valid} linhas válidas, mas {errors} com erro - "
                "corrija e carregue novamente.",
                "error",
            )
        else:
            summary = (
                f"Linhas válidas: {valid} | ignoradas: {ignored} | total a importar: {valid}"
            )
            self.toast(
                f"{path.name}: {valid} câmeras prontas para importar "
                f"({ignored} ignoradas).",
                "success",
            )
        if sheet.file_warnings:
            self.toast("; ".join(sheet.file_warnings), "warning")
        self._emit("sheet:loaded", {
            "rows": rows,
            "columnsFound": list(sheet.columns_found),
            "fileLabel": f"Arquivo: {path.name} ({len(sheet.rows)} linhas)",
            "summary": summary,
            "valid": valid,
            "hasErrors": errors > 0,
        })
        self._emit("dashboard:sheet", {"ready": valid, "errors": errors})

    # ------------------------------------------------------------ importacao
    def import_async(self, options: dict) -> None:
        threading.Thread(target=self._import, args=(options,), daemon=True).start()

    def _build_options(self, raw: dict) -> core.ImportOptions:
        if not isinstance(raw, dict):
            raw = {}
        proxy_id = str(raw.get("proxy") or core.DEFAULT_PROXY_ID)
        if proxy_id:
            self._proxy_id = proxy_id
        return core.ImportOptions(
            url=self._url,
            port=self._port,
            host_prefix=str(raw.get("prefix") or ""),
            host_suffix=str(raw.get("suffix") or ""),
            visible_name_prefix=str(raw.get("prefix") or ""),
            visible_name_suffix=str(raw.get("suffix") or ""),
            group_ids=[str(v) for v in raw.get("groups") or []] or list(core.DEFAULT_GROUP_IDS),
            template_ids=[str(v) for v in raw.get("templates") or []] or list(core.DEFAULT_TEMPLATE_IDS),
            proxy_id=proxy_id,
            proxy_name=self._proxy_names.get(proxy_id, "") if proxy_id else "",
        )

    def _import(self, raw_options: dict) -> None:
        with self._lock:
            client = self._client
            sheet = self._sheet
            if client is None:
                self._emit("import:error", {"message": "Sessão desconectada. Conecte novamente."})
                self.toast("Sessão desconectada. Conecte novamente.", "error")
                return
            if sheet is None or not sheet.valid_rows:
                self._emit("import:error", {"message": "Nenhuma planilha carregada."})
                return
            options = self._build_options(raw_options)
            rows = list(sheet.valid_rows)
            self.importing = True
            self._cancel.clear()
            try:
                self._run_import(client, rows, options)
            finally:
                self.importing = False

    def _run_import(self, client, rows, options: core.ImportOptions) -> None:
        self._emit("import:started", {"total": len(rows)})
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        try:
            report_dir = report_dir_path()
        except Exception as exc:
            self._emit("import:error", {"message": f"Falha ao criar a pasta de relatórios: {exc}"})
            self.toast(f"Falha na importação: {exc}", "error")
            self._emit("import:finished", {"results": [], "summary": {}})
            return
        log_path = report_dir / f"{core.REPORT_PREFIX}{timestamp}.log"
        json_report_path = report_dir / f"{core.REPORT_PREFIX}{timestamp}.json"
        csv_report_path = report_dir / f"{core.REPORT_PREFIX}{timestamp}.csv"
        lines: list[str] = []

        def emit_log(message: str) -> None:
            lines.append(message)

        all_host_names = [
            core.host_names(row.name_normalized, options)[0] for row in rows
        ]
        existing: set[str] = set()
        if all_host_names:
            try:
                existing = client.existing_hosts(all_host_names)
                if existing:
                    emit_log(f"Hosts ja existentes detectados: {len(existing)}")
            except Exception as exc:
                emit_log(f"Aviso: falha ao verificar hosts existentes: {exc}")
        emit_log(f"=== Importacao iniciada em {timestamp} ===")
        emit_log(f"Registros validos: {len(rows)}")
        emit_log(f"URL: {options.url or self._url}")

        results: list[dict] = []
        created = exists = errors = 0
        canceled = False
        total = len(rows)
        for index, row in enumerate(rows, start=1):
            if self._cancel.is_set():
                canceled = True
                emit_log("Execucao cancelada pelo usuario.")
                break
            record = core.CameraRecord(
                csv_index=row.row_number,
                name=row.name_normalized,
                vendor=row.cells.get("Vendor", ""),
                model=row.cells.get("Model", ""),
                firmware=row.cells.get("Firmware", ""),
                ip=row.cells.get("IP", ""),
                mac_address=row.cells.get("MAC address", ""),
                description=row.cells.get("Description", ""),
                tags=parse_tags(row.cells.get("Tag", "")),
            )
            technical, visible = core.host_names(row.name_normalized, options)
            if technical in existing:
                status, message = "exists", "Host ja existe"
                emit_log(f"Ja existia | {technical}")
            else:
                try:
                    host_params = core.build_host_params(
                        record=record,
                        technical_name=technical,
                        visible_name=visible,
                        options=options,
                    )
                    result = client.create_host(host_params)
                    status, message = core.parse_api_result(result)
                except Exception as exc:
                    status, message = core.classify_api_error(exc)
            results.append({
                "csv_index": row.row_number,
                "host": technical,
                "visible_name": visible,
                "ip": row.cells.get("IP", ""),
                "status": status,
                "message": message,
                "vendor": row.cells.get("Vendor", ""),
                "model": row.cells.get("Model", ""),
            })
            if status == "created":
                created += 1
                emit_log(f"Criado | {technical}")
            elif status == "exists":
                exists += 1
                emit_log(f"Ja existia | {technical} | {message}")
            else:
                errors += 1
                emit_log(f"Falhou | {technical} | {message}")
            self._emit("import:progress", {
                "index": index, "total": total, "host": technical, "status": status,
            })

        summary = {
            "timestamp": timestamp,
            "url": options.url or self._url,
            "proxy_id": options.proxy_id,
            "proxy_name": options.proxy_name,
            "csv": "planilha (app)",
            "offset": 0,
            "processed": len(results),
            "created": created,
            "exists": exists,
            "errors": errors,
            "canceled": canceled,
            "log_path": str(log_path.resolve()),
            "json_report_path": str(json_report_path.resolve()),
            "csv_report_path": str(csv_report_path.resolve()),
        }
        try:
            with log_path.open("w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
            core.write_json_report(json_report_path, summary, results)
            core.write_csv_report(csv_report_path, results)
            emit_log("=== Execucao finalizada ===")
        except Exception as exc:
            self._emit("import:error", {"message": f"Falha ao salvar relatórios: {exc}"})
            self.toast(f"Falha na importação: {exc}", "error")
            self._emit("import:finished", {"results": [], "summary": summary})
            return

        estado = "cancelada" if canceled else "finalizada"
        self.toast(
            f"Importação {estado}: {created} criados, {exists} existentes, "
            f"{errors} erros em {len(results)} processados.",
            "success" if not errors else "warning",
            duration_ms=9000,
        )
        self._emit("dialog:info", {
            "title": "Importação concluída",
            "message": (
                f"Execução {estado}.\n\n"
                f"Processados: {len(results)}\nCriados: {created}\n"
                f"Já existiam: {exists}\nErros: {errors}\n\n"
                f"Relatórios salvos em:\n{summary['log_path']}"
            ),
        })
        by_line = {r["csv_index"]: r for r in results}
        js_results = []
        for row in rows:
            result = by_line.get(row.row_number)
            if result is None:
                continue
            if result["status"] == "created":
                text, kind = "OK — criado", "success"
            elif result["status"] == "exists":
                text, kind = "Já existia", "warning"
            else:
                text, kind = _status_for_row(row)
            js_results.append({"line": row.row_number, "statusText": text, "kind": kind})
        self._emit("import:finished", {"results": js_results, "summary": summary})
        self._emit_state()

    def cancel_import(self) -> None:
        self._cancel.set()
        self.toast("Cancelando após o registro atual...", "info")

    # ----------------------------------------------------------------- arquivos
    def download_template(self, window) -> None:
        if window is None:
            return
        selected = _create_file_dialog(
            window,
            webview.SAVE_DIALOG,
            save_filename="modelo_cameras.xlsx",
            directory=str(Path.home()),
            file_types=("Excel (*.xlsx)",),
        )
        if not selected:
            return
        path = Path(selected[0] if isinstance(selected, (list, tuple)) else selected)
        try:
            write_example_template(path)
        except Exception as exc:
            self.toast(f"Não foi possível salvar o modelo: {exc}", "error")
            return
        self.toast(
            f"Modelo salvo com {len(template_columns())} colunas. "
            "Preencha uma linha por câmera, mantendo o cabeçalho.",
            "success",
        )

    def open_reports_folder(self) -> None:
        try:
            os.startfile(str(report_dir_path()))  # noqa: S606 - Windows
        except Exception as exc:
            self.toast(f"Não foi possível abrir a pasta de relatórios: {exc}", "error")


class Api:
    """Superficie JS: window.pywebview.api.* (Etapa 4).

    Metodos de rede apenas disparam a thread e retornam na hora; o
    resultado chega pelo EventSink (session:connected, sheet:loaded...).
    """

    def __init__(self, session: WebSession, sink: EventSink) -> None:
        self.session = session
        self.sink = sink
        self.window = None

    def ready(self) -> dict:
        self.sink.set_window(self.window)
        self.sink.set_ready()
        return self.session.initial_state()

    def initial_state(self) -> dict:
        return self.session.initial_state()

    def login(self, url: str, username: str, password: str) -> dict:
        self.session.connect_async(url or DEFAULT_URL, username, password)
        return {"started": True}

    def refresh_options(self) -> dict:
        self.session.refresh_async()
        return {"started": True}

    def logout(self) -> dict:
        self.session.logout()
        return {"ok": True}

    def save_settings(self, url: str, port: str) -> dict:
        return self.session.save_settings(url, port)

    def set_theme(self, mode: str) -> dict:
        return {"theme": self.session.set_theme(mode)}

    def set_options(self, options: dict) -> dict:
        self.session.set_options(options)
        return {"ok": True}

    def pick_file(self) -> dict:
        if self.window is None:
            return {"ok": False}
        selected = _create_file_dialog(
            self.window,
            webview.OPEN_DIALOG,
            directory=str(Path.home()),
            file_types=(
                "Planilhas (*.xlsx;*.csv)",
                "Excel (*.xlsx)",
                "CSV (*.csv)",
            ),
        )
        if not selected:
            return {"ok": False}
        path = selected[0] if isinstance(selected, (list, tuple)) else selected
        threading.Thread(target=self.session.load_sheet, args=(str(path),), daemon=True).start()
        return {"ok": True}

    def download_template(self) -> dict:
        threading.Thread(
            target=self.session.download_template, args=(self.window,), daemon=True
        ).start()
        return {"started": True}

    def import_rows(self, options: dict) -> dict:
        self.session.import_async(options if isinstance(options, dict) else {})
        return {"started": True}

    def cancel_import(self) -> dict:
        self.session.cancel_import()
        return {"ok": True}

    def open_reports_folder(self) -> dict:
        self.session.open_reports_folder()
        return {"ok": True}

    def dialog_result(self, dialog_id: int, value: bool) -> dict:
        self.sink.resolve_dialog(int(dialog_id), bool(value))
        return {"ok": True}


def web_root() -> Path:
    """Raiz servida pelo HTTP local (projeto ou _MEIPASS do .exe)."""
    return resource_path()
