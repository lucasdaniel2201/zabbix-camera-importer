"""Janela principal do app de importacao de cameras para o Zabbix."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QStyleOptionComboBox,
    QStylePainter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import zabbix_importer as core  # noqa: E402
from app import preferences  # noqa: E402
from app import theme as theme_mod  # noqa: E402
from app.pages.loading_page import LoadingPage  # noqa: E402
from app.pages.login_page import LoginPage  # noqa: E402
from app.session import ImportOptions, SessionWorker  # noqa: E402
from app.shell import IMPORT_PAGE, SETTINGS_PAGE, Shell  # noqa: E402
from app.spreadsheet import (  # noqa: E402
    COLUMNS_BY_KEY,
    FIXED_COLUMNS,
    SheetResult,
    read_file,
    writable_optional_columns,
    write_example_template,
)
from app.toast import ToastManager  # noqa: E402
from app.ui import icons  # noqa: E402
from app.ui.components import (  # noqa: E402
    Badge,
    Banner,
    Card,
    Divider,
    IconButton,
    SearchField,
    SectionHeader,
    StatTile,
    Stepper,
    danger_button,
    ghost_button,
    muted,
    primary_button,
    secondary_button,
)
from app.ui.table import PillDelegate  # noqa: E402
from app.ui.tokens import GAP_LG, GAP_MD, GAP_SM  # noqa: E402

# Endereco do Zabbix deste ambiente. A API responde na raiz do dominio
# (apiinfo.version em https://<host>/api_jsonrpc.php); o subdiretorio /zabbix
# responde 404 aqui. O app acrescenta o api_jsonrpc.php sozinho.
DEFAULT_URL = "https://howbe.clouditservice.com.br"
# Indices das telas: login -> carregando -> casca com paginas.
LOGIN_PAGE, LOADING_PAGE, SHELL_PAGE = 0, 1, 2
TOAST_TOP_LOGIN = 16
TOAST_TOP_SHELL = 88
# Depois disso a tela de carregamento sugere que a rede pode estar ruim.
SLOW_HINT_MS = 6000
# Colunas fixas do preview; as demais entram conforme as colunas da planilha.
PREVIEW_BASE_COLUMNS = [
    "Linha",
    "Nome (original)",
    "Nome final no Zabbix",
    "IP",
    "MAC",
    "Fabricante",
    "Modelo",
]
PREVIEW_EXTRA_COLUMNS = [
    ("Tag", "Etiqueta"),
    ("Description", "Descrição"),
    ("Unidade", "Unidade"),
]
PREVIEW_STATUS_COLUMN = "Situacao"
TEMPLATE_FILENAME = "modelo_cameras.xlsx"
NO_PROXY = ("", "Sem proxy")
APP_VERSION = "1.6.0"


class ColumnsDialog(QDialog):
    """Escolha das colunas opcionais do modelo de planilha."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Colunas do modelo")
        self.setModal(True)
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        layout.addWidget(QLabel("Colunas fixas (sempre incluidas):"))
        fixed = QLabel(", ".join(COLUMNS_BY_KEY[key].label for key in FIXED_COLUMNS))
        fixed.setWordWrap(True)
        fixed.setProperty("muted", "true")
        layout.addWidget(fixed)

        hint = QLabel(
            "Escolha as colunas extras do modelo. Grupo de host, template e proxy sao "
            "definidos aqui na tela, na etapa de importacao (nao vao na planilha)."
        )
        hint.setWordWrap(True)
        hint.setProperty("muted", "true")
        layout.addWidget(hint)
        layout.addSpacing(4)

        self._boxes: dict[str, QCheckBox] = {}
        for spec in writable_optional_columns():
            box = QCheckBox(spec.label)
            box.setChecked(True)
            box.setToolTip(spec.hint)
            layout.addWidget(box)
            self._boxes[spec.key] = box

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        confirm = primary_button("Gerar modelo")
        confirm.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)

    def selected_columns(self) -> list[str]:
        return [key for key, box in self._boxes.items() if box.isChecked()]


class MultiSelectCombo(QComboBox):
    """QComboBox com itens marcaveis (checkbox) e selecao multipla.

    O texto exibido resume os itens marcados; o popup nao fecha ao marcar.
    """

    selectionChanged = Signal()

    def __init__(self, placeholder: str, parent=None) -> None:
        super().__init__(parent)
        self._placeholder = placeholder
        self._model = QStandardItemModel(self)
        self.setModel(self._model)
        self._model.itemChanged.connect(self.update)
        self._model.itemChanged.connect(lambda _item: self.selectionChanged.emit())
        self.setMaxVisibleItems(12)
        self.setMinimumWidth(240)
        self.view().viewport().installEventFilter(self)
        self.setCurrentIndex(-1)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        # Clique em qualquer parte da linha marca/desmarca o item e o popup
        # permanece aberto (o clique e consumido antes do comportamento padrao).
        if watched is self.view().viewport():
            if event.type() == QEvent.Type.MouseButtonPress:
                index = self.view().indexAt(event.pos())
                if index.isValid():
                    self._toggle(index.row())
                    event.accept()
                    return True
            elif event.type() == QEvent.Type.MouseButtonRelease:
                event.accept()
                return True
        return super().eventFilter(watched, event)

    def _toggle(self, row: int) -> None:
        item = self._model.item(row)
        new_state = (
            Qt.CheckState.Unchecked
            if item.checkState() == Qt.CheckState.Checked
            else Qt.CheckState.Checked
        )
        item.setCheckState(new_state)

    def _add_option(self, item_id: str, name: str) -> None:
        item = QStandardItem(name)
        item.setData(item_id, Qt.ItemDataRole.UserRole)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Unchecked)
        self._model.appendRow(item)

    def set_items(
        self,
        items: list[tuple[str, str]],
        preferred_ids: list[str],
        select_first_if_empty: bool = True,
    ) -> None:
        """Substitui as opcoes mantendo a selecao atual (ou marcando os preferidos)."""
        previously = self.selected_ids()
        self._model.clear()
        for item_id, name in items:
            self._add_option(item_id, name)

        wanted = previously or preferred_ids or []
        checked_any = False
        for item_id in wanted:
            row = self._row_of(item_id)
            if row is not None:
                self._model.item(row).setCheckState(Qt.CheckState.Checked)
                checked_any = True
        if not checked_any and self._model.rowCount() and select_first_if_empty:
            self._model.item(0).setCheckState(Qt.CheckState.Checked)
        self.update()

    def _row_of(self, item_id: str) -> int | None:
        for row in range(self._model.rowCount()):
            if str(self._model.item(row).data(Qt.ItemDataRole.UserRole)) == str(item_id):
                return row
        return None

    def selected_ids(self) -> list[str]:
        ids = []
        for row in range(self._model.rowCount()):
            item = self._model.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                ids.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return ids

    def _selected_names(self) -> list[str]:
        names = []
        for row in range(self._model.rowCount()):
            item = self._model.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                names.append(item.text())
        return names

    def reset(self) -> None:
        self._model.clear()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QStylePainter(self)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        names = self._selected_names()
        if not names:
            option.currentText = self._placeholder
        elif len(names) <= 2:
            option.currentText = "; ".join(names)
        else:
            option.currentText = "; ".join(names[:2]) + f" (+{len(names) - 2})"
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option)


