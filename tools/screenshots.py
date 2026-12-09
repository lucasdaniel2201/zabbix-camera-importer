"""Utilitario de desenvolvimento: gera screenshots do app web sem clique manual.

Roda a interface pywebview (app/web_main via web_bridge) com servidor
ficticio, reproduz os estados das telas via eventos do App e captura a
janela com PrintWindow (funciona mesmo com outra janela por cima).
Saida: docs/screenshots/{login,planilha,importacao}.png.

Uso: python tools/screenshots.py   (requer pywebview instalado)
"""

from __future__ import annotations

import functools
import os
import subprocess
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import webview  # noqa: E402

from app.web_bridge import Api, EventSink, WebSession, web_root  # noqa: E402

FICTITIOUS_URL = "https://zabbix.exemplo.local"
WINDOW_TITLE = "Importador Zabbix (screenshots)"
OUT_DIR = ROOT / "docs" / "screenshots"


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        pass


def capture_png(window_title: str, out_path: Path) -> None:
    """Captura a janela pelo titulo via PrintWindow (PowerShell/.NET)."""
    script = r"""
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class PW {
  [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref POINT p);
  [DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr v);
}
"@
# Sem isto o PowerShell e virtualizado (125%): as retangulos voltam logicos
# e o bitmap fisico sai cortado na direita.
[PW]::SetProcessDpiAwarenessContext([IntPtr](-4)) | Out-Null
Add-Type -AssemblyName System.Drawing
$p = Get-Process | Where-Object { $_.MainWindowTitle -eq $env:SCREENSHOT_TITLE } | Select-Object -First 1
if (-not $p) { throw "janela nao encontrada: $env:SCREENSHOT_TITLE" }
$wr = New-Object PW+RECT; [PW]::GetWindowRect($p.MainWindowHandle, [ref]$wr) | Out-Null
$cr = New-Object PW+RECT; [PW]::GetClientRect($p.MainWindowHandle, [ref]$cr) | Out-Null
$pt = New-Object PW+POINT; [PW]::ClientToScreen($p.MainWindowHandle, [ref]$pt) | Out-Null
$ww = $wr.Right - $wr.Left; $wh = $wr.Bottom - $wr.Top
$src = New-Object System.Drawing.Bitmap $ww, $wh
$g = [System.Drawing.Graphics]::FromImage($src)
$hdc = $g.GetHdc(); [PW]::PrintWindow($p.MainWindowHandle, $hdc, 2) | Out-Null
$g.ReleaseHdc($hdc); $g.Dispose()
$ox = $pt.X - $wr.Left; $oy = $pt.Y - $wr.Top
$cw = $cr.Right - $cr.Left; $ch = $cr.Bottom - $cr.Top
$tw = [int]$env:SCREENSHOT_W; $th = [int]$env:SCREENSHOT_H
$dst = New-Object System.Drawing.Bitmap $tw, $th
$g2 = [System.Drawing.Graphics]::FromImage($dst)
$g2.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$g2.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
$g2.DrawImage($src, (New-Object System.Drawing.Rectangle 0, 0, $tw, $th), (New-Object System.Drawing.Rectangle $ox, $oy, $cw, $ch), [System.Drawing.GraphicsUnit]::Pixel)
$g2.Dispose(); $src.Dispose()
$dst.Save($env:SCREENSHOT_PATH, [System.Drawing.Imaging.ImageFormat]::Png)
$dst.Dispose()
"""
    env = dict(os.environ)
    env["SCREENSHOT_TITLE"] = window_title
    env["SCREENSHOT_PATH"] = str(out_path)
    env["SCREENSHOT_W"] = "1440"
    env["SCREENSHOT_H"] = "900"
    # Via -File (nao -Command): here-string multilinha pela linha de comando
    # faz o PowerShell esperar continuacao e travar.
    script_path = out_path.parent / "_capture_window.ps1"
    script_path.write_text(script, encoding="utf-8")
    try:
        subprocess.run(
            ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(script_path)],
            env=env, check=True, capture_output=True, text=True, timeout=60,
        )
    finally:
        script_path.unlink(missing_ok=True)
    print(f"Gerado: {out_path} ({out_path.stat().st_size // 1024} KB)", flush=True)


def rodar(window: webview.Window) -> None:
    def ev(script: str) -> None:
        window.evaluate_js(script)

    time.sleep(1.2)
    try:
        # pywebview dimensiona em pixels logicos (CSS): 1454x937 externos
        # dao ~1440x900 de cliente em qualquer escala de exibicao.
        window.resize(1454, 937)
        time.sleep(1.0)
        print("capturando login...", flush=True)
        capture_png(WINDOW_TITLE, OUT_DIR / "login.png")
        print("login capturado", flush=True)

        ev(
            "window.App.emit('session:connected', {username: 'analista.exemplo'});"
            "window.App.emit('session:state', {connected: true, "
            "username: 'analista.exemplo', serverUrl: "
            + repr(FICTITIOUS_URL)
            + ", port: '10051', proxyName: '', version: '?'});"
            "document.querySelector('.nav-item[data-page=\"import\"]').click();"
        )
        time.sleep(0.8)
        print("capturando planilha...", flush=True)
        capture_png(WINDOW_TITLE, OUT_DIR / "planilha.png")
        print("planilha capturada", flush=True)

        ev(
            "window.App.toast('Importando 6 cameras...', 'info', 8000);"
            "window.App.emit('import:progress', "
            "{index: 3, total: 6, host: 'CAM-CORREDOR-FUNDO', status: 'creating'});"
            "var p = document.querySelector('section[data-page=\"import\"]');"
            "p.scrollTop = p.scrollHeight;"
        )
        time.sleep(0.5)
        ev(
            "var p2 = document.querySelector('section[data-page=\"import\"]');"
            "p2.scrollTop = p2.scrollHeight;"
        )
        time.sleep(0.5)
        print("capturando importacao...", flush=True)
        capture_png(WINDOW_TITLE, OUT_DIR / "importacao.png")
        print("importacao capturada", flush=True)
    except Exception as exc:  # noqa: BLE001
        print("ERRO screenshots:", repr(exc), flush=True)
    finally:
        window.destroy()


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    root = web_root()
    files = ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(_Quiet, directory=str(root))
    )
    threading.Thread(target=files.serve_forever, daemon=True).start()

    sink = EventSink()
    session = WebSession(sink)
    session._url = FICTITIOUS_URL
    api = Api(session, sink)
    window = webview.create_window(
        WINDOW_TITLE,
        url=f"http://127.0.0.1:{files.server_address[1]}/app/web/index.html",
        js_api=api,
        width=1440,
        height=900,
        x=0,
        y=0,
    )
    api.window = window
    sink.set_window(window)
    window.events.loaded += lambda: threading.Thread(
        target=rodar, args=(window,), daemon=True
    ).start()
    try:
        webview.start(debug=False)
    finally:
        session.begin_shutdown()
        files.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
