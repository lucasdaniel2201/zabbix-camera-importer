# -*- mode: python ; coding: utf-8 -*-
"""Build do executavel: pyinstaller ImportadorZabbix.spec

Gera um unico arquivo ImportadorZabbix.exe (sem console), com o icone da marca e
os assets embutidos (logo, icone e fonte Inter).
"""

from pathlib import Path

ROOT = Path(SPECPATH)

# Modulos grandes que o app nao usa - cortam bastante o tamanho do .exe.
# A interface e pywebview (WebView2 do Windows): sem Qt embutido, o .exe
# fica na casa de ~14 MB (medido na Etapa 5 da migracao).
#
# CUIDADO: nao excluir da stdlib o que as dependencias usam. Exemplos que ja
# quebraram o .exe: "email" (requests/urllib3) e "xml" (openpyxl le xlsx, que e
# um zip de XMLs).
EXCLUDES = [
    "tkinter",
    "numpy",
    "scipy",
    "matplotlib",
    "pandas",
]

a = Analysis(
    ["run_app.py"],
    pathex=[str(ROOT)],
    binaries=[],
    # Assets embutidos: o codigo os procura em app/assets via app/paths.py.
    # app/web e o frontend servido pelo pywebview local (app.web_main).
    datas=[
        (str(ROOT / "app" / "assets"), "app/assets"),
        (str(ROOT / "app" / "web"), "app/web"),
    ],
    hiddenimports=[
        # Modulo da raiz importado pelo app (garantia explicita).
        "zabbix_importer",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ImportadorZabbix",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # UPX desligado: compressao costuma disparar falso positivo de antivirus,
    # o que atrapalharia a distribuicao interna.
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "app" / "assets" / "app_icon.ico"),
    version=str(ROOT / "version_info.txt"),
)
