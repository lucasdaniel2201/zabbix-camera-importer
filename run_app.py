"""Ponto de entrada do executavel (usado pelo PyInstaller e pelo .bat).

Mantem a raiz do projeto no sys.path para que `app` seja importavel, tanto
rodando do codigo-fonte quanto empacotado. A interface e pywebview
(app.web_main) desde o corte da Etapa 6 da migracao.

Uso:
  python run_app.py      (equivalente a: python -m app.web_main)
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.web_main import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
