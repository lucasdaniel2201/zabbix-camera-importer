"""Casca da aplicacao: barra lateral, cabecalho e as paginas internas.

A janela principal conhece a sessao com o Zabbix; a casca conhece apenas
navegacao. Trocar de pagina nao recria nada: as paginas vivem no
`QStackedWidget` e mantem estado (filtro de busca, tabela preenchida).
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from app import theme as theme_mod
from app.ui.components import ScrollPage
from app.ui.motion import fade_in
from app.ui.nav import PageHeader, Sidebar

DASHBOARD, IMPORT_PAGE, SETTINGS_PAGE = 0, 1, 2

NAV_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("dashboard", "Visão geral", "Ambiente, próximas ações e resumo da planilha"),
    ("import", "Importação", "Planilha, revisão linha a linha e envio com relatório"),
    ("settings", "Configurações", "Conexão, aparência e sessão"),
)

PAGE_META: tuple[tuple[str, str], ...] = (
    ("Visão geral", "ZABBIX / AMBIENTE"),
    ("Importação de câmeras", "ZABBIX / IMPORTAÇÃO"),
    ("Configurações", "ZABBIX / CONFIGURAÇÕES"),
)


class Shell(QWidget):
    """Layout mestre do app depois do login."""

    refresh_clicked = Signal()
    theme_clicked = Signal()
    user_clicked = Signal()
    logout_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AppRoot")

        self.sidebar = Sidebar(list(NAV_ITEMS))
        self.header = PageHeader()
        self.stack = QStackedWidget()
        self.stack.setObjectName("PageArea")

        self.dashboard = ScrollPage()
        self.import_page = ScrollPage()
        self.settings_page = ScrollPage(max_width=980)
        for pagina in (self.dashboard, self.import_page, self.settings_page):
            pagina.setObjectName("PageArea")
            self.stack.addWidget(pagina)

        direita = QWidget()
        direita.setObjectName("AppRoot")
        coluna = QVBoxLayout(direita)
        coluna.setContentsMargins(0, 0, 0, 0)
        coluna.setSpacing(0)
        coluna.addWidget(self.header)
        coluna.addWidget(self.stack, stretch=1)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.sidebar)
        root.addWidget(direita, stretch=1)

        # navegacao
        self.sidebar.page_changed.connect(self.set_page)
        self.sidebar.logout_clicked.connect(self.logout_clicked.emit)

        # acoes globais do cabecalho
        self.header.refresh_clicked.connect(self.refresh_clicked.emit)
        self.header.theme_clicked.connect(self.theme_clicked.emit)
        self.header.user_clicked.connect(self.user_clicked.emit)

        self.set_connected(False)
        self.set_page(DASHBOARD, animate=False)
        # A casca e criada depois de o tema ser aplicado ao QApplication: os
        # widgets que desenham icones precisam ser avisados agora.
        theme_mod.apply_to(self)

    # ------------------------------------------------------------- navegacao
    def set_page(self, index: int, animate: bool = True) -> None:
        if not 0 <= index < self.stack.count():
            return
        self.stack.setCurrentIndex(index)
        self.sidebar.set_active(index)

        titulo, migalha = PAGE_META[index]
        legendas = {
            DASHBOARD: "Ambiente, próximas ações e resumo da planilha.",
            IMPORT_PAGE: "Planilha, revisão linha a linha e envio com relatório.",
            SETTINGS_PAGE: "Conexão, aparência e a sessão atual.",
        }
        self.header.set_page(titulo, legendas[index], migalha)
        if animate:
            fade_in(self.stack.currentWidget())

    def current_page(self) -> int:
        return self.stack.currentIndex()

    # ---------------------------------------------------------------- estado
    def set_connected(self, connected: bool, versao: str = "", tls: bool = True) -> None:
        if connected:
            self.header.badge.set_connected(versao or "?", tls)
            self.sidebar.set_connection(
                True,
                f"Conectado · Zabbix {versao or '?'}",
                "Sessão ativa nesta máquina",
            )
        else:
            self.header.badge.set_unknown()
            self.sidebar.set_connection(False, "Desconectado", "Entre para começar")

    def set_user(self, nome: str) -> None:
        self.header.avatar.set_username(nome)

    def set_ready(self, ready: bool) -> None:
        self.header.refresh_button.setEnabled(ready)

    def set_version(self, versao: str) -> None:
        self.sidebar.set_version(versao)