class SettingsDialog(QDialog):
    """Configuracoes: URL do Zabbix, porta e encerramento de sessao."""

    def __init__(self, url: str, port: str, connected: bool, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Configuracoes")
        self.setModal(True)
        self.setMinimumWidth(380)
        self._logout_requested = False

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        form = QFormLayout()
        self.url_edit = QLineEdit(url)
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(int(port))
        form.addRow("URL do Zabbix:", self.url_edit)
        form.addRow("Porta da interface:", self.port_spin)
        layout.addLayout(form)

        note = QLabel("A URL e usada na proxima conexao. A porta e usada na criacao dos hosts.")
        note.setWordWrap(True)
        note.setProperty("muted", "true")
        layout.addWidget(note)

        buttons = QHBoxLayout()
        save_button = primary_button("Salvar")
        save_button.clicked.connect(self.accept)
        cancel_button = QPushButton("Cancelar")
        cancel_button.clicked.connect(self.reject)
        buttons.addStretch(1)
        buttons.addWidget(cancel_button)
        buttons.addWidget(save_button)
        layout.addLayout(buttons)

        if connected:
            def on_logout() -> None:
                self._logout_requested = True
                self.accept()

            logout_button = danger_button("Encerrar sessao")
            logout_button.clicked.connect(on_logout)
            layout.addWidget(logout_button)

    @property
    def url(self) -> str:
        return self.url_edit.text().strip()

    @property
    def port(self) -> str:
        return str(self.port_spin.value())

    @property
    def logout_requested(self) -> bool:
        return self._logout_requested


class DashboardActionRow(QWidget):
    """Uma acao com titulo, explicacao e botao."""

    def __init__(
        self,
        icon_name: str,
        title: str,
        text: str,
        button_text: str,
        primary: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GAP_MD)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(20, 20)
        row.addWidget(self.icon_label, alignment=Qt.AlignmentFlag.AlignTop)

        textos = QVBoxLayout()
        textos.setSpacing(1)
        titulo = QLabel(title)
        fonte = titulo.font()
        fonte.setBold(True)
        titulo.setFont(fonte)
        descricao = muted(text)
        textos.addWidget(titulo)
        textos.addWidget(descricao)
        row.addLayout(textos, stretch=1)

        self.button = primary_button(button_text) if primary else secondary_button(button_text)
        row.addWidget(self.button, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.apply_theme(theme_mod.palette())

    def apply_theme(self, palette) -> None:
        self.icon_label.setPixmap(icons.pixmap(self._icon_name, palette.accent, 20))


class MainWindow(QMainWindow):
    # Tamanho preferido. O efetivo e limitado a area util da tela em
    # `_fit_to_screen`: em notebook com escala de 150% o "1280x880" logico nao
    # cabe e a barra de titulo acabava acima do topo do desktop.
    PREFERRED_SIZE = (1280, 880)
    MIN_SIZE = (960, 600)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Importador de Cameras - Zabbix")
        self.setMinimumSize(*self.MIN_SIZE)
        self._fit_to_screen()

        self._sheet: SheetResult | None = None
        self._file_path: Path | None = None
        self._connected = False
        self._session_username = ""
        self._proxy_names: dict[str, str] = {}
        self._importing = False
        self._url = DEFAULT_URL
        self._port = core.DEFAULT_PORT
        self._theme_mode = preferences.theme_mode()
        self._status_kinds: list[str] = []

        self._slow_hint_timer = QTimer(self)
        self._slow_hint_timer.setSingleShot(True)
        self._slow_hint_timer.timeout.connect(self._show_slow_hint)

        self._build_ui()
        self._start_session_thread()

    def _fit_to_screen(self) -> None:
        """Abre do tamanho preferido, mas sempre cabendo na area util da tela."""
        tela = self.screen() or QGuiApplication.primaryScreen()
        if tela is None:
            self.resize(*self.PREFERRED_SIZE)
            return
        area = tela.availableGeometry()
        largura_pref, altura_pref = self.PREFERRED_SIZE
        largura_min, altura_min = self.MIN_SIZE
        disponivel_largura = max(1, area.width() - 40)
        disponivel_altura = max(1, area.height() - 80)
        self.setMinimumSize(
            min(largura_min, disponivel_largura), min(altura_min, disponivel_altura)
        )
        largura = min(largura_pref, disponivel_largura)
        altura = min(altura_pref, disponivel_altura)
        self.resize(largura, altura)
        self.move(
            area.x() + max(0, (area.width() - largura) // 2),
            area.y() + max(0, (area.height() - altura) // 2),
        )

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self._stack = QStackedWidget()
        self.setCentralWidget(self._stack)

        self._login_page = LoginPage()
        self._loading_page = LoadingPage()
        self._shell = Shell()
        self._stack.addWidget(self._login_page)
        self._stack.addWidget(self._loading_page)
        self._stack.addWidget(self._shell)

        # Superficie de compatibilidade: os testes e as ferramentas acessam
        # estes widgets pelos nomes historicos da janela.
        self.username_edit = self._login_page.username_edit
        self.password_edit = self._login_page.password_edit
        self.login_button = self._login_page.login_button
        self.login_error_label = self._login_page.login_error_label
        self.settings_button = self._login_page.settings_button

        self._toast = ToastManager(self)
        self._toast.set_top_offset(TOAST_TOP_LOGIN)

        self._build_dashboard_content()
        self._build_import_content()
        self._build_settings_content()

        self._login_page.set_server(self._url)
        self._loading_page.reset(self._url)
        self._shell.set_version(APP_VERSION)
        self._connect_ui()
        self._update_import_button()

    def _connect_ui(self) -> None:
        self._login_page.submit.connect(self._on_login_submitted)
        self._login_page.settings_requested.connect(self._open_settings)

        shell = self._shell
        shell.refresh_clicked.connect(self._on_refresh_clicked)
        shell.theme_clicked.connect(self._on_theme_clicked)
        shell.user_clicked.connect(lambda: shell.set_page(SETTINGS_PAGE))
        shell.logout_clicked.connect(self._on_logout_clicked)

        self.action_template_button.clicked.connect(self._on_download_template)
        self.action_import_button.clicked.connect(self._go_import_page)
        self.action_choose_button.clicked.connect(self._on_choose_file)
        self.action_report_button.clicked.connect(self._on_open_reports_folder)

        self.settings_save_button.clicked.connect(self._on_settings_save)
        self.settings_logout_button.clicked.connect(self._on_logout_clicked)
        self.settings_theme_group.buttonClicked.connect(self._on_theme_group)
        self._apply_theme_mode_to_buttons()

    # ------------------------------------------------------- conteudo: painel
    def _build_dashboard_content(self) -> None:
        body = self._shell.dashboard.body

        self.env_banner = Banner(
            "info",
            "Conecte-se ao Zabbix",
            "As ações desta página ficam disponíveis depois do login.",
        )
        body.addWidget(self.env_banner)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(GAP_MD)
        grid.setVerticalSpacing(GAP_MD)
        self.stats: dict[str, StatTile] = {}
        for indice, (chave, rotulo) in enumerate(
            (
                ("ready", "Câmeras prontas"),
                ("errors", "Com erro"),
                ("groups", "Grupos"),
                ("templates", "Templates"),
            )
        ):
            tile = StatTile(rotulo, "—")
            self.stats[chave] = tile
            grid.addWidget(tile, indice // 2, indice % 2)
        for coluna in range(2):
            grid.setColumnStretch(coluna, 1)
        body.addLayout(grid)

        acoes_card = Card()
        acoes_card.body.addWidget(
            SectionHeader(
                "Próximo passo",
                "O fluxo padrão: baixar o modelo, escolher a planilha e importar com prévia.",
            )
        )
        acoes_card.body.addWidget(Divider())
        self.action_template_row = DashboardActionRow(
            "download",
            "Baixar planilha modelo",
            "Excel com as colunas e listas de exemplo.",
            "Baixar",
        )
        self.action_choose_row = DashboardActionRow(
            "file",
            "Escolher planilha",
            "Arquivo .xlsx ou .csv, uma linha por câmera.",
            "Escolher",
            primary=True,
        )
        self.action_import_row = DashboardActionRow(
            "import",
            "Importar câmeras",
            "Revisar linha a linha na Importação e enviar.",
            "Importar",
            primary=True,
        )
        self.action_template_button = self.action_template_row.button
        self.action_choose_button = self.action_choose_row.button
        self.action_import_button = self.action_import_row.button
        for linha in (
            self.action_template_row,
            self.action_choose_row,
            self.action_import_row,
        ):
            acoes_card.body.addWidget(linha)
        body.addWidget(acoes_card)

        ambiente = Card()
        ambiente.body.addWidget(
            SectionHeader("Ambiente", "O que a sessão atual enxerga no Zabbix.")
        )
        ambiente.body.addWidget(Divider())
        self.env_values: dict[str, QLabel] = {}
        for chave, rotulo in (
            ("server", "Servidor"),
            ("user", "Usuário"),
            ("proxy", "Proxy padrão"),
            ("port", "Porta da interface"),
        ):
            linha = QHBoxLayout()
            linha.setSpacing(GAP_SM)
            nome = QLabel(rotulo)
            nome.setProperty("muted", "true")
            valor = QLabel("—")
            valor.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            valor.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            valor.setWordWrap(True)
            linha.addWidget(nome)
            linha.addWidget(valor, stretch=1)
            ambiente.body.addLayout(linha)
            self.env_values[chave] = valor
        ambiente.body.addSpacing(GAP_SM)
        ambiente.body.addWidget(Divider())
        botoes = QHBoxLayout()
        botoes.setSpacing(GAP_SM)
        self.action_report_button = secondary_button("Abrir pasta de relatórios", "folder")
        botoes.addWidget(self.action_report_button)
        botoes.addStretch(1)
        ambiente.body.addLayout(botoes)
        body.addWidget(ambiente)
        body.addStretch(1)

    # ----------------------------------------------------- conteudo: importacao
    def _build_import_content(self) -> None:
        body = self._shell.import_page.body

        self.stepper = Stepper(["Planilha", "Opções", "Revisão", "Envio"])
        body.addWidget(self.stepper)

        # 1. Planilha
        planilha = Card()
        planilha.body.addWidget(
            SectionHeader(
                "1. Planilha de câmeras",
                "Uma linha por câmera. O app lê, valida e mostra o plano abaixo.",
            )
        )
        planilha.body.addWidget(Divider())
        linha_arquivo = QHBoxLayout()
        linha_arquivo.setSpacing(GAP_SM)
        self.download_template_button = secondary_button("Baixar modelo", "download")
        self.download_template_button.clicked.connect(self._on_download_template)
        linha_arquivo.addWidget(self.download_template_button)
        self.choose_file_button = primary_button("Escolher planilha", "file")
        self.choose_file_button.clicked.connect(self._on_choose_file)
        linha_arquivo.addWidget(self.choose_file_button)
        linha_arquivo.addStretch(1)
        planilha.body.addLayout(linha_arquivo)
        self.file_label = QLabel("Nenhum arquivo selecionado.")
        self.file_label.setProperty("muted", "true")
        self.file_label.setWordWrap(True)
        planilha.body.addWidget(self.file_label)
        body.addWidget(planilha)

        # 2. Opções
        opcoes = Card()
        opcoes.body.addWidget(
            SectionHeader(
                "2. Opções de criação",
                "Prefixo e sufixo entram no nome; grupos e templates valem para todos.",
            )
        )
        opcoes.body.addWidget(Divider())
        linha_opcoes = QHBoxLayout()
        linha_opcoes.setSpacing(GAP_LG)

        name_form = QFormLayout()
        self.prefix_edit = QLineEdit()
        self.prefix_edit.setPlaceholderText("ex.: CAM - ")
        self.suffix_edit = QLineEdit()
        self.suffix_edit.setPlaceholderText("ex.: - v1")
        name_form.addRow("Prefixo (opcional):", self.prefix_edit)
        name_form.addRow("Sufixo (opcional):", self.suffix_edit)
        linha_opcoes.addLayout(name_form)

        select_form = QFormLayout()
        self.group_combo = MultiSelectCombo("Nenhum grupo selecionado")
        self.template_combo = MultiSelectCombo("Nenhum template selecionado")
        self.proxy_combo = QComboBox()
        select_form.addRow(
            self._label_with_help(
                "Grupos:",
                "Marque um ou mais grupos - o host será adicionado a todos.",
            ),
            self.group_combo,
        )
        select_form.addRow(
            self._label_with_help(
                "Templates:",
                "Marque um ou mais templates - todos serão vinculados ao host.",
            ),
            self.template_combo,
        )
        select_form.addRow("Proxy:", self.proxy_combo)
        linha_opcoes.addLayout(select_form, stretch=1)
        opcoes.body.addLayout(linha_opcoes)

        hint = muted(
            "Os nomes são normalizados (sem acentos ou caracteres inválidos) e os "
            "duplicados após a normalização são bloqueados na validação. "
            "Grupos e templates aceitam múltipla seleção (marque os checkbox)."
        )
        opcoes.body.addWidget(hint)
        body.addWidget(opcoes)

        for field in (self.prefix_edit, self.suffix_edit):
            field.textChanged.connect(self._refresh_preview_names)
        self.group_combo.selectionChanged.connect(self._update_import_button)
        self.template_combo.selectionChanged.connect(self._update_import_button)
        for combo in (self.group_combo, self.template_combo, self.proxy_combo):
            combo.setEnabled(False)

        # 3. Revisão
        revisao = Card()
        cabecalho = SectionHeader(
            "3. Revisão linha a linha",
            "Busque, ordene pelo cabeçalho e corrija a planilha se houver erro.",
        )
        revisao.body.addWidget(cabecalho)
        revisao.body.addWidget(Divider())

        topo = QHBoxLayout()
        topo.setSpacing(GAP_SM)
        self.preview_search = SearchField("Buscar por nome, IP ou situação...")
        self.preview_search.setMaximumWidth(340)
        self.preview_search.textChanged.connect(self._apply_preview_filter)
        topo.addWidget(self.preview_search)
        topo.addStretch(1)
        self.preview_counter = QLabel("")
        self.preview_counter.setProperty("faint", "true")
        topo.addWidget(self.preview_counter)
        revisao.body.addLayout(topo)

        self.preview_label = QLabel("Nenhuma planilha carregada.")
        self.preview_label.setWordWrap(True)
        self.preview_label.setProperty("muted", "true")
        revisao.body.addWidget(self.preview_label)

        self.preview_table = QTableWidget(0, len(PREVIEW_BASE_COLUMNS) + 1)
        self.preview_table.setHorizontalHeaderLabels(
            [*PREVIEW_BASE_COLUMNS, PREVIEW_STATUS_COLUMN]
        )
        self.preview_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.preview_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.preview_table.setAlternatingRowColors(True)
        self.preview_table.setShowGrid(False)
        self.preview_table.verticalHeader().setVisible(False)
        self.preview_table.verticalHeader().setDefaultSectionSize(42)
        self.preview_table.setMinimumHeight(320)
        preview_font = self.font()
        preview_font.setPointSize(10)
        self.preview_table.setFont(preview_font)
        header = self.preview_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionsClickable(True)
        header.sectionClicked.connect(self._on_preview_header_clicked)
        self._preview_sort_column = 0
        self._preview_sort_ascending = True
        revisao.body.addWidget(self.preview_table)
        body.addWidget(revisao)

        # 4. Envio
        envio = Card()
        envio.body.addWidget(
            SectionHeader("4. Envio", "Só libera quando tudo está válido.")
        )
        envio.body.addWidget(Divider())
        rodape = QHBoxLayout()
        rodape.setSpacing(GAP_SM)
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        rodape.addWidget(self.progress_bar, stretch=1)
        self.progress_text = QLabel("")
        self.progress_text.setObjectName("ProgressText")
        rodape.addWidget(self.progress_text)
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.setVisible(False)
        self.cancel_button.clicked.connect(self._on_cancel_clicked)
        rodape.addWidget(self.cancel_button)
        self.import_button = primary_button("Importar câmeras", "import")
        self.import_button.setEnabled(False)
        self.import_button.clicked.connect(self._on_import_clicked)
        rodape.addWidget(self.import_button)
        envio.body.addLayout(rodape)
        body.addWidget(envio)
        body.addStretch(1)

        # Compatibilidade: o botão de atualizar/sair do topo antigo vira o header.
        self.refresh_button = self._shell.header.refresh_button
        self.logout_button = QPushButton("Sair")
        self.logout_button.setVisible(False)

    # --------------------------------------------------- conteudo: ajustes
    def _build_settings_content(self) -> None:
        body = self._shell.settings_page.body

        conexao = Card()
        conexao_cab = SectionHeader(
            "Conexão", "Servidor e porta usados pelo app."
        )
        self.settings_refresh_button = ghost_button("Atualizar listas")
        self.settings_refresh_button.clicked.connect(self._on_refresh_clicked)
        conexao_cab.actions.addWidget(self.settings_refresh_button)
        conexao.body.addWidget(conexao_cab)
        conexao.body.addWidget(Divider())

        form = QFormLayout()
        self.settings_url_edit = QLineEdit(self._url)
        self.settings_port_spin = QSpinBox()
        self.settings_port_spin.setRange(1, 65535)
        self.settings_port_spin.setValue(int(self._port))
        form.addRow("URL do Zabbix:", self.settings_url_edit)
        form.addRow("Porta da interface:", self.settings_port_spin)
        conexao.body.addLayout(form)
        conexao.body.addWidget(
            muted("A URL é usada na próxima conexão. A porta é usada na criação dos hosts.")
        )
        self.settings_save_button = primary_button("Salvar conexão")
        conexao.body.addWidget(self.settings_save_button, alignment=Qt.AlignmentFlag.AlignLeft)

        self.session_badge = Badge("Desconectado", "neutral")
        linha_status = QHBoxLayout()
        linha_status.setSpacing(GAP_SM)
        rotulo = QLabel("Status")
        rotulo.setProperty("muted", "true")
        linha_status.addWidget(rotulo)
        linha_status.addStretch(1)
        linha_status.addWidget(self.session_badge)
        conexao.body.addLayout(linha_status)
        self.session_user_label = QLabel("—")
        self.session_user_label.setProperty("faint", "true")
        conexao.body.addWidget(self.session_user_label)
        body.addWidget(conexao)

        aparencia = Card()
        aparencia.body.addWidget(
            SectionHeader("Aparência", "O tema vale para todas as telas e é lembrado.")
        )
        aparencia.body.addWidget(Divider())
        linha_tema = QHBoxLayout()
        linha_tema.setSpacing(GAP_MD)
        rotulo_tema = QLabel("Tema da interface")
        rotulo_tema.setProperty("muted", "true")
        linha_tema.addWidget(rotulo_tema)
        linha_tema.addStretch(1)
        segmentado = QFrame()
        segmentado.setObjectName("Segmented")
        grupo_layout = QHBoxLayout(segmentado)
        grupo_layout.setContentsMargins(2, 2, 2, 2)
        grupo_layout.setSpacing(2)
        self.theme_dark_button = QPushButton("Escuro")
        self.theme_light_button = QPushButton("Claro")
        self.settings_theme_group = QButtonGroup(self)
        self.settings_theme_group.setExclusive(True)
        self.theme_dark_button.setCheckable(True)
        self.theme_light_button.setCheckable(True)
        self.theme_dark_button.setObjectName("Segment")
        self.theme_light_button.setObjectName("Segment")
        self.settings_theme_group.addButton(self.theme_dark_button, 0)
        self.settings_theme_group.addButton(self.theme_light_button, 1)
        grupo_layout.addWidget(self.theme_dark_button)
        grupo_layout.addWidget(self.theme_light_button)
        linha_tema.addWidget(segmentado)
        aparencia.body.addLayout(linha_tema)
        body.addWidget(aparencia)

        sessao = Card()
        sessao.body.addWidget(
            SectionHeader("Sessão", "Encerra a sessão atual e volta ao login.")
        )
        sessao.body.addWidget(Divider())
        self.settings_logout_button = danger_button("Encerrar sessão")
        sessao.body.addWidget(
            self.settings_logout_button, alignment=Qt.AlignmentFlag.AlignLeft
        )
        body.addWidget(sessao)
        body.addStretch(1)

    # ------------------------------------------------------------ sessao thread
    def _start_session_thread(self) -> None:
        self._session_thread = QThread(self)
        self._session = SessionWorker()
        self._session.moveToThread(self._session_thread)
        self._session.connected.connect(self._on_connected)
        self._session.connect_failed.connect(self._on_connect_failed)
        self._session.disconnected.connect(self._on_disconnected)
        self._session.options_ready.connect(self._on_options_ready)
        self._session.options_failed.connect(self._on_options_failed)
        self._session.progress.connect(self._on_progress)
        self._session.import_done.connect(self._on_import_done)
        self._session.import_failed.connect(self._on_import_failed)
        self._session_thread.start()

    def closeEvent(self, event) -> None:  # noqa: N802
        """Encerra a thread de sessao antes de destruir a janela."""
        thread = getattr(self, "_session_thread", None)
        if thread is not None:
            thread.quit()
            thread.wait(3000)
        super().closeEvent(event)

    # ------------------------------------------------------ acoes do usuario
    def _on_login_submitted(self, username: str, password: str) -> None:
        self._hide_login_error()
        self._login_page.set_busy(True)
        self._loading_page.reset(self._url)
        self._loading_page.server.setText(self._url)
        self._go_loading()
        self._slow_hint_timer.start(SLOW_HINT_MS)
        self._session.request_connect.emit(self._url, username, password)

    def _on_connect_clicked(self) -> None:
        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        if not username or not password:
            self._show_login_error("Informe usuário e senha.")
            return
        self._on_login_submitted(username, password)

    def _show_slow_hint(self) -> None:
        if self._stack.currentIndex() == LOADING_PAGE:
            self._loading_page.set_hint(
                "Está demorando mais que o normal — confira a rede e a URL do servidor."
            )

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self._url, self._port, self._connected, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if dialog.logout_requested:
            self._on_logout_clicked()
            return
        new_url = dialog.url or DEFAULT_URL
        if new_url != self._url:
            self._url = new_url
            self._login_page.set_server(self._url)
            self.settings_url_edit.setText(self._url)
            self._notify("URL do Zabbix atualizada.", "info")
        self._port = dialog.port
        self.settings_port_spin.setValue(int(self._port))

    def _on_settings_save(self) -> None:
        new_url = self.settings_url_edit.text().strip() or DEFAULT_URL
        if new_url != self._url:
            self._url = new_url
            self._login_page.set_server(self._url)
            self._loading_page.reset(self._url)
            self.env_values["server"].setText(self._url)
            self._notify("URL do Zabbix atualizada.", "info")
        try:
            self._port = str(self.settings_port_spin.value())
        except Exception:
            pass
        env_proxy = self._proxy_names.get(self._current_proxy_id(), "")
        if env_proxy:
            self.env_values["proxy"].setText(env_proxy)
        self.env_values["port"].setText(str(self._port))
        self._notify("Conexão salva.", "success")

    def _on_download_template(self) -> None:
        dialog = ColumnsDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selected = dialog.selected_columns()

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar modelo de exemplo",
            str(Path.home() / TEMPLATE_FILENAME),
            "Excel (*.xlsx)",
        )
        if not path:
            return
        try:
            write_example_template(Path(path), selected)
        except Exception as exc:
            self._notify(f"Não foi possível salvar o modelo: {exc}", "error")
            return
        self._notify(
            f"Modelo salvo com {len(FIXED_COLUMNS) + len(selected)} colunas. "
            "Preencha uma linha por câmera, mantendo o cabeçalho.",
            "success",
        )

    def _on_choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Escolher planilha",
            str(Path.home()),
            "Planilhas (*.xlsx *.csv);;Excel (*.xlsx);;CSV (*.csv)",
        )
        if not path:
            return
        self._load_file(Path(path))
        self._shell.set_page(IMPORT_PAGE)

    def _on_open_reports_folder(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from app.session import report_dir_path

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(report_dir_path())))

    def _go_import_page(self) -> None:
        self._shell.set_page(IMPORT_PAGE)

    def _on_logout_clicked(self) -> None:
        self._session.request_logout.emit()

    def _on_refresh_clicked(self) -> None:
        self._shell.header.set_refreshing(True)
        self.settings_refresh_button.setEnabled(False)
        self._session.request_refresh.emit()

    def _on_cancel_clicked(self) -> None:
        if self._session is not None:
            self._session.request_cancel.emit()
            self.cancel_button.setEnabled(False)
            self._notify("Cancelando após o registro atual...", "info")

    def _on_import_clicked(self) -> None:
        if self._sheet is None or self._importing:
            return
        valid_rows = self._sheet.valid_rows
        if not valid_rows:
            return

        options = self._current_options()
        self._importing = True
        self._set_importing_state(True)
        self._notify(
            f"Importando {len(valid_rows)} câmeras...",
            "info",
            duration_ms=2000,
        )
        self._session.request_import.emit(valid_rows, options)

    # ----------------------------------------------------------------- tema
    def _on_theme_clicked(self) -> None:
        modo = "light" if theme_mod.palette().is_dark else "dark"
        self._on_theme_selected(modo)

    def _on_theme_group(self, button) -> None:
        self._on_theme_selected("dark" if button is self.theme_dark_button else "light")

    def _on_theme_selected(self, modo: str) -> None:
        self._theme_mode = modo
        preferences.set_theme_mode(modo)
        app = QApplication.instance()
        if app is not None:
            theme_mod.apply(app, app.font().family(), modo)
        self._apply_theme_mode_to_buttons()
        self._toast.set_top_offset(
            TOAST_TOP_SHELL if self._stack.currentIndex() == SHELL_PAGE else TOAST_TOP_LOGIN
        )

    def _apply_theme_mode_to_buttons(self) -> None:
        if self._theme_mode == "dark":
            self.theme_dark_button.setChecked(True)
        else:
            self.theme_light_button.setChecked(True)

    def _notify(self, message: str, kind: str = "info", duration_ms: int | None = None) -> None:
        self._toast.notify(message, kind, duration_ms)

    # ------------------------------------------------------- callbacks da sessao
    def _on_connected(self, username: str) -> None:
        self._slow_hint_timer.stop()
        self._connected = True
        self._session_username = username
        self.password_edit.clear()
        self._login_page.set_busy(False)
        self._shell.set_connected(True, "?", True)
        self._shell.set_user(username)
        self._shell.set_ready(False)
        self.env_banner.hide()
        self.session_badge.set_state("Conectado", "success")
        self.session_user_label.setText(f"Usuário: {username}")
        self.env_values["server"].setText(self._url)
        self.env_values["user"].setText(username)
        self.env_values["port"].setText(str(self._port))
        self._go_shell()
        self._notify(f"Conectado ao Zabbix como {username}.", "success")

    def _on_connect_failed(self, message: str) -> None:
        self._slow_hint_timer.stop()
        self._connected = False
        self._login_page.set_busy(False)
        self._go_login()
        self._show_login_error(f"Falha na conexão: {message}")
        self._notify(f"Falha na conexão: {message}", "error")

    def _on_disconnected(self) -> None:
        self._connected = False
        self._session_username = ""
        self._proxy_names = {}
        self.group_combo.reset()
        self.template_combo.reset()
        self.proxy_combo.clear()
        for combo in (self.group_combo, self.template_combo, self.proxy_combo):
            combo.setEnabled(False)
        self._shell.set_connected(False)
        self._shell.set_user("")
        self._shell.set_ready(False)
        self.session_badge.set_state("Desconectado", "neutral")
        self.session_user_label.setText("—")
        self.env_banner.show()
        self._go_login()
        self._notify("Sessão encerrada.", "info")
        self._update_import_button()

    def _on_options_ready(
        self,
        groups: list[tuple[str, str]],
        proxies: list[tuple[str, str]],
        templates: list[tuple[str, str]],
    ) -> None:
        self._shell.header.set_refreshing(False)
        self.settings_refresh_button.setEnabled(True)
        # Grupos e templates começam sem nenhuma marcação; o proxy mantém o default.
        self.group_combo.set_items(groups, [], select_first_if_empty=False)
        self.template_combo.set_items(
            templates, core.DEFAULT_TEMPLATE_IDS, select_first_if_empty=False
        )
        proxy_items = [(proxy_id, name) for proxy_id, name in proxies]
        self._proxy_names = {proxy_id: name for proxy_id, name in proxies}
        self._fill_combo(self.proxy_combo, [NO_PROXY, *proxy_items], [core.DEFAULT_PROXY_ID])
        for combo in (self.group_combo, self.template_combo, self.proxy_combo):
            combo.setEnabled(True)

        self.stats["groups"].set_value(str(len(groups)))
        self.stats["templates"].set_value(str(len(templates)))
        self.env_values["proxy"].setText(
            self._proxy_names.get(self._current_proxy_id(), "—")
        )
        self._shell.set_connected(True, "?", True)
        self._shell.set_ready(True)
        self._refresh_preview()
        self._update_import_button()

        self._notify(
            f"Listas atualizadas: {len(groups)} grupos, {len(templates)} templates "
            f"e {len(proxies)} proxies disponíveis. Marque ao menos um grupo.",
            "info",
        )

    def _on_options_failed(self, message: str) -> None:
        self._shell.header.set_refreshing(False)
        self.settings_refresh_button.setEnabled(True)
        self._notify(f"Falha ao buscar as listas do servidor: {message}", "error")

    def _fill_combo(
        self,
        combo: QComboBox,
        items: list[tuple[str, str]],
        preferred_ids: list[str],
    ) -> None:
        current_id = combo.currentData() if combo.count() else None
        combo.clear()
        for item_id, name in items:
            combo.addItem(name, item_id)
        if current_id is not None and combo.findData(current_id) >= 0:
            combo.setCurrentIndex(combo.findData(current_id))
            return
        for preferred_id in preferred_ids:
            index = combo.findData(preferred_id)
            if index >= 0:
                combo.setCurrentIndex(index)
                return
        if combo.count():
            combo.setCurrentIndex(0)

    def _on_progress(self, index: int, total: int, host: str, status: str) -> None:
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(index)
        self.progress_text.setText(f"{index}/{total} · {host}")
        if self._status_kinds and 0 <= index - 1 < len(self._status_kinds):
            kind = {"created": "success", "exists": "warning"}.get(status, "danger")
            self._status_kinds[index - 1] = kind
            row = index - 1
            status_col = self.preview_table.columnCount() - 1
            item = self.preview_table.item(row, status_col)
            if item is not None and self._sheet is not None:
                if status == "created":
                    item.setText("OK — criado")
                    item.setData(Qt.ItemDataRole.UserRole, "success")
                elif status == "exists":
                    item.setText("Já existia")
                    item.setData(Qt.ItemDataRole.UserRole, "warning")

    def _on_import_done(self, summary: dict) -> None:
        self._importing = False
        self._set_importing_state(False)
        self.progress_bar.setVisible(False)
        processed = summary.get("processed", 0)
        created = summary.get("created", 0)
        exists = summary.get("exists", 0)
        errors = summary.get("errors", 0)
        canceled = summary.get("canceled", False)
        estado = "cancelada" if canceled else "finalizada"
        self.progress_text.setText(
            f"Execução {estado}: {created} criados, {exists} existentes, {errors} erros."
        )
        self._notify(
            f"Importação {estado}: {created} criados, {exists} existentes, "
            f"{errors} erros em {processed} processados.",
            "success" if not errors else "warning",
            duration_ms=9000,
        )
        QMessageBox.information(
            self,
            "Importação concluída",
            f"Execução {estado}.\n\n"
            f"Processados: {processed}\nCriados: {created}\n"
            f"Já existiam: {exists}\nErros: {errors}\n\n"
            f"Relatórios salvos em:\n{summary.get('log_path', '')}",
        )

    def _on_import_failed(self, message: str) -> None:
        self._importing = False
        self._set_importing_state(False)
        self.progress_bar.setVisible(False)
        self.progress_text.setText("")
        self._notify(f"Falha na importação: {message}", "error")

    # ------------------------------------------------------------- planilha
    def _load_file(self, path: Path) -> None:
        try:
            sheet = read_file(path)
        except Exception as exc:
            self._sheet = None
            self._file_path = None
            self._clear_preview()
            self._notify(f"Planilha inválida: {exc}", "error")
            return

        self._sheet = sheet
        self._file_path = path
        self.file_label.setText(f"Arquivo: {path.name} ({len(sheet.rows)} linhas)")
        valid = len(sheet.valid_rows)
        errors = len(sheet.rows_with_errors)
        ignored = sheet.skipped_empty + sheet.skipped_trocas
        if errors:
            self._notify(
                f"{path.name}: {valid} linhas válidas, mas {errors} com erro - "
                "corrija e carregue novamente.",
                "error",
            )
        else:
            self._notify(
                f"{path.name}: {valid} câmeras prontas para importar "
                f"({ignored} ignoradas).",
                "success",
            )
        if sheet.file_warnings:
            self._notify("; ".join(sheet.file_warnings), "warning")
        self._refresh_preview()
        self._update_import_button()

    def _clear_preview(self) -> None:
        self.preview_table.clearContents()
        self.preview_table.setRowCount(0)
        self.preview_label.setText("Nenhuma planilha carregada.")
        self.preview_counter.setText("")
        self.stats["ready"].set_value("—")
        self.stats["errors"].set_value("—")
        self.file_label.setText("Nenhum arquivo selecionado.")

    def _refresh_preview_names(self, *_args: object) -> None:
        if self._sheet is None:
            return
        prefix = self._typed_text(self.prefix_edit)
        suffix = self._typed_text(self.suffix_edit)
        for row_index, row in enumerate(self._sheet.rows):
            item = self.preview_table.item(row_index, 2)
            if item is not None:
                item.setText(f"{prefix}{row.name_normalized}{suffix}")
        self._apply_preview_filter()

    def _preview_headers(self) -> list[str]:
        """Cabeçalhos do preview: base + extras presentes na planilha + situação."""
        headers = list(PREVIEW_BASE_COLUMNS)
        sheet = self._sheet
        if sheet is not None:
            for key, label in PREVIEW_EXTRA_COLUMNS:
                if key in sheet.columns_found:
                    headers.append(label)
        headers.append(PREVIEW_STATUS_COLUMN)
        return headers

    def _status_for_row(self, row) -> tuple[str, str]:
        if row.issues:
            return ("ERRO: " + " | ".join(row.issues), "danger")
        if row.warnings:
            return ("aviso: " + " | ".join(row.warnings), "warning")
        return ("OK", "success")

    def _refresh_preview(self) -> None:
        sheet = self._sheet
        if sheet is None:
            return
        prefix = self._typed_text(self.prefix_edit)
        suffix = self._typed_text(self.suffix_edit)

        extra_columns = [
            key for key, _label in PREVIEW_EXTRA_COLUMNS if key in sheet.columns_found
        ]
        headers = self._preview_headers()
        status_index = len(headers) - 1

        self.preview_table.clearContents()
        self.preview_table.setColumnCount(len(headers))
        self.preview_table.setHorizontalHeaderLabels(headers)
        self.preview_table.setRowCount(len(sheet.rows))
        self._status_kinds = []

        delegate = PillDelegate(self.preview_table)
        self.preview_table.setItemDelegateForColumn(status_index, delegate)

        for index, row in enumerate(sheet.rows):
            cells = row.cells
            values = [
                str(row.row_number),
                row.name_original,
                f"{prefix}{row.name_normalized}{suffix}",
                cells.get("IP", ""),
                cells.get("MAC address", ""),
                cells.get("Vendor", ""),
                cells.get("Model", ""),
            ]
            values.extend(cells.get(key, "") for key in extra_columns)

            status_text, kind = self._status_for_row(row)
            self._status_kinds.append(kind)
            values.append(status_text)

            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column == status_index:
                    item.setData(Qt.ItemDataRole.UserRole, kind)
                    item.setToolTip(status_text)
                self.preview_table.setItem(index, column, item)

        valid = len(sheet.valid_rows)
        errors = len(sheet.rows_with_errors)
        ignored = sheet.skipped_empty + sheet.skipped_trocas
        self.stats["ready"].set_value(str(valid))
        self.stats["errors"].set_value(str(errors))
        if errors:
            status = (
                f"Linhas válidas: {valid} | COM ERRO: {errors} | ignoradas: {ignored}. "
                "Corrija os erros na planilha e carregue novamente."
            )
            self.preview_label.setProperty("alert", "true")
        else:
            status = (
                f"Linhas válidas: {valid} | ignoradas: {ignored} | total a importar: {valid}"
            )
        self.preview_label.setText(status)
        self._apply_preview_filter()

    def _apply_preview_filter(self) -> None:
        termo = self.preview_search.text().strip().casefold() if hasattr(self, "preview_search") else ""
        total = self.preview_table.rowCount()
        visiveis = 0
        for linha in range(total):
            combina = True
            if termo:
                textos = []
                for coluna in range(self.preview_table.columnCount()):
                    item = self.preview_table.item(linha, coluna)
                    if item is not None:
                        textos.append(item.text())
                combina = termo in " ".join(textos).casefold()
            self.preview_table.setRowHidden(linha, not combina)
            visiveis += 1 if combina else 0
        if not total:
            self.preview_counter.setText("")
        elif termo:
            self.preview_counter.setText(f"{visiveis} de {total} linhas")
        else:
            plural = "linha" if total == 1 else "linhas"
            self.preview_counter.setText(f"{total} {plural}")

    def _on_preview_header_clicked(self, column: int) -> None:
        if column == self._preview_sort_column:
            self._preview_sort_ascending = not self._preview_sort_ascending
        else:
            self._preview_sort_column = column
            self._preview_sort_ascending = True
        self.preview_table.sortItems(
            column,
            Qt.SortOrder.AscendingOrder if self._preview_sort_ascending else Qt.SortOrder.DescendingOrder,
        )

    @staticmethod
    def _typed_text(edit: QLineEdit) -> str:
        """Texto como digitado; preserva espaços no início/fim (ex.: prefixo 'CAM - ')."""
        text = edit.text()
        return text if text.strip() else ""

    @staticmethod
    def _field_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("FieldLabel")
        return label

    def _label_with_help(self, text: str, tooltip: str) -> QWidget:
        container = QWidget()
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self._field_label(text))
        info = IconButton("info", tooltip, 14, 22, parent=container)
        row.addWidget(info)
        row.addStretch(1)
        return container

    # --------------------------------------------------------------- opcoes
    def _current_proxy_id(self) -> str:
        if hasattr(self, "proxy_combo") and self.proxy_combo.count():
            return str(self.proxy_combo.currentData() or "")
        return ""

    def _selected_id(self, combo: QComboBox) -> str:
        return str(combo.currentData() or "")

    def _current_options(self) -> ImportOptions:
        proxy_id = self._current_proxy_id() or core.DEFAULT_PROXY_ID
        return ImportOptions(
            url=self._url,
            port=self._port,
            host_prefix=self._typed_text(self.prefix_edit),
            host_suffix=self._typed_text(self.suffix_edit),
            visible_name_prefix=self._typed_text(self.prefix_edit),
            visible_name_suffix=self._typed_text(self.suffix_edit),
            group_ids=self.group_combo.selected_ids() or list(core.DEFAULT_GROUP_IDS),
            template_ids=self.template_combo.selected_ids() or list(core.DEFAULT_TEMPLATE_IDS),
            proxy_id=proxy_id,
            proxy_name=self._proxy_names.get(proxy_id, "") if proxy_id else "",
        )

    # ------------------------------------------------------------- estados
    def _go_login(self) -> None:
        self._stack.setCurrentIndex(LOGIN_PAGE)
        self._toast.set_top_offset(TOAST_TOP_LOGIN)
        self._login_page.set_busy(False)

    def _go_loading(self) -> None:
        self._stack.setCurrentIndex(LOADING_PAGE)
        self._loading_page.spinner.start()
        self._toast.set_top_offset(TOAST_TOP_LOGIN)

    def _go_shell(self) -> None:
        self._stack.setCurrentIndex(SHELL_PAGE)
        self._loading_page.spinner.stop()
        self._toast.set_top_offset(TOAST_TOP_SHELL)
        self._update_import_button()

    def _show_login_error(self, message: str) -> None:
        self._login_page.show_error(message)

    def _hide_login_error(self) -> None:
        self._login_page.clear_error()

    def _set_importing_state(self, importing: bool) -> None:
        self._importing = importing
        self.import_button.setEnabled(False)
        self.cancel_button.setVisible(importing)
        self.cancel_button.setEnabled(True)
        self.progress_bar.setVisible(importing)
        if importing:
            self.progress_bar.setRange(0, 1)
            self.progress_bar.setValue(0)
            self.stepper.set_step(3)
        self._shell.header.set_refreshing(False)
        self.settings_refresh_button.setEnabled(not importing)

    def _update_import_button(self) -> None:
        sheet = self._sheet
        if self._importing:
            self.import_button.setEnabled(False)
            self.stepper.set_step(3)
            return
        if sheet is None or not sheet.rows:
            self.import_button.setEnabled(False)
            self.import_button.setText("Importar câmeras")
            self.stepper.set_step(0)
            return
        valid = len(sheet.valid_rows)
        if sheet.rows_with_errors:
            self.import_button.setEnabled(False)
            self.import_button.setText("Corrija os erros na planilha")
            self.stepper.set_step(2)
        elif not self._connected:
            self.import_button.setEnabled(False)
            self.import_button.setText("Conecte ao Zabbix primeiro")
            self.stepper.set_step(0)
        elif not self.group_combo.selected_ids():
            self.import_button.setEnabled(False)
            self.import_button.setText("Marque ao menos um grupo")
            self.stepper.set_step(1)
        else:
            self.import_button.setEnabled(True)
            self.import_button.setText(f"Importar {valid} câmeras")
            self.stepper.set_step(2)
        has_sheet = sheet is not None and bool(sheet.rows)
        self.action_import_row.button.setEnabled(
            has_sheet and not bool(sheet.rows_with_errors) and self._connected
        )
        self.action_choose_row.button.setEnabled(self._connected)
