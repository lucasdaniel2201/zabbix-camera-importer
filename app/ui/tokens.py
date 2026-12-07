"""Tokens do design system: cores, espacamento, raios e tipografia.

Um token e um valor com nome. Nenhuma tela deve escrever uma cor literal: quando
o valor muda, muda aqui e vale para o app inteiro. Dois temas completos (escuro e
claro) implementam o mesmo conjunto de campos, entao um componente escrito contra
`Palette` funciona nos dois sem saber qual esta ativo.

A paleta escura parte de cinza neutro (fundo) com superficies levemente mais
claras, bordas discretas e um unico acento vermelho - o vermelho da marca Zabbix
(#CC0000, clareado no escuro para manter contraste). A clara inverte a logica sem
inverter a hierarquia: fundo cinza neutro muito claro, superficies brancas, mesmas
bordas relativas. As cores semanticas trocam de tom entre os temas porque
verde/ambar/vermelho legiveis sobre cinza escuro nao sao legiveis sobre branco.
"""

from __future__ import annotations

from dataclasses import dataclass, fields


@dataclass(frozen=True)
class Palette:
    """Conjunto completo de cores de um tema."""

    mode: str
    # superficies
    bg: str
    bg_elevated: str
    surface: str
    surface_alt: str
    surface_hi: str
    overlay: str
    shadow: str
    # bordas
    border: str
    border_strong: str
    grid: str
    # texto
    text: str
    text_muted: str
    text_faint: str
    disabled_text: str
    # acento
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_soft: str
    accent_border: str
    on_accent: str
    # semanticas
    success: str
    success_soft: str
    warning: str
    warning_soft: str
    danger: str
    danger_soft: str
    info: str
    info_soft: str

    @property
    def is_dark(self) -> bool:
        return self.mode == "dark"

    def kind_color(self, kind: str) -> str:
        """Cor de destaque de um estado semantico."""
        return {
            "success": self.success,
            "warning": self.warning,
            "danger": self.danger,
            "error": self.danger,
            "info": self.info,
            "neutral": self.text_muted,
        }.get(kind, self.text_muted)

    def kind_soft(self, kind: str) -> str:
        """Fundo suave correspondente ao estado (usado em badges)."""
        return {
            "success": self.success_soft,
            "warning": self.warning_soft,
            "danger": self.danger_soft,
            "error": self.danger_soft,
            "info": self.info_soft,
            "neutral": self.surface_hi,
        }.get(kind, self.surface_hi)

    def replace(self, **changes: str) -> Palette:
        """Copia com campos trocados (usado para derivar temas)."""
        validos = {field.name for field in fields(self)}
        return Palette(**{**self.__dict__, **{k: v for k, v in changes.items() if k in validos}})


DARK = Palette(
    mode="dark",
    bg="#0E0E10",
    bg_elevated="#131316",
    surface="#17171B",
    surface_alt="#121215",
    surface_hi="#1F1F24",
    overlay="rgba(5, 5, 7, 0.72)",
    shadow="rgba(0, 0, 0, 0.45)",
    border="#26262C",
    border_strong="#35353D",
    grid="#1C1C20",
    text="#EDEDF2",
    text_muted="#A2A2AC",
    # Contraste equivalente ao anterior (~4,7:1 sobre surface_hi, o pior caso).
    # Vale para texto de 11-12px, que e onde text_faint e usado
    # (legendas, dicas, caminho de relatorio).
    text_faint="#8B8B95",
    disabled_text="#55555E",
    # Vermelho da marca Zabbix (#CC0000), clareado para manter ~4,5:1 de branco
    # sobre o acento no fundo escuro. Texto sobre o acento e branco.
    accent="#D93B40",
    accent_hover="#EC5358",
    accent_pressed="#B32A2F",
    accent_soft="#2B1416",
    accent_border="#6E2B2E",
    on_accent="#FFFFFF",
    success="#3DD68C",
    success_soft="#102A22",
    warning="#F2B84B",
    warning_soft="#2E2412",
    danger="#F87171",
    danger_soft="#2F1618",
    info="#5B9DFF",
    info_soft="#14233A",
)

LIGHT = Palette(
    mode="light",
    bg="#F4F4F6",
    bg_elevated="#FFFFFF",
    surface="#FFFFFF",
    surface_alt="#FAFAFB",
    surface_hi="#EBEBEE",
    overlay="rgba(244, 244, 246, 0.80)",
    shadow="rgba(16, 24, 40, 0.12)",
    border="#E0E0E5",
    border_strong="#C4C4CC",
    grid="#E7E7EB",
    text="#131318",
    text_muted="#55555F",
    # Contraste equivalente ao anterior (~4,7:1 no fundo da pagina, o pior caso).
    text_faint="#66666E",
    disabled_text="#A3A3AB",
    # Vermelho da marca Zabbix. Branco sobre ele fica em ~5,9:1.
    accent="#CC0000",
    accent_hover="#A80000",
    accent_pressed="#8C0000",
    accent_soft="#FBEAEA",
    accent_border="#EFB9B9",
    on_accent="#FFFFFF",
    success="#0D7C56",
    success_soft="#E4F5EE",
    warning="#9B6100",
    warning_soft="#FDF3E2",
    danger="#C0392B",
    danger_soft="#FCEBE9",
    info="#2461E6",
    info_soft="#E8EEFD",
)

PALETTES: dict[str, Palette] = {"dark": DARK, "light": LIGHT}
DEFAULT_MODE = "dark"

# --------------------------------------------------------------- espacamento
# Escala de 4px. Use SPACE[index] em vez de numeros soltos: mantem o ritmo
# vertical e horizontal igual em todas as telas.
SPACE = (0, 4, 8, 12, 16, 20, 24, 32, 40, 48)
GAP_XS, GAP_SM, GAP_MD, GAP_LG, GAP_XL = 4, 8, 12, 16, 24

# ------------------------------------------------------------------- raios
RADIUS_SM = 6
RADIUS = 8
RADIUS_MD = 10
RADIUS_LG = 14

# --------------------------------------------------------------- tipografia
# Tamanhos em px. A hierarquia e curta de proposito: display -> titulo ->
# subtitulo -> corpo -> legenda. Peso e cor carregam a enfase, nao o tamanho.
FONT_DISPLAY = 28
FONT_H1 = 22
FONT_H2 = 17
FONT_H3 = 14
FONT_BODY = 13
FONT_SMALL = 12
FONT_CAPTION = 11

# ------------------------------------------------------------------ metricas
SIDEBAR_WIDTH = 248
HEADER_HEIGHT = 76
