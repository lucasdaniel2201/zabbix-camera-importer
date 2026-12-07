"""Tela de login com usuario e senha do Zabbix.

Uma coluna de marca explica o que o app faz e a outra concentra a unica acao
da tela. O servidor configurado aparece como contexto, nunca como campo
editavel aqui (ele mora nas Configuracoes).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QAction, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import theme as theme_mod
from app.paths import resource_path
from app.ui import icons
from app.ui.components import WrappedLabel, primary_button
from app.ui.tokens import GAP_LG, GAP_MD, GAP_SM

FEATURES: tuple[tuple[str, str, str], ...] = (
    (
        "shield",
        "Sessão segura no Zabbix",
        "Login pela API oficial; a sessão é encerrada ao sair.",
    ),
    (
        "import",
        "Prévia antes de enviar",
        "Cada linha da planilha aparece validada antes de qualquer escrita.",
    ),
    (
        "history",
        "Relatório de cada execução",
        "Log, JSON e CSV com o resultado host a host.",
    ),
)

# Largura do cartao de login: 420 quando ha espaco, encolhendo ate o minimo
# em telas estreitas (a rolagem do formulario e so vertical).
FORM_MAX_WIDTH = 420
FORM_MIN_WIDTH = 280


def _logo_pixmap(size: int) -> QPixmap:
    pixmap = QPixmap(str(resource_path("app", "assets", "app_icon.png")))
    if pixmap.isNull():
        return pixmap
    return pixmap.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


class LoginPage(QWidget):
    submit = Signal(str, str)
    settings_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PageArea")
        self._feature_icons: list[tuple[QLabel, str]] = []

        externo = QHBoxLayout(self)
        externo.setContentsMargins(0, 0, 0, 0)
        externo.setSpacing(0)

        self._build_brand(externo)
        self._build_form(externo)
        self.apply_theme(theme_mod.palette())

    # ------------------------------------------------------------------ marca
    def _build_brand(self, externo: QHBoxLayout) -> None:
        painel = QFrame()
        painel.setObjectName("LoginBrand")
        painel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        coluna = QVBoxLayout(painel)
        coluna.setContentsMargins(56, 48, 56, 40)
        coluna.setSpacing(GAP_MD)

        topo = QHBoxLayout()
        topo.setSpacing(GAP_SM)
        logo = QLabel()
        logo.setFixedSize(36, 36)
        pixmap = _logo_pixmap(36)
        if not pixmap.isNull():
            logo.setPixmap(pixmap)
        self._brand_logo = logo
        topo.addWidget(logo)
        nome = QLabel("Importador Zabbix")
        nome.setObjectName("FeatureTitle")
        topo.addWidget(nome)
        topo.addStretch(1)
        coluna.addLayout(topo)

        coluna.addStretch(2)

        titulo = QLabel("As câmeras do parque\ndocumentadas no Zabbix.")
        titulo.setObjectName("LoginBrandTitle")
        titulo.setWordWrap(True)
        coluna.addWidget(titulo)

        tagline = QLabel(
            "Valide a planilha inteira, veja o que será criado e só então envie. "
            "Sem digitação manual e sem duplicar host."
        )
        tagline.setObjectName("LoginBrandTagline")
        tagline.setWordWrap(True)
        coluna.addWidget(tagline)
        coluna.addSpacing(GAP_LG)

        for icone, titulo_item, texto in FEATURES:
            linha = QHBoxLayout()
            linha.setSpacing(GAP_MD)
            icone_label = QLabel()
            icone_label.setFixedSize(18, 18)
            self._feature_icons.append((icone_label, icone))
            linha.addWidget(icone_label, alignment=Qt.AlignmentFlag.AlignTop)
            textos = QVBoxLayout()
            textos.setSpacing(1)
            nome_item = QLabel(titulo_item)
            nome_item.setObjectName("FeatureTitle")
            descricao = QLabel(texto)
            descricao.setObjectName("FeatureText")
            descricao.setWordWrap(True)
            textos.addWidget(nome_item)
            textos.addWidget(descricao)
            linha.addLayout(textos, stretch=1)
            coluna.addLayout(linha)
            coluna.addSpacing(GAP_SM)

        coluna.addStretch(2)

        rodape = QLabel("Importador de Câmeras para o Zabbix")
        rodape.setObjectName("LoginFooter")
        coluna.addWidget(rodape)

        self._server_url = ""
        externo.addWidget(painel, stretch=11)

    # --------------------------------------------------------------- formulario
    def _build_form(self, externo: QHBoxLayout) -> None:
        self.form_scroll = QScrollArea()
        self.form_scroll.setObjectName("PageArea")
        self.form_scroll.setWidgetResizable(True)
        self.form_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.form_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        area = QWidget()
        area.setObjectName("PageArea")
        area_layout = QVBoxLayout(area)
        area_layout.setContentsMargins(48, 40, 48, 32)
        area_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        cartao = QFrame()
        cartao.setObjectName("AuthCard")
        cartao.setMinimumWidth(FORM_MIN_WIDTH)
        cartao.setMaximumWidth(FORM_MAX_WIDTH)
        cartao.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        cartao_layout = QVBoxLayout(cartao)
        cartao_layout.setContentsMargins(32, 32, 32, 28)
        cartao_layout.setSpacing(GAP_MD)

        titulo = QLabel("Acesse sua conta")
        titulo.setObjectName("AuthTitle")
        subtitulo = QLabel("Entre com seu usuário do Zabbix para começar.")
        subtitulo.setObjectName("AuthSubtitle")
        subtitulo.setWordWrap(True)
        cartao_layout.addWidget(titulo)
        cartao_layout.addWidget(subtitulo)

        servidor = QFrame()
        servidor.setProperty("tone", "flat")
        servidor.setObjectName("Card")
        linha_servidor = QHBoxLayout(servidor)
        linha_servidor.setContentsMargins(GAP_MD, GAP_SM, GAP_MD, GAP_SM)
        linha_servidor.setSpacing(GAP_SM)
        self.server_icon = QLabel()
        self.server_icon.setFixedSize(16, 16)
        linha_servidor.addWidget(self.server_icon, alignment=Qt.AlignmentFlag.AlignTop)
        # Titulo e URL em rotulos separados (nunca um so com `<br>`).
        # A URL vive em linha unica com reticencias no meio: o layout do Qt
        # nao honra altura-pela-largura nesse aninhamento (em 150% de escala
        # a segunda linha da quebra era esmagada), entao embrulhar nao e
        # opcao. O endereco completo vai no tooltip.
        textos_servidor = QVBoxLayout()
        textos_servidor.setContentsMargins(0, 0, 0, 0)
        textos_servidor.setSpacing(1)
        self.server_title = QLabel("SERVIDOR")
        self.server_title.setObjectName("ServerTitle")
        textos_servidor.addWidget(self.server_title)
        self.server_url_label = QLabel("—")
        self.server_url_label.setObjectName("ServerUrl")
        self.server_url_label.setWordWrap(False)
        self.server_url_label.installEventFilter(self)
        textos_servidor.addWidget(self.server_url_label)
        linha_servidor.addLayout(textos_servidor, stretch=1)
        cartao_layout.addWidget(servidor)
        cartao_layout.addSpacing(GAP_SM)

        rotulo_usuario = QLabel("USUÁRIO")
        rotulo_usuario.setObjectName("FieldLabel")
        cartao_layout.addWidget(rotulo_usuario)
        self.username_edit = QLineEdit()
        self.username_edit.setPlaceholderText("ex.: seu.usuario")
        self.username_edit.setAccessibleName("Usuário")
        self.username_edit.setMinimumHeight(40)
        self.username_edit.returnPressed.connect(self._focus_password)
        cartao_layout.addWidget(self.username_edit)

        rotulo_senha = QLabel("SENHA")
        rotulo_senha.setObjectName("FieldLabel")
        cartao_layout.addWidget(rotulo_senha)
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("Sua senha")
        self.password_edit.setAccessibleName("Senha")
        self.password_edit.setMinimumHeight(40)
        self.password_edit.returnPressed.connect(self._on_submit)
        self._eye_action = QAction(self.password_edit)
        self._eye_action.setToolTip("Mostrar a senha")
        self._eye_action.triggered.connect(self._toggle_echo)
        self.password_edit.addAction(self._eye_action, QLineEdit.ActionPosition.TrailingPosition)
        cartao_layout.addWidget(self.password_edit)

        self.login_error_label = QLabel("")
        self.login_error_label.setObjectName("InlineError")
        self.login_error_label.setWordWrap(True)
        self.login_error_label.hide()
        self.login_error_label.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        cartao_layout.addWidget(self.login_error_label)

        cartao_layout.addSpacing(GAP_SM)
        self.login_button = primary_button("Entrar")
        self.login_button.setMinimumHeight(40)
        self.login_button.clicked.connect(self._on_submit)
        cartao_layout.addWidget(self.login_button)

        ajustes = QHBoxLayout()
        ajustes.setContentsMargins(0, 0, 0, 0)
        ajustes.addStretch(1)
        self.settings_button = QPushButton("Configurações")
        self.settings_button.setObjectName("ghostButton")
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.clicked.connect(self.settings_requested.emit)
        ajustes.addWidget(self.settings_button)
        cartao_layout.addLayout(ajustes)

        nota = QLabel(
            "A URL é usada na próxima conexão. A porta é usada na criação dos hosts."
        )
        nota.setProperty("faint", "true")
        nota.setWordWrap(True)
        cartao_layout.addWidget(nota)

        # Centraliza sem AlignHCenter direto no cartao: item com alinhamento
        # nao estica, e o cartao ficava preso na largura do sizeHint (~337px)
        # em vez dos 420px do desenho. Com a moldura, ele preenche ate o
        # maximo quando ha espaco e encolhe ate o minimo em tela estreita.
        moldura_cartao = QHBoxLayout()
        moldura_cartao.setContentsMargins(0, 0, 0, 0)
        moldura_cartao.addStretch()
        moldura_cartao.addWidget(cartao, stretch=1)
        moldura_cartao.addStretch()
        area_layout.addLayout(moldura_cartao)
        self.form_scroll.setWidget(area)
        externo.addWidget(self.form_scroll, stretch=9)

    # ------------------------------------------------------------------ acoes
    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        # A largura final do rotulo so existe depois do layout: reelide a URL
        # a cada redimensionamento para ela nunca estourar nem ser cortada.
        if watched is self.server_url_label and event.type() == QEvent.Type.Resize:
            self._refresh_server_elision()
        return super().eventFilter(watched, event)

    def _refresh_server_elision(self) -> None:
        url = self._server_url if self._server_url else "—"
        largura = self.server_url_label.width()
        if largura <= 0:
            self.server_url_label.setText(url)
            return
        elidido = self.server_url_label.fontMetrics().elidedText(
            url, Qt.TextElideMode.ElideMiddle, largura
        )
        self.server_url_label.setText(elidido)

    def set_server(self, url: str) -> None:
        self._server_url = url
        self.server_url_label.setToolTip(url)
        self._refresh_server_elision()

    def _focus_password(self) -> None:
        self.password_edit.setFocus()

    def _on_submit(self) -> None:
        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        if not username or not password:
            self.show_error("Informe usuário e senha.")
            return
        self.clear_error()
        self.submit.emit(username, password)

    def _toggle_echo(self) -> None:
        senha = self.password_edit.echoMode() == QLineEdit.EchoMode.Password
        self.password_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if senha else QLineEdit.EchoMode.Password
        )
        self._eye_action.setToolTip("Ocultar a senha" if senha else "Mostrar a senha")
        self.apply_theme(theme_mod.palette())

    def show_error(self, message: str) -> None:
        self.login_error_label.setText(message)
        self.login_error_label.show()
        self.username_edit.setProperty("error", "true")
        self.password_edit.setProperty("error", "true")
        for campo in (self.username_edit, self.password_edit):
            campo.style().unpolish(campo)
            campo.style().polish(campo)

    def clear_error(self) -> None:
        self.login_error_label.hide()
        self.login_error_label.setText("")
        for campo in (self.username_edit, self.password_edit):
            campo.setProperty("error", "false")
            campo.style().unpolish(campo)
            campo.style().polish(campo)

    def set_busy(self, busy: bool) -> None:
        self.login_button.setEnabled(not busy)
        self.login_button.setText("Conectando..." if busy else "Entrar")
        self.username_edit.setEnabled(not busy)
        self.password_edit.setEnabled(not busy)

    def apply_theme(self, palette) -> None:
        # O texto do servidor e cor fixa via QSS (ServerTitle/ServerUrl):
        # trocar de tema nao precisa reescrever texto, so os icones.
        self.server_icon.setPixmap(icons.pixmap("server", palette.text_muted, 16))
        for label, nome in self._feature_icons:
            label.setPixmap(icons.pixmap(nome, palette.accent, 18))
        self._eye_action.setIcon(
            icons.icon("eye", palette.text_faint, 15)
        )
