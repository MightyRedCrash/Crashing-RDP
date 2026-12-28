"""Dynamic multi-theme design system (Dark, Light, Matrix, Sci-Fi) + Accent focus colors."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication


ACCENT_PRESETS: dict[str, dict[str, str]] = {
    "blue": {
        "label": "Azul original",
        "accent": "#6366F1",
        "hover": "#7578F6",
        "border": "#818CF8",
        "soft": "rgba(99, 102, 241, 0.16)",
        "soft_border": "rgba(99, 102, 241, 0.45)",
        "pill_text_dark": "#C7D2FE",
        "pill_text_light": "#3730A3",
        "on_accent": "#FFFFFF",
        "swatch": "#6366F1",
    },
    "green": {
        "label": "Verde",
        "accent": "#10B981",
        "hover": "#22C55E",
        "border": "#34D399",
        "soft": "rgba(16, 185, 129, 0.16)",
        "soft_border": "rgba(16, 185, 129, 0.48)",
        "pill_text_dark": "#A7F3D0",
        "pill_text_light": "#065F46",
        "on_accent": "#FFFFFF",
        "swatch": "#22C55E",
    },
    "red": {
        "label": "Rojo",
        "accent": "#EF4444",
        "hover": "#F87171",
        "border": "#FCA5A5",
        "soft": "rgba(239, 68, 68, 0.16)",
        "soft_border": "rgba(239, 68, 68, 0.48)",
        "pill_text_dark": "#FECACA",
        "pill_text_light": "#991B1B",
        "on_accent": "#FFFFFF",
        "swatch": "#EF4444",
    },
    "yellow": {
        "label": "Amarillo",
        "accent": "#EAB308",
        "hover": "#FACC15",
        "border": "#FDE047",
        "soft": "rgba(234, 179, 8, 0.18)",
        "soft_border": "rgba(234, 179, 8, 0.52)",
        "pill_text_dark": "#FEF08A",
        "pill_text_light": "#854D0E",
        "on_accent": "#0B0D12",
        "swatch": "#EAB308",
    },
    "magenta": {
        "label": "Magenta",
        "accent": "#E11D9A",
        "hover": "#F43FB5",
        "border": "#F973D1",
        "soft": "rgba(225, 29, 154, 0.18)",
        "soft_border": "rgba(244, 63, 181, 0.52)",
        "pill_text_dark": "#FBCFE8",
        "pill_text_light": "#831843",
        "on_accent": "#FFFFFF",
        "swatch": "#E11D9A",
    },
}

THEME_PRESETS: dict[str, dict[str, str]] = {
    "dark": {
        "label": "Default",
        "icon": "moon",
        "is_light": "0",
        "supports_accent": "1",
        "font": '"-apple-system", "SF Pro Display", "Segoe UI Variable", "Segoe UI", "Inter", "Ubuntu", "Noto Sans", sans-serif',
        "radius_card": "14px",
        "radius_ctrl": "8px",
        "BG_BASE": "#0B0D12",
        "BG_SIDEBAR": "#0E1118",
        "BG_TITLEBAR": "#0D1017",
        "BG_SURFACE": "#131722",
        "BG_CARD_HOVER": "#161B28",
        "BG_ELEVATED": "#1A2030",
        "BG_HOVER": "#1E2538",
        "BG_ACTIVE": "#222A40",
        "BG_PLOT": "#0D111A",
        "BG_CONSOLE": "#090B10",
        "BG_TABLE_ALT": "#10141E",
        "TRACK_BG": "#1F2638",
        "GRID_LINE": "#1F2636",
        "BORDER": "#232A3B",
        "BORDER_SUBTLE": "#1A202E",
        "BORDER_STRONG": "#323C54",
        "TEXT_PRIMARY": "#F1F5F9",
        "TEXT_SECONDARY": "#94A3B8",
        "TEXT_MUTED": "#64748B",
        "CYAN": "#38BDF8",
        "TX_COLOR": "#A855F7",
        "SUCCESS": "#22C55E",
        "WARNING": "#F59E0B",
        "DANGER": "#EF4444",
        "SCROLL_HANDLE": "#2A3247",
        "SCROLL_HOVER": "#3E4968",
    },
    "matrix": {
        "label": "Retro",
        "icon": "terminal",
        "is_light": "0",
        "supports_accent": "0",
        "font": '"SF Mono", "JetBrains Mono", "Cascadia Mono", "Consolas", "Ubuntu Mono", "DejaVu Sans Mono", monospace',
        "radius_card": "4px",
        "radius_ctrl": "3px",
        "BG_BASE": "#020804",
        "BG_SIDEBAR": "#041007",
        "BG_TITLEBAR": "#030D05",
        "BG_SURFACE": "#06150A",
        "BG_CARD_HOVER": "#092010",
        "BG_ELEVATED": "#0A2412",
        "BG_HOVER": "#0E3319",
        "BG_ACTIVE": "#0D3B1B",
        "BG_PLOT": "#020A04",
        "BG_CONSOLE": "#010502",
        "BG_TABLE_ALT": "#041108",
        "TRACK_BG": "#0D2B15",
        "GRID_LINE": "#0E3118",
        "BORDER": "#14532D",
        "BORDER_SUBTLE": "#0D361C",
        "BORDER_STRONG": "#22C55E",
        "TEXT_PRIMARY": "#4ADE80",
        "TEXT_SECONDARY": "#22C55E",
        "TEXT_MUTED": "#15803D",
        "ACCENT": "#22C55E",
        "ACCENT_HOVER": "#4ADE80",
        "ACCENT_BORDER": "#4ADE80",
        "ACCENT_SOFT": "rgba(34, 197, 94, 0.18)",
        "ACCENT_SOFT_BORDER": "rgba(74, 222, 128, 0.55)",
        "PILL_TEXT": "#86EFAC",
        "ON_ACCENT": "#020804",
        "CYAN": "#39FF14",
        "TX_COLOR": "#10B981",
        "SUCCESS": "#4ADE80",
        "WARNING": "#A3E635",
        "DANGER": "#F43F5E",
        "SCROLL_HANDLE": "#14532D",
        "SCROLL_HOVER": "#22C55E",
    },
    "scifi": {
        "label": "Aero",
        "icon": "zap",
        "is_light": "0",
        "is_aero": "1",
        "supports_accent": "0",
        "font": '"-apple-system", "SF Pro Display", "Segoe UI Variable", "Segoe UI", "Inter", "Ubuntu", "Noto Sans", sans-serif',
        "radius_card": "12px",
        "radius_ctrl": "8px",
        "BG_BASE": "#072038",
        "BG_SIDEBAR": "rgba(10, 44, 76, 0.72)",
        "BG_TITLEBAR": "rgba(12, 54, 92, 0.78)",
        "BG_SURFACE": "rgba(16, 62, 102, 0.62)",
        "BG_CARD_HOVER": "rgba(24, 82, 132, 0.72)",
        "BG_ELEVATED": "rgba(22, 78, 126, 0.68)",
        "BG_HOVER": "rgba(38, 115, 178, 0.76)",
        "BG_ACTIVE": "rgba(32, 136, 206, 0.44)",
        "BG_PLOT": "#05192D",
        "BG_CONSOLE": "#041424",
        "BG_TABLE_ALT": "rgba(10, 46, 78, 0.55)",
        "TRACK_BG": "#0D3B60",
        "GRID_LINE": "#14517D",
        "BORDER": "rgba(155, 232, 255, 0.34)",
        "BORDER_SUBTLE": "rgba(155, 232, 255, 0.18)",
        "BORDER_STRONG": "rgba(186, 243, 255, 0.62)",
        "TEXT_PRIMARY": "#F0FAFF",
        "TEXT_SECONDARY": "#B8E6FF",
        "TEXT_MUTED": "#74B8DC",
        "ACCENT": "#0EA5E9",
        "ACCENT_HOVER": "#38BDF8",
        "ACCENT_BORDER": "#BAE6FD",
        "ACCENT_SOFT": "rgba(56, 189, 248, 0.24)",
        "ACCENT_SOFT_BORDER": "rgba(125, 211, 252, 0.65)",
        "PILL_TEXT": "#E0F7FF",
        "ON_ACCENT": "#FFFFFF",
        "CYAN": "#38E8FF",
        "TX_COLOR": "#34F5C5",
        "SUCCESS": "#34D399",
        "WARNING": "#FCD34D",
        "DANGER": "#FB7185",
        "SCROLL_HANDLE": "rgba(125, 211, 252, 0.38)",
        "SCROLL_HOVER": "rgba(186, 230, 253, 0.68)",
    },
    "portal2": {
        "label": "Aperture",
        "icon": "portal",
        "is_light": "0",
        "is_aero": "0",
        "supports_accent": "0",
        "font": '"-apple-system", "SF Pro Display", "Segoe UI Variable", "Segoe UI", "Inter", "Ubuntu", "Noto Sans", sans-serif',
        "radius_card": "5px",
        "radius_ctrl": "4px",
        "BG_BASE": "#13171D",
        "BG_SIDEBAR": "#181E26",
        "BG_TITLEBAR": "#161C23",
        "BG_SURFACE": "#1D242E",
        "BG_CARD_HOVER": "#232C38",
        "BG_ELEVATED": "#26303D",
        "BG_HOVER": "#2F3B4A",
        "BG_ACTIVE": "rgba(0, 168, 255, 0.18)",
        "BG_PLOT": "#10141A",
        "BG_CONSOLE": "#0E1217",
        "BG_TABLE_ALT": "#181F28",
        "TRACK_BG": "#2A3544",
        "GRID_LINE": "#2B3645",
        "BORDER": "#334152",
        "BORDER_SUBTLE": "#26313F",
        "BORDER_STRONG": "#00A8FF",
        "TEXT_PRIMARY": "#EDF4FA",
        "TEXT_SECONDARY": "#A9BBCB",
        "TEXT_MUTED": "#708499",
        "ACCENT": "#0095E8",
        "ACCENT_HOVER": "#14AEFF",
        "ACCENT_BORDER": "#5CC8FF",
        "ACCENT_SOFT": "rgba(0, 168, 255, 0.18)",
        "ACCENT_SOFT_BORDER": "rgba(0, 168, 255, 0.56)",
        "PILL_TEXT": "#99DDFF",
        "ON_ACCENT": "#FFFFFF",
        "CYAN": "#00C2FF",
        "TX_COLOR": "#FF7A00",
        "SUCCESS": "#22C55E",
        "WARNING": "#FF7A00",
        "DANGER": "#EF4444",
        "SCROLL_HANDLE": "#364659",
        "SCROLL_HOVER": "#FF7A00",
    },
    "black_mesa": {
        "label": "Black Mesa",
        "icon": "lambda",
        "is_light": "0",
        "is_aero": "0",
        "supports_accent": "0",
        "font": '"Bahnschrift", "Segoe UI Variable", "Segoe UI", "Inter", sans-serif',
        "radius_card": "4px",
        "radius_ctrl": "3px",
        "BG_BASE": "#11100E",
        "BG_SIDEBAR": "#161411",
        "BG_TITLEBAR": "#14120F",
        "BG_SURFACE": "#1C1915",
        "BG_CARD_HOVER": "#25211B",
        "BG_ELEVATED": "#27231C",
        "BG_HOVER": "#332D24",
        "BG_ACTIVE": "rgba(249, 115, 22, 0.22)",
        "BG_PLOT": "#0D0C0A",
        "BG_CONSOLE": "#0A0908",
        "BG_TABLE_ALT": "#171511",
        "TRACK_BG": "#2C2720",
        "GRID_LINE": "#2E2820",
        "BORDER": "#3D352B",
        "BORDER_SUBTLE": "#29241D",
        "BORDER_STRONG": "#F97316",
        "TEXT_PRIMARY": "#F5EFE6",
        "TEXT_SECONDARY": "#C4B7A6",
        "TEXT_MUTED": "#857867",
        "ACCENT": "#F97316",
        "ACCENT_HOVER": "#FB923C",
        "ACCENT_BORDER": "#FDBA74",
        "ACCENT_SOFT": "rgba(249, 115, 22, 0.20)",
        "ACCENT_SOFT_BORDER": "rgba(251, 146, 60, 0.60)",
        "PILL_TEXT": "#FED7AA",
        "ON_ACCENT": "#110B04",
        "CYAN": "#FACC15",
        "TX_COLOR": "#FB923C",
        "SUCCESS": "#4ADE80",
        "WARNING": "#FACC15",
        "DANGER": "#EF4444",
        "SCROLL_HANDLE": "#4A4034",
        "SCROLL_HOVER": "#F97316",
    },
    "older_brother": {
        "label": "Dark OBC",
        "icon": "disc",
        "is_light": "0",
        "is_aero": "0",
        "is_dark_aero": "1",
        "supports_accent": "0",
        "font": '"-apple-system", "SF Pro Display", "Segoe UI Variable", "Segoe UI", "Inter", sans-serif',
        "radius_card": "10px",
        "radius_ctrl": "6px",
        "BG_BASE": "#070A0E",
        "BG_SIDEBAR": "rgba(11, 15, 21, 0.72)",
        "BG_TITLEBAR": "rgba(14, 19, 26, 0.78)",
        "BG_SURFACE": "rgba(17, 23, 31, 0.64)",
        "BG_CARD_HOVER": "rgba(24, 33, 44, 0.76)",
        "BG_ELEVATED": "rgba(25, 34, 46, 0.70)",
        "BG_HOVER": "rgba(36, 49, 64, 0.80)",
        "BG_ACTIVE": "rgba(118, 224, 29, 0.20)",
        "BG_PLOT": "#06090D",
        "BG_CONSOLE": "#05070A",
        "BG_TABLE_ALT": "rgba(13, 18, 25, 0.75)",
        "TRACK_BG": "#18222E",
        "GRID_LINE": "#1D2A38",
        "BORDER": "rgba(155, 180, 200, 0.28)",
        "BORDER_SUBTLE": "rgba(145, 170, 192, 0.15)",
        "BORDER_STRONG": "rgba(132, 235, 45, 0.65)",
        "TEXT_PRIMARY": "#ECF3F8",
        "TEXT_SECONDARY": "#9EB2C4",
        "TEXT_MUTED": "#62778A",
        "ACCENT": "#65D61E",
        "ACCENT_HOVER": "#84EE3E",
        "ACCENT_BORDER": "#BEF264",
        "ACCENT_SOFT": "rgba(101, 214, 30, 0.20)",
        "ACCENT_SOFT_BORDER": "rgba(132, 238, 62, 0.58)",
        "PILL_TEXT": "#D9F99D",
        "ON_ACCENT": "#060A04",
        "CYAN": "#38BDF8",
        "TX_COLOR": "#A3E635",
        "SUCCESS": "#76E01D",
        "WARNING": "#FACC15",
        "DANGER": "#EF4444",
        "SCROLL_HANDLE": "rgba(148, 175, 198, 0.32)",
        "SCROLL_HOVER": "rgba(132, 238, 62, 0.65)",
    },
    "vapewave": {
        "label": "Vape VI",
        "icon": "wave",
        "is_light": "0",
        "is_aero": "0",
        "supports_accent": "0",
        "font": '"-apple-system", "SF Pro Display", "Segoe UI Variable", "Segoe UI", "Inter", sans-serif',
        "radius_card": "12px",
        "radius_ctrl": "8px",
        "BG_BASE": "#110524",
        "BG_SIDEBAR": "#170830",
        "BG_TITLEBAR": "#14062A",
        "BG_SURFACE": "#1E0B3D",
        "BG_CARD_HOVER": "#281050",
        "BG_ELEVATED": "#2A1254",
        "BG_HOVER": "#38196E",
        "BG_ACTIVE": "rgba(255, 42, 133, 0.24)",
        "BG_PLOT": "#0D031D",
        "BG_CONSOLE": "#0A0217",
        "BG_TABLE_ALT": "#180933",
        "TRACK_BG": "#311461",
        "GRID_LINE": "#351766",
        "BORDER": "#4B1E8A",
        "BORDER_SUBTLE": "#331461",
        "BORDER_STRONG": "#00F0FF",
        "TEXT_PRIMARY": "#FFF0FA",
        "TEXT_SECONDARY": "#E2B2FF",
        "TEXT_MUTED": "#9D6BC9",
        "ACCENT": "#FF2A85",
        "ACCENT_HOVER": "#FF56A1",
        "ACCENT_BORDER": "#FF8CC2",
        "ACCENT_SOFT": "rgba(255, 42, 133, 0.22)",
        "ACCENT_SOFT_BORDER": "rgba(0, 240, 255, 0.62)",
        "PILL_TEXT": "#99FAFF",
        "ON_ACCENT": "#FFFFFF",
        "CYAN": "#00F0FF",
        "TX_COLOR": "#FFD319",
        "SUCCESS": "#05FFA1",
        "WARNING": "#FFD319",
        "DANGER": "#FF2A55",
        "SCROLL_HANDLE": "#56239E",
        "SCROLL_HOVER": "#FF2A85",
    },
    "frost_throne": {
        "label": "Frost Throne",
        "icon": "snowflake",
        "is_light": "0",
        "is_aero": "0",
        "is_frost": "1",
        "supports_accent": "0",
        "font": '"Georgia", "Palatino Linotype", "Book Antiqua", "Cambria", "Segoe UI", serif',
        "radius_card": "8px",
        "radius_ctrl": "5px",
        "BG_BASE": "#060D17",
        "BG_SIDEBAR": "#091322",
        "BG_TITLEBAR": "#081220",
        "BG_SURFACE": "#0E1D31",
        "BG_CARD_HOVER": "#142944",
        "BG_ELEVATED": "#152B47",
        "BG_HOVER": "#1C385B",
        "BG_ACTIVE": "rgba(56, 217, 255, 0.20)",
        "BG_PLOT": "#050B14",
        "BG_CONSOLE": "#040911",
        "BG_TABLE_ALT": "#0A1728",
        "TRACK_BG": "#162C47",
        "GRID_LINE": "#193354",
        "BORDER": "#254B73",
        "BORDER_SUBTLE": "#173150",
        "BORDER_STRONG": "#5CE1FF",
        "TEXT_PRIMARY": "#EAF8FF",
        "TEXT_SECONDARY": "#A8D5F0",
        "TEXT_MUTED": "#638EB0",
        "ACCENT": "#29C8F5",
        "ACCENT_HOVER": "#5CE1FF",
        "ACCENT_BORDER": "#A5F3FC",
        "ACCENT_SOFT": "rgba(41, 200, 245, 0.20)",
        "ACCENT_SOFT_BORDER": "rgba(92, 225, 255, 0.62)",
        "PILL_TEXT": "#CFFAFE",
        "ON_ACCENT": "#04111D",
        "CYAN": "#67E8F9",
        "TX_COLOR": "#93C5FD",
        "SUCCESS": "#34D399",
        "WARNING": "#FDE047",
        "DANGER": "#F87171",
        "SCROLL_HANDLE": "#254B73",
        "SCROLL_HOVER": "#5CE1FF",
    },
}

# Ordered top-level theme groups for the dropdown:
# Default - Valves - Retro - 2007 - Vape VI - Frost Throne
THEME_GROUPS: list[dict] = [
    {
        "id": "default",
        "label": "Default",
        "icon": "moon",
        "styles": ["dark"],
        "default_style": "dark",
    },
    {
        "id": "valves",
        "label": "Valves",
        "icon": "portal",
        "styles": ["portal2", "black_mesa"],
        "default_style": "portal2",
    },
    {
        "id": "retro",
        "label": "Retro",
        "icon": "terminal",
        "styles": ["matrix"],
        "default_style": "matrix",
    },
    {
        "id": "2007",
        "label": "2007",
        "icon": "zap",
        "styles": ["scifi", "older_brother"],
        "default_style": "scifi",
    },
    {
        "id": "vapewave",
        "label": "Vape VI",
        "icon": "wave",
        "styles": ["vapewave"],
        "default_style": "vapewave",
    },
    {
        "id": "frost_throne",
        "label": "Frost Throne",
        "icon": "snowflake",
        "styles": ["frost_throne"],
        "default_style": "frost_throne",
    },
]


def get_theme_group(theme_id: str) -> dict:
    for grp in THEME_GROUPS:
        if theme_id in grp["styles"]:
            return grp
    return THEME_GROUPS[0]


class Colors:
    CURRENT_THEME = "dark"
    CURRENT_ACCENT = "blue"
    IS_LIGHT = False
    IS_AERO = False
    IS_DARK_AERO = False
    IS_FROST = False
    SUPPORTS_ACCENT = True
    FONT_FAMILY = '"Segoe UI Variable", "Segoe UI", "Inter", sans-serif'
    RADIUS_CARD = "14px"
    RADIUS_CTRL = "8px"

    BG_BASE = "#0B0D12"
    BG_SIDEBAR = "#0E1118"
    BG_TITLEBAR = "#0D1017"
    BG_SURFACE = "#131722"
    BG_CARD_HOVER = "#161B28"
    BG_ELEVATED = "#1A2030"
    BG_HOVER = "#1E2538"
    BG_ACTIVE = "#222A40"
    BG_PLOT = "#0D111A"
    BG_CONSOLE = "#090B10"
    BG_TABLE_ALT = "#10141E"
    TRACK_BG = "#1F2638"
    GRID_LINE = "#1F2636"

    BORDER = "#232A3B"
    BORDER_SUBTLE = "#1A202E"
    BORDER_STRONG = "#323C54"

    TEXT_PRIMARY = "#F1F5F9"
    TEXT_SECONDARY = "#94A3B8"
    TEXT_MUTED = "#64748B"

    ACCENT = "#6366F1"
    ACCENT_HOVER = "#7578F6"
    ACCENT_BORDER = "#818CF8"
    ACCENT_SOFT = "rgba(99, 102, 241, 0.16)"
    ACCENT_SOFT_BORDER = "rgba(99, 102, 241, 0.45)"
    PILL_TEXT = "#C7D2FE"
    ON_ACCENT = "#FFFFFF"

    CYAN = "#38BDF8"
    TX_COLOR = "#A855F7"
    CYAN_SOFT = "rgba(56, 189, 248, 0.14)"

    SUCCESS = "#22C55E"
    SUCCESS_SOFT = "rgba(34, 197, 94, 0.15)"
    WARNING = "#F59E0B"
    WARNING_SOFT = "rgba(245, 158, 11, 0.15)"
    DANGER = "#EF4444"
    DANGER_SOFT = "rgba(239, 68, 68, 0.15)"

    SCROLL_HANDLE = "#2A3247"
    SCROLL_HOVER = "#3E4968"


_SVG_PATHS: dict[str, str] = {
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "sidebar": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/>',
    "grid": '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    "monitor": '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
    "star": '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    "star_filled": '<polygon fill="currentColor" points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    "activity": '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "cpu": '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>',
    "server": '<rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><line x1="6" y1="6" x2="6.01" y2="6"/><line x1="6" y1="18" x2="6.01" y2="18"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-2.64-6.36"/><polyline points="21 3 21 9 15 9"/>',
    "win_update": '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/>',
    "play": '<polygon fill="currentColor" points="6 4 20 12 6 20 6 4"/>',
    "stop": '<rect fill="currentColor" x="5" y="5" width="14" height="14" rx="2"/>',
    "edit": '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    "trash": '<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    "camera": '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
    "maximize": '<path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/>',
    "minimize": '<path d="M5 12h14"/>',
    "close": '<path d="M18 6 6 18M6 6l12 12"/>',
    "external": '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
    "zap": '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
    "harddrive": '<line x1="22" y1="12" x2="2" y2="12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/><line x1="6" y1="16" x2="6.01" y2="16"/><line x1="10" y1="16" x2="10.01" y2="16"/>',
    "lock": '<rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "terminal": '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
    "plug": '<path d="M12 22v-5"/><path d="M9 8V2"/><path d="M15 8V2"/><path d="M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z"/>',
    "chevron_down": '<polyline points="6 9 12 15 18 9"/>',
    "chevron_right": '<polyline points="9 18 15 12 9 6"/>',
    "chevron_left": '<polyline points="15 18 9 12 15 6"/>',
    "layout": '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M9 21V9"/>',
    "pin": '<path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/>',
    "moon": '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><polyline points="12 7 12 12 15 14"/>',
    "portal": '<circle cx="12" cy="12" r="9"/><path d="M12 3v4.5M19.8 7.5l-3.9 2.25M19.8 16.5l-3.9-2.25M12 21v-4.5M4.2 16.5l3.9-2.25M4.2 7.5l3.9 2.25"/><circle cx="12" cy="12" r="3.2"/>',
    "notepad": '<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><rect x="8" y="2" width="8" height="4" rx="1"/><path d="M8 11h8M8 15h6"/>',
    "copy": '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    "keyboard": '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h.01M10 9h.01M14 9h.01M18 9h.01M6 13h.01M10 13h.01M14 13h.01M18 13h.01M8 16h8"/>',
    "disc": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="3"/><path d="M7 7l2.5 2.5M14.5 14.5L17 17"/>',
    "wave": '<path d="M2 13c2.5-4 5-4 7.5 0s5 4 7.5 0 3.5-3 5-1"/><path d="M2 18h20"/><circle cx="12" cy="7" r="3.5"/>',
    "lambda": '<circle cx="12" cy="12" r="9.5"/><path d="M8.5 7.5h2.2l4.8 9.2h1.3M11.6 11.7L8.2 16.7"/>',
    "snowflake": '<line x1="12" y1="2" x2="12" y2="22"/><line x1="2" y1="12" x2="22" y2="12"/><line x1="4.9" y1="4.9" x2="19.1" y2="19.1"/><line x1="19.1" y1="4.9" x2="4.9" y2="19.1"/><polyline points="10 4 12 6 14 4"/><polyline points="10 20 12 18 14 20"/><polyline points="4 10 6 12 4 14"/><polyline points="20 10 18 12 20 14"/>',
    "book": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/><path d="M9 7h7M9 11h5"/>',
    "zzz_off": (
        '<path d="M3.2 4.0h6.4l-6.4 7.0h6.4" stroke-width="1.85"/>'
        '<path d="M10.2 9.8h4.8l-4.8 5.2h4.8" stroke-width="1.65"/>'
        '<path d="M15.8 14.8h3.8l-3.8 4.0h3.8" stroke-width="1.5"/>'
        '<line x1="3" y1="21" x2="21" y2="3" stroke-width="2.1"/>'
    ),
    "minimize_suspend": (
        '<rect x="3" y="4" width="18" height="14" rx="2"/>'
        '<path d="M12 8v5"/><polyline points="9.5 11 12 13.5 14.5 11"/>'
        '<line x1="7" y1="21" x2="17" y2="21"/>'
    ),
    "tag": '<path d="M20.59 13.41 13.42 20.58a2 2 0 0 1-2.83 0L2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><line x1="7" y1="7" x2="7.01" y2="7"/>',
    "info": '<circle cx="12" cy="12" r="9.5"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>',
    "alert_excl": (
        '<rect x="3" y="3" width="18" height="18" rx="4.5" stroke-width="1.85"/>'
        '<line x1="12" y1="7" x2="12" y2="13.2" stroke-width="2.4"/>'
        '<circle cx="12" cy="16.8" r="1.35" fill="currentColor" stroke="none"/>'
    ),
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "dot": '<circle cx="12" cy="12" r="6" fill="currentColor"/>',
    "dots": '<circle cx="12" cy="5" r="1.5" fill="currentColor"/><circle cx="12" cy="12" r="1.5" fill="currentColor"/><circle cx="12" cy="19" r="1.5" fill="currentColor"/>',
    "transfer": '<path d="M17 3l4 4-4 4"/><path d="M3 7h18"/><path d="M7 21l-4-4 4-4"/><path d="M21 17H3"/>',
}

_ICON_CACHE: dict[tuple[str, str, int], QIcon] = {}
_PIXMAP_CACHE: dict[tuple[str, str, int], QPixmap] = {}
_QSS_CACHE: dict[tuple[str, str], str] = {}


def svg_pixmap(name: str, color: str = "", size: int = 18) -> QPixmap:
    col = color or Colors.TEXT_PRIMARY
    key = (name, col, size)
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None:
        return cached
    inner = _SVG_PATHS.get(name, _SVG_PATHS["server"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{col}" stroke-width="1.85" '
        f'stroke-linecap="round" stroke-linejoin="round" style="color:{col}">'
        f"{inner}</svg>"
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, size * dpr, size * dpr))
    painter.end()
    pm.setDevicePixelRatio(dpr)
    _PIXMAP_CACHE[key] = pm
    return pm


def svg_icon(name: str, color: str = "", size: int = 18) -> QIcon:
    col = color or Colors.TEXT_PRIMARY
    key = (name, col, size)
    cached = _ICON_CACHE.get(key)
    if cached is None:
        cached = QIcon(svg_pixmap(name, col, size))
        _ICON_CACHE[key] = cached
    return cached


def build_themed_logo_svg() -> str:
    """Generates the Crashing-RDP vector logo dynamically styled for the active theme & accent."""
    tid = Colors.CURRENT_THEME
    if tid == "matrix":
        bg, g1, g2, pulse, rx = "#041208", "#22C55E", "#4ADE80", "#39FF14", "5"
        gloss = ""
    elif tid == "scifi":
        bg, g1, g2, pulse, rx = "#072847", "#38BDF8", "#BAE6FD", "#38E8FF", "14"
        gloss = '<path d="M6 18C6 10 12 6 18 6h28c6 0 12 4 12 12v10H6V18z" fill="#FFFFFF" fill-opacity="0.16"/>'
    elif tid == "portal2":
        bg, g1, g2, pulse, rx = "#161C24", "#00A8FF", "#FF7A00", "#00C2FF", "7"
        gloss = ""
    elif tid == "black_mesa":
        bg, g1, g2, pulse, rx = "#16130F", "#F97316", "#FACC15", "#FB923C", "6"
        gloss = ""
    elif tid == "older_brother":
        bg, g1, g2, pulse, rx = "#0A1017", Colors.ACCENT, Colors.ACCENT_HOVER, Colors.ACCENT_BORDER, "12"
        gloss = '<path d="M6 16C6 10 11 6 17 6h30c6 0 11 4 11 10v13H6V16z" fill="#DCEEFF" fill-opacity="0.14"/>'
    elif tid == "vapewave":
        bg, g1, g2, pulse, rx = "#160630", "#FF2A85", "#00F0FF", "#FFD319", "14"
        gloss = '<line x1="12" y1="53" x2="52" y2="53" stroke="#FF2A85" stroke-width="1.6" stroke-opacity="0.55"/>'
    elif tid == "frost_throne":
        bg, g1, g2, pulse, rx = "#071526", "#29C8F5", "#A5F3FC", "#7DD3FC", "9"
        gloss = '<path d="M6 16L16 6h32l10 10v8H6v-8z" fill="#BAE6FD" fill-opacity="0.14"/>'
    else:
        bg, g1, g2, pulse, rx = "#131722", Colors.ACCENT, Colors.CYAN, Colors.CYAN, "14"
        gloss = ""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{g1}"/>
      <stop offset="100%" stop-color="{g2}"/>
    </linearGradient>
  </defs>
  <rect x="4" y="4" width="56" height="56" rx="{rx}" fill="{bg}" stroke="url(#g)" stroke-width="3.2"/>
  {gloss}
  <rect x="14" y="16" width="36" height="24" rx="4" fill="none" stroke="url(#g)" stroke-width="3.4"/>
  <path d="M24 48h16M32 40v8" stroke="url(#g)" stroke-width="3.4" stroke-linecap="round"/>
  <polyline points="21 29 27 29 30 22 34 34 37 27 43 27" fill="none" stroke="{pulse}" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""


def build_themed_logo_pixmap(size: int = 20) -> QPixmap:
    """Renders the themed Crashing-RDP logo at crisp 2x HiDPI resolution."""
    svg = build_themed_logo_svg()
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def build_app_icon() -> QIcon:
    """Builds the multi-resolution Crashing-RDP icon dynamically adapted to the active theme."""
    svg = build_themed_logo_svg()
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(sz, sz)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(p, QRectF(0, 0, sz, sz))
        p.end()
        icon.addPixmap(pm)
    return icon


# Custom geometric chamfered-rounded wordmark glyphs inspired by the user's "mastermind" reference.
# Coordinate system: y = 0 (ascender cap) .. 100 (flat baseline), x-height = 14..100, zero descenders.
# Format: char -> (advance_width, [outer_polygon, ...hole_polygons]) rendered with fill-rule="evenodd".
_WORDMARK_GLYPHS: dict[str, tuple[float, list[list[tuple[float, float]]]]] = {
    "C": (
        78.0,
        [
            [
                (18, 12), (76, 12), (76, 36), (30, 36), (26, 40), (26, 72),
                (30, 76), (76, 76), (76, 100), (18, 100), (0, 82), (0, 30),
            ]
        ],
    ),
    "r": (
        64.0,
        [
            [
                (18, 14), (62, 14), (62, 38), (32, 38), (26, 44), (26, 100),
                (0, 100), (0, 32),
            ]
        ],
    ),
    "a": (
        82.0,
        [
            [
                (20, 14), (62, 14), (80, 32), (82, 100), (55, 100), (55, 76),
                (27, 76), (27, 100), (0, 100), (2, 32),
            ],
            [(30, 36), (52, 36), (52, 54), (30, 54)],
        ],
    ),
    "s": (
        78.0,
        [
            [
                (18, 14), (76, 14), (76, 36), (26, 36), (26, 46), (62, 46),
                (78, 62), (78, 84), (62, 100), (2, 100), (2, 78), (52, 78),
                (52, 68), (16, 68), (0, 52), (0, 30),
            ]
        ],
    ),
    "h": (
        82.0,
        [
            [
                (0, 2), (26, 2), (26, 14), (64, 14), (82, 32), (82, 100),
                (56, 100), (56, 40), (26, 40), (26, 100), (0, 100),
            ]
        ],
    ),
    "i": (
        34.0,
        [
            [
                (3, 14), (29, 14), (29, 49), (32, 55), (32, 100), (5, 100),
                (5, 62), (3, 55),
            ]
        ],
    ),
    "n": (
        82.0,
        [
            [
                (18, 14), (64, 14), (82, 32), (82, 100), (55, 100), (55, 42),
                (49, 36), (33, 36), (27, 42), (27, 100), (0, 100), (0, 32),
            ]
        ],
    ),
    "g": (
        82.0,
        [
            [
                (18, 14), (80, 14), (80, 36), (30, 36), (26, 40), (26, 74),
                (30, 78), (56, 78), (56, 66), (40, 66), (40, 48), (82, 48),
                (82, 82), (64, 100), (18, 100), (0, 82), (0, 32),
            ]
        ],
    ),
    "-": (
        46.0,
        [
            [
                (8, 48), (38, 48), (44, 54), (44, 62), (38, 68), (8, 68),
                (2, 62), (2, 54),
            ]
        ],
    ),
    "R": (
        82.0,
        [
            [
                (0, 12), (64, 12), (82, 30), (82, 48), (66, 60), (82, 74),
                (82, 100), (55, 100), (55, 78), (47, 70), (26, 70), (26, 100),
                (0, 100),
            ],
            [(26, 33), (53, 33), (56, 36), (56, 46), (53, 49), (26, 49)],
        ],
    ),
    "D": (
        82.0,
        [
            [(0, 12), (62, 12), (82, 32), (82, 80), (62, 100), (0, 100)],
            [(26, 36), (49, 36), (56, 43), (56, 69), (49, 76), (26, 76)],
        ],
    ),
    "P": (
        78.0,
        [
            [(0, 12), (60, 12), (78, 30), (78, 52), (60, 70), (26, 70), (26, 100), (0, 100)],
            [(26, 34), (49, 34), (52, 37), (52, 45), (49, 48), (26, 48)],
        ],
    ),
    "u": (
        82.0,
        [
            [
                (0, 14), (27, 14), (27, 72), (33, 78), (49, 78), (55, 72),
                (55, 14), (82, 14), (82, 82), (64, 100), (18, 100), (0, 82),
            ]
        ],
    ),
    "t": (
        64.0,
        [
            [
                (10, 0), (36, 0), (36, 14), (62, 14), (62, 36), (36, 36),
                (36, 74), (40, 78), (64, 78), (64, 100), (26, 100), (10, 84),
                (10, 36), (0, 36), (0, 14), (10, 14),
            ]
        ],
    ),
}


def _rounded_poly_svg_d(
    points: list[tuple[float, float]],
    offset_x: float = 0.0,
    radius: float = 4.0,
) -> str:
    """Converts a closed polygon into smooth SVG M/L/Q/Z path commands with rounded vertices."""
    n = len(points)
    if n < 3:
        return ""
    parts: list[str] = []
    for i in range(n):
        prev_pt = points[(i - 1) % n]
        cur_pt = points[i]
        next_pt = points[(i + 1) % n]

        v1x, v1y = prev_pt[0] - cur_pt[0], prev_pt[1] - cur_pt[1]
        v2x, v2y = next_pt[0] - cur_pt[0], next_pt[1] - cur_pt[1]
        l1 = (v1x * v1x + v1y * v1y) ** 0.5
        l2 = (v2x * v2x + v2y * v2y) ** 0.5
        if l1 < 1e-4 or l2 < 1e-4:
            continue
        r = min(radius, l1 * 0.42, l2 * 0.42)
        p1x = cur_pt[0] + (v1x / l1) * r + offset_x
        p1y = cur_pt[1] + (v1y / l1) * r
        cpx = cur_pt[0] + offset_x
        cpy = cur_pt[1]
        p2x = cur_pt[0] + (v2x / l2) * r + offset_x
        p2y = cur_pt[1] + (v2y / l2) * r

        if i == 0:
            parts.append(f"M{p1x:.2f},{p1y:.2f}")
        else:
            parts.append(f"L{p1x:.2f},{p1y:.2f}")
        parts.append(f"Q{cpx:.2f},{cpy:.2f} {p2x:.2f},{p2y:.2f}")
    parts.append("Z")
    return " ".join(parts)


def _theme_wordmark_colors(
    theme_id: str | None = None,
) -> tuple[str, str, str, str, str]:
    """Returns (primary_fg, accent_start, accent_end, rust_start, rust_end) for the theme."""
    tid = theme_id or Colors.CURRENT_THEME
    if tid == "matrix":
        return "#ECFDF5", "#22C55E", "#39FF14", "#EC4899", "#FF2E97"
    if tid == "scifi":
        return "#F0F9FF", "#38BDF8", "#BAE6FD", "#EC4899", "#FF2E97"
    if tid == "portal2":
        return "#F8FAFC", "#00A8FF", "#FF7A00", "#EC4899", "#FF2E97"
    if tid == "black_mesa":
        return "#FFFBEB", "#F97316", "#FACC15", "#EC4899", "#FF2E97"
    if tid == "older_brother":
        return "#F8FAFC", Colors.ACCENT, Colors.ACCENT_HOVER, "#EC4899", "#FF2E97"
    if tid == "vapewave":
        return "#FDF2F8", "#FF2A85", "#00F0FF", "#EC4899", "#FF2E97"
    if tid == "frost_throne":
        return "#F0F9FF", "#38BDF8", "#E0F2FE", "#EC4899", "#FF2E97"
    return "#F8FAFC", Colors.ACCENT, Colors.CYAN, "#EC4899", "#FF2E97"


def build_wordmark_svg(
    text: str = "Crashing-RDP",
    primary_color: str | None = None,
    accent_color: str | None = None,
    accent_end: str | None = None,
    rust_color: str | None = None,
    theme_id: str | None = None,
    tracking: float = 8.0,
) -> tuple[str, float, float]:
    """Builds the custom chamfered-geometric wordmark SVG and returns (svg_xml, vb_w, vb_h)."""
    t_pri, t_acc1, t_acc2, t_rust1, t_rust2 = _theme_wordmark_colors(theme_id)
    fg = primary_color or t_pri
    acc1 = accent_color or t_acc1
    acc2 = accent_end or t_acc2
    r1 = rust_color or t_rust1
    r2 = t_rust2

    # Split text into color segments: "Crashing" (primary), "-RDP" (accent grad), "-Rust" (magenta grad).
    seg_ranges: list[tuple[int, int, str]] = []
    if text.startswith("Crashing-RDP-Rust"):
        seg_ranges = [(0, 8, "primary"), (8, 12, "accent"), (12, len(text), "rust")]
    elif text.startswith("Crashing-RDP"):
        seg_ranges = [(0, 8, "primary"), (8, len(text), "accent")]
    else:
        seg_ranges = [(0, len(text), "primary")]

    def _seg_fill(idx: int) -> str:
        for start, end, kind in seg_ranges:
            if start <= idx < end:
                if kind == "accent":
                    return "url(#wmAcc)"
                if kind == "rust":
                    return "url(#wmRust)"
                return fg
        return fg

    x = 4.0
    paths: list[str] = []
    for i, ch in enumerate(text):
        glyph = _WORDMARK_GLYPHS.get(ch)
        if glyph is None:
            x += 28.0
            continue
        adv, contours = glyph
        d_parts = [_rounded_poly_svg_d(poly, offset_x=x, radius=4.0) for poly in contours]
        d = " ".join(p for p in d_parts if p)
        if d:
            fill = _seg_fill(i)
            paths.append(f'<path d="{d}" fill="{fill}" fill-rule="evenodd"/>')
        x += adv + (tracking if i + 1 < len(text) else 0.0)

    vb_w = x + 4.0
    vb_h = 104.0
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb_w:.1f} {vb_h:.1f}" '
        f'width="{vb_w:.1f}" height="{vb_h:.1f}">'
        f"<defs>"
        f'<linearGradient id="wmAcc" x1="0%" y1="0%" x2="100%" y2="0%">'
        f'<stop offset="0%" stop-color="{acc1}"/>'
        f'<stop offset="100%" stop-color="{acc2}"/>'
        f"</linearGradient>"
        f'<linearGradient id="wmRust" x1="0%" y1="0%" x2="100%" y2="0%">'
        f'<stop offset="0%" stop-color="{r1}"/>'
        f'<stop offset="100%" stop-color="{r2}"/>'
        f"</linearGradient>"
        f"</defs>"
        + "".join(paths)
        + "</svg>"
    )
    return svg, vb_w, vb_h


_WORDMARK_CACHE: dict[tuple, QPixmap] = {}


def build_wordmark_pixmap(
    height: int = 17,
    text: str = "Crashing-RDP",
    theme_id: str | None = None,
) -> QPixmap:
    """Renders the custom Crashing-RDP wordmark at crisp 2x HiDPI resolution with caching."""
    tid = theme_id or Colors.CURRENT_THEME
    key = (tid, Colors.CURRENT_ACCENT, text, height)
    cached = _WORDMARK_CACHE.get(key)
    if cached is not None:
        return cached
    svg, vb_w, vb_h = build_wordmark_svg(text=text, theme_id=tid)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    dpr = 2
    width = max(1, int(round(height * (vb_w / vb_h))))
    pm = QPixmap(width * dpr, height * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p, QRectF(0, 0, width * dpr, height * dpr))
    p.end()
    pm.setDevicePixelRatio(dpr)
    _WORDMARK_CACHE[key] = pm
    return pm


def save_themed_ico(dest_path) -> bool:
    """Writes a standard multi-resolution Windows .ico (32-bit BMP DIBs 16..64 + 256 PNG)."""
    from pathlib import Path
    import struct
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage

    try:
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        svg = build_themed_logo_svg()
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        frames: list[tuple[int, bytes]] = []

        # Standard uncompressed 32-bit BGRA BMP DIB frames (16, 24, 32, 48, 64)
        for sz in (16, 24, 32, 48, 64):
            img = QImage(sz, sz, QImage.Format.Format_ARGB32)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            renderer.render(p, QRectF(0, 0, sz, sz))
            p.end()

            xor_rows = bytearray()
            and_stride = ((sz + 31) // 32) * 4
            and_rows = bytearray()
            raw_mv = img.constBits()
            bpl = img.bytesPerLine()
            for y in range(sz - 1, -1, -1):
                row_start = y * bpl
                row_bytes = bytes(raw_mv[row_start : row_start + sz * 4])
                xor_rows.extend(row_bytes)
                mask_row = bytearray(and_stride)
                for x in range(sz):
                    if row_bytes[x * 4 + 3] == 0:
                        mask_row[x // 8] |= 0x80 >> (x & 7)
                and_rows.extend(mask_row)

            dib_hdr = struct.pack(
                "<IiiHHIIIIII",
                40,
                sz,
                sz * 2,
                1,
                32,
                0,
                len(xor_rows) + len(and_rows),
                0,
                0,
                0,
                0,
            )
            frames.append((sz, dib_hdr + bytes(xor_rows) + bytes(and_rows)))

        # Vista+ 256x256 PNG frame
        pm_256 = QPixmap(256, 256)
        pm_256.fill(Qt.GlobalColor.transparent)
        p256 = QPainter(pm_256)
        p256.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(p256, QRectF(0, 0, 256, 256))
        p256.end()
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pm_256.save(buf, "PNG")
        frames.append((256, bytes(buf.data())))

        header = struct.pack("<HHH", 0, 1, len(frames))
        offset = 6 + 16 * len(frames)
        entries = bytearray()
        body = bytearray()
        for sz, img_bytes in frames:
            dim = 0 if sz >= 256 else sz
            entries.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(img_bytes), offset))
            body.extend(img_bytes)
            offset += len(img_bytes)

        tmp = dest.with_suffix(".tmp")
        tmp.write_bytes(header + bytes(entries) + bytes(body))
        tmp.replace(dest)
        return True
    except Exception:
        return False


def configure_colors(theme_id: str = "dark", accent_id: str = "blue") -> None:
    """Updates global Colors tokens in-place for the selected theme and accent focus color."""
    tid = theme_id if theme_id in THEME_PRESETS else "dark"
    aid = accent_id if accent_id in ACCENT_PRESETS else "blue"
    t = THEME_PRESETS[tid]
    a = ACCENT_PRESETS[aid]

    Colors.CURRENT_THEME = tid
    Colors.CURRENT_ACCENT = aid
    Colors.IS_LIGHT = t["is_light"] == "1"
    Colors.IS_AERO = t.get("is_aero", "0") == "1"
    Colors.IS_DARK_AERO = t.get("is_dark_aero", "0") == "1"
    Colors.IS_FROST = t.get("is_frost", "0") == "1"
    Colors.SUPPORTS_ACCENT = t["supports_accent"] == "1"
    Colors.FONT_FAMILY = t["font"]
    Colors.RADIUS_CARD = t["radius_card"]
    Colors.RADIUS_CTRL = t["radius_ctrl"]

    for key in (
        "BG_BASE", "BG_SIDEBAR", "BG_TITLEBAR", "BG_SURFACE", "BG_CARD_HOVER",
        "BG_ELEVATED", "BG_HOVER", "BG_ACTIVE", "BG_PLOT", "BG_CONSOLE",
        "BG_TABLE_ALT", "TRACK_BG", "GRID_LINE", "BORDER", "BORDER_SUBTLE",
        "BORDER_STRONG", "TEXT_PRIMARY", "TEXT_SECONDARY", "TEXT_MUTED",
        "CYAN", "TX_COLOR", "SUCCESS", "WARNING", "DANGER",
        "SCROLL_HANDLE", "SCROLL_HOVER",
    ):
        setattr(Colors, key, t[key])

    if Colors.SUPPORTS_ACCENT:
        Colors.ACCENT = a["accent"]
        Colors.ACCENT_HOVER = a["hover"]
        Colors.ACCENT_BORDER = a["border"]
        Colors.ACCENT_SOFT = a["soft"]
        Colors.ACCENT_SOFT_BORDER = a["soft_border"]
        Colors.PILL_TEXT = a["pill_text_light"] if Colors.IS_LIGHT else a["pill_text_dark"]
        Colors.ON_ACCENT = a["on_accent"]
        if Colors.IS_DARK_AERO:
            Colors.BG_ACTIVE = a["soft"]
            Colors.BORDER_STRONG = a["soft_border"]
            Colors.SCROLL_HOVER = a["soft_border"]
        elif Colors.IS_LIGHT:
            Colors.BG_ACTIVE = a["soft"]
    else:
        Colors.ACCENT = t["ACCENT"]
        Colors.ACCENT_HOVER = t["ACCENT_HOVER"]
        Colors.ACCENT_BORDER = t["ACCENT_BORDER"]
        Colors.ACCENT_SOFT = t["ACCENT_SOFT"]
        Colors.ACCENT_SOFT_BORDER = t["ACCENT_SOFT_BORDER"]
        Colors.PILL_TEXT = t["PILL_TEXT"]
        Colors.ON_ACCENT = t["ON_ACCENT"]


def build_stylesheet() -> str:
    """Generates complete QSS stylesheet using the active Colors tokens."""
    danger_bg = "rgba(239, 68, 68, 0.12)" if not Colors.IS_LIGHT else "rgba(220, 38, 38, 0.10)"
    danger_text = "#FCA5A5" if not Colors.IS_LIGHT else "#B91C1C"
    nav_active_text = Colors.TEXT_PRIMARY if Colors.IS_LIGHT else "#FFFFFF"

    aero_extra = ""
    if Colors.IS_AERO:
        # Authentic Frutiger Aero glossy translucent glass bars & specular reflections
        aero_extra = f"""
QWidget#AppRoot {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #06213B, stop:0.45 #0B3A63, stop:1 #062742);
    border: 1px solid rgba(186, 238, 255, 0.48);
}}

QWidget#ContentArea {{
    background: transparent;
}}

QWidget#TitleBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(215, 245, 255, 0.34),
        stop:0.48 rgba(110, 210, 255, 0.18),
        stop:0.51 rgba(8, 65, 118, 0.42),
        stop:1 rgba(18, 112, 178, 0.36));
    border-bottom: 1px solid rgba(190, 242, 255, 0.36);
}}

QWidget#Sidebar {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 rgba(12, 58, 102, 0.56),
        stop:1 rgba(8, 40, 74, 0.44));
    border-right: 1px solid rgba(175, 235, 255, 0.28);
}}

QFrame#Card, QFrame#MetricCard, QFrame#ToolbarStrip {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(195, 240, 255, 0.22),
        stop:0.18 rgba(36, 116, 178, 0.28),
        stop:1 rgba(9, 44, 78, 0.52));
    border: 1px solid rgba(180, 236, 255, 0.36);
}}

QFrame#Card:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(215, 248, 255, 0.30),
        stop:0.22 rgba(46, 145, 212, 0.36),
        stop:1 rgba(12, 58, 98, 0.58));
    border: 1px solid rgba(190, 245, 255, 0.70);
}}

QPushButton#PrimaryBtn, QFrame#Card QPushButton#PrimaryBtn {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(145, 232, 255, 0.92),
        stop:0.48 rgba(24, 178, 240, 0.88),
        stop:0.51 rgba(4, 134, 206, 0.92),
        stop:1 rgba(38, 198, 255, 0.92));
    color: #FFFFFF;
    border: 1px solid rgba(215, 248, 255, 0.80);
}}

QPushButton#PrimaryBtn:hover, QFrame#Card QPushButton#PrimaryBtn:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(180, 242, 255, 0.98),
        stop:0.48 rgba(56, 202, 255, 0.95),
        stop:0.51 rgba(14, 158, 230, 0.96),
        stop:1 rgba(76, 218, 255, 0.98));
}}

QTabWidget#WorkspaceTabs::pane {{
    background: transparent;
}}

QTabWidget#WorkspaceTabs > QTabBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(190, 238, 255, 0.16),
        stop:1 rgba(8, 44, 78, 0.36));
}}

QTabWidget#WorkspaceTabs > QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(185, 238, 255, 0.30),
        stop:0.50 rgba(56, 189, 248, 0.20),
        stop:1 rgba(14, 78, 128, 0.25));
    border-bottom: 2px solid #38E8FF;
}}

QPushButton#NavBtn[active="true"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(180, 236, 255, 0.32),
        stop:0.50 rgba(56, 189, 248, 0.22),
        stop:1 rgba(14, 116, 180, 0.34));
    border: 1px solid rgba(186, 240, 255, 0.56);
}}
"""

    portal_extra = ""
    if Colors.CURRENT_THEME == "portal2":
        # Portal 2 dual-color Aperture accent: Portal Blue primary + Portal Orange active tab highlight
        portal_extra = """
QTabWidget#WorkspaceTabs > QTabBar::tab:selected {
    border-bottom: 2px solid #FF7A00;
}
QFrame#Card:hover {
    border: 1px solid #FF7A00;
}
"""

    dark_aero_extra = ""
    if Colors.IS_DARK_AERO:
        # Authentic 2007 Vista/7 Black Glass + Xbox 360 NXE obsidian chrome specular bevels ("older brother core")
        # Dynamically driven by the user's selected focus/accent color!
        dark_aero_extra = f"""
QWidget#AppRoot {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #06080B, stop:0.48 #0D141C, stop:1 #070B0F);
    border: 1px solid rgba(168, 194, 215, 0.38);
}}
QWidget#ContentArea {{ background: transparent; }}
QWidget#TitleBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(195, 212, 228, 0.24),
        stop:0.48 rgba(78, 96, 114, 0.16),
        stop:0.51 rgba(6, 9, 13, 0.90),
        stop:1 rgba(18, 26, 35, 0.88));
    border-bottom: 1px solid {Colors.ACCENT_SOFT_BORDER};
}}
QWidget#Sidebar {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 rgba(10, 14, 20, 0.72),
        stop:1 rgba(15, 22, 30, 0.60));
    border-right: 1px solid rgba(150, 178, 202, 0.24);
}}
QFrame#Card, QFrame#MetricCard, QFrame#ToolbarStrip {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(180, 202, 220, 0.14),
        stop:0.16 rgba(28, 38, 50, 0.50),
        stop:1 rgba(9, 13, 18, 0.72));
    border: 1px solid rgba(160, 185, 208, 0.30);
}}
QFrame#Card:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {Colors.ACCENT_SOFT},
        stop:0.18 rgba(36, 52, 66, 0.72),
        stop:1 rgba(12, 18, 25, 0.90));
    border: 1px solid {Colors.ACCENT_HOVER};
}}
QPushButton#PrimaryBtn, QFrame#Card QPushButton#PrimaryBtn {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {Colors.ACCENT_BORDER}, stop:0.48 {Colors.ACCENT_HOVER}, stop:0.52 {Colors.ACCENT}, stop:1 {Colors.ACCENT_HOVER});
    color: {Colors.ON_ACCENT};
    border: 1px solid {Colors.ACCENT_BORDER};
    font-weight: 700;
}}
QTabWidget#WorkspaceTabs::pane {{ background: transparent; }}
QTabWidget#WorkspaceTabs > QTabBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(175, 195, 215, 0.12),
        stop:1 rgba(8, 12, 17, 0.80));
}}
QTabWidget#WorkspaceTabs > QTabBar::tab:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {Colors.ACCENT_SOFT},
        stop:1 rgba(14, 22, 18, 0.65));
    border-bottom: 2px solid {Colors.ACCENT_HOVER};
}}
"""

    vapewave_extra = ""
    if Colors.CURRENT_THEME == "vapewave":
        # Outrun Synthwave / Vaporwave neon sunset horizon & dual magenta/cyan glow
        vapewave_extra = """
QWidget#AppRoot {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #0E0320, stop:0.50 #1A0836, stop:1 #11062B);
    border: 1px solid #FF2A85;
}
QWidget#ContentArea { background: transparent; }
QWidget#TitleBar {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #180634, stop:0.55 #280B4D, stop:1 #131B42);
    border-bottom: 1px solid #00F0FF;
}
QFrame#Card, QFrame#MetricCard, QFrame#ToolbarStrip {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(56, 18, 102, 0.82),
        stop:1 rgba(24, 8, 52, 0.90));
    border: 1px solid rgba(255, 42, 133, 0.42);
}
QFrame#Card:hover {
    border: 1px solid #00F0FF;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(76, 24, 132, 0.88),
        stop:1 rgba(32, 12, 68, 0.94));
}
QPushButton#PrimaryBtn, QFrame#Card QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #FF2A85, stop:1 #B81DFF);
    color: #FFFFFF;
    border: 1px solid #00F0FF;
    font-weight: 700;
}
QTabWidget#WorkspaceTabs::pane { background: transparent; }
QTabWidget#WorkspaceTabs > QTabBar::tab:selected {
    border-bottom: 2px solid #00F0FF;
    color: #00F0FF;
}
"""

    black_mesa_extra = ""
    if Colors.CURRENT_THEME == "black_mesa":
        # Black Mesa Research Facility / HEV Mark IV industrial orange & hazard amber accents
        black_mesa_extra = """
QWidget#AppRoot {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #0F0E0C, stop:0.5 #171511, stop:1 #100E0C);
    border: 1px solid #574938;
}
QWidget#TitleBar {
    border-bottom: 2px solid rgba(249, 115, 22, 0.55);
}
QFrame#Card:hover {
    border: 1px solid #F97316;
}
QPushButton#PrimaryBtn, QFrame#Card QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #FB923C, stop:0.5 #F97316, stop:1 #C2410C);
    color: #110B04;
    border: 1px solid #FDBA74;
    font-weight: 700;
}
QTabWidget#WorkspaceTabs > QTabBar::tab:selected {
    border-bottom: 2px solid #F97316;
    color: #FED7AA;
}
"""

    frost_extra = ""
    if Colors.IS_FROST:
        # Warcraft III: The Frozen Throne — Icecrown Citadel dark glacial blue & Frostmourne runic cyan
        frost_extra = """
QWidget#AppRoot {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #050B14, stop:0.55 #09172A, stop:1 #0B213A);
    border: 2px solid rgba(125, 211, 252, 0.72);
}
QWidget#ContentArea { background: transparent; }
QWidget#TitleBar {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #06101E, stop:0.5 #0B1F38, stop:1 #071526);
    border-bottom: 1px solid rgba(92, 225, 255, 0.48);
}
QFrame#Card, QFrame#MetricCard, QFrame#ToolbarStrip {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(20, 44, 74, 0.88),
        stop:1 rgba(10, 23, 40, 0.94));
    border: 1px solid rgba(103, 232, 249, 0.30);
}
QFrame#Card:hover {
    border: 1px solid #5CE1FF;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(28, 60, 98, 0.92),
        stop:1 rgba(13, 30, 52, 0.96));
}
QPushButton#PrimaryBtn, QFrame#Card QPushButton#PrimaryBtn {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #7DD3FC, stop:0.48 #29C8F5, stop:1 #0284C7);
    color: #04111D;
    border: 1px solid #BAE6FD;
    font-weight: 700;
}
QTabWidget#WorkspaceTabs::pane { background: transparent; }
QTabWidget#WorkspaceTabs > QTabBar::tab:selected {
    border-bottom: 2px solid #5CE1FF;
    color: #CFFAFE;
}
"""

    return f"""
* {{
    font-family: {Colors.FONT_FAMILY};
    outline: none;
}}

QMainWindow, QDialog {{
    background-color: {Colors.BG_BASE};
    color: {Colors.TEXT_PRIMARY};
}}

QWidget {{
    color: {Colors.TEXT_PRIMARY};
}}

QWidget#AppRoot {{
    background-color: {Colors.BG_BASE};
    border: 1px solid {Colors.BORDER};
    border-radius: 10px;
}}

QWidget#TitleBar {{
    background-color: {Colors.BG_TITLEBAR};
    border-bottom: 1px solid {Colors.BORDER_SUBTLE};
}}

QWidget#Sidebar {{
    background-color: {Colors.BG_SIDEBAR};
    border-right: 1px solid {Colors.BORDER_SUBTLE};
}}

QWidget#ContentArea {{
    background-color: {Colors.BG_BASE};
}}

QFrame#Card {{
    background-color: {Colors.BG_SURFACE};
    border: 1px solid {Colors.BORDER};
    border-radius: {Colors.RADIUS_CARD};
}}

QFrame#Card:hover {{
    border: 1px solid {Colors.ACCENT_SOFT_BORDER};
    background-color: {Colors.BG_CARD_HOVER};
}}

QFrame#MetricCard {{
    background-color: {Colors.BG_SURFACE};
    border: 1px solid {Colors.BORDER};
    border-radius: {Colors.RADIUS_CARD};
}}

QFrame#ToolbarStrip {{
    background-color: {Colors.BG_SURFACE};
    border: 1px solid {Colors.BORDER};
    border-radius: {Colors.RADIUS_CARD};
}}

QLabel#PageTitle {{
    font-size: 18px;
    font-weight: 600;
    color: {Colors.TEXT_PRIMARY};
}}

QLabel#PageSubtitle {{
    font-size: 12.5px;
    color: {Colors.TEXT_SECONDARY};
}}

QLabel#SectionLabel {{
    font-size: 10.5px;
    font-weight: 700;
    color: {Colors.TEXT_MUTED};
    letter-spacing: 0.8px;
}}

QLabel#Mono {{
    font-family: "SF Mono", "JetBrains Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace;
}}

QPushButton {{
    background-color: {Colors.BG_ELEVATED};
    color: {Colors.TEXT_PRIMARY};
    border: 1px solid {Colors.BORDER};
    border-radius: {Colors.RADIUS_CTRL};
    padding: 6px 12px;
    font-size: 12.5px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {Colors.BG_HOVER};
    border-color: {Colors.BORDER_STRONG};
}}

QPushButton:pressed {{
    background-color: {Colors.BG_ACTIVE};
}}

QPushButton:disabled {{
    color: {Colors.TEXT_MUTED};
    background-color: {Colors.BG_SURFACE};
    border-color: {Colors.BORDER_SUBTLE};
}}

QPushButton#PrimaryBtn, QFrame#Card QPushButton#PrimaryBtn {{
    background-color: {Colors.ACCENT};
    color: {Colors.ON_ACCENT};
    border: 1px solid {Colors.ACCENT_BORDER};
    font-weight: 600;
    padding: 5px 12px;
}}

QPushButton#PrimaryBtn:hover, QFrame#Card QPushButton#PrimaryBtn:hover {{
    background-color: {Colors.ACCENT_HOVER};
}}

QPushButton#DangerBtn {{
    background-color: {danger_bg};
    color: {danger_text};
    border: 1px solid rgba(239, 68, 68, 0.35);
}}

QPushButton#DangerBtn:hover {{
    background-color: rgba(239, 68, 68, 0.25);
    color: #FFFFFF;
}}

QPushButton#GhostBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {Colors.TEXT_SECONDARY};
    padding: 5px 10px;
}}

QPushButton#GhostBtn:hover {{
    background-color: {Colors.BG_ELEVATED};
    color: {Colors.TEXT_PRIMARY};
}}

QPushButton#IconBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px;
}}

QPushButton#IconBtn:hover {{
    background-color: {Colors.BG_ELEVATED};
    border-color: {Colors.BORDER};
}}

QPushButton#TimerBtn {{
    background-color: {Colors.BG_ELEVATED};
    color: {Colors.ACCENT};
    border: 1px solid {Colors.ACCENT_SOFT_BORDER};
    border-radius: 6px;
    padding: 2px 9px;
    font-family: "SF Mono", "JetBrains Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 11.5px;
    font-weight: 700;
}}

QPushButton#TimerBtn:hover {{
    background-color: {Colors.ACCENT_SOFT};
    border-color: {Colors.ACCENT};
}}

QPushButton#WinBtn {{
    background-color: transparent;
    border: none;
    border-radius: 6px;
    min-width: 32px;
    max-width: 32px;
    min-height: 26px;
    max-height: 26px;
}}

QPushButton#WinBtn:hover {{
    background-color: {Colors.BG_ELEVATED};
}}

QPushButton#WinCloseBtn {{
    background-color: transparent;
    border: none;
    border-radius: 6px;
    min-width: 32px;
    max-width: 32px;
    min-height: 26px;
    max-height: 26px;
}}

QPushButton#WinCloseBtn:hover {{
    background-color: #DC2626;
}}

QPushButton#NavBtn {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: {Colors.RADIUS_CTRL};
    color: {Colors.TEXT_SECONDARY};
    text-align: left;
    padding: 7px 10px;
    font-size: 12.5px;
    font-weight: 500;
}}

QPushButton#NavBtn:hover {{
    background-color: {Colors.BG_ELEVATED};
    color: {Colors.TEXT_PRIMARY};
}}

QPushButton#NavBtn[active="true"] {{
    background-color: {Colors.BG_ACTIVE};
    border: 1px solid {Colors.ACCENT_SOFT_BORDER};
    color: {nav_active_text};
    font-weight: 600;
}}

QPushButton#PillBtn {{
    background-color: {Colors.BG_SURFACE};
    border: 1px solid {Colors.BORDER};
    border-radius: 12px;
    padding: 4px 12px;
    font-size: 12px;
    color: {Colors.TEXT_SECONDARY};
}}

QPushButton#PillBtn:hover {{
    border-color: {Colors.BORDER_STRONG};
    color: {Colors.TEXT_PRIMARY};
}}

QPushButton#PillBtn[active="true"] {{
    background-color: {Colors.ACCENT_SOFT};
    border: 1px solid {Colors.ACCENT};
    color: {Colors.PILL_TEXT};
    font-weight: 600;
}}

QLineEdit, QSpinBox, QComboBox, QTextEdit, QPlainTextEdit {{
    background-color: {Colors.BG_SURFACE};
    color: {Colors.TEXT_PRIMARY};
    border: 1px solid {Colors.BORDER};
    border-radius: {Colors.RADIUS_CTRL};
    padding: 6px 10px;
    font-size: 12.5px;
    selection-background-color: {Colors.ACCENT};
    selection-color: {Colors.ON_ACCENT};
}}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1px solid {Colors.ACCENT};
}}

QComboBox::drop-down {{
    border: none;
    width: 22px;
}}

QComboBox QAbstractItemView {{
    background-color: {Colors.BG_ELEVATED};
    color: {Colors.TEXT_PRIMARY};
    border: 1px solid {Colors.BORDER_STRONG};
    selection-background-color: {Colors.ACCENT};
    selection-color: {Colors.ON_ACCENT};
    outline: none;
    padding: 4px;
}}

QCheckBox {{
    spacing: 7px;
    color: {Colors.TEXT_PRIMARY};
    font-size: 12.5px;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {Colors.BORDER_STRONG};
    background-color: {Colors.BG_SURFACE};
}}

QCheckBox::indicator:checked {{
    background-color: {Colors.ACCENT};
    border-color: {Colors.ACCENT};
}}

QTabWidget#WorkspaceTabs::pane {{
    border: none;
    border-top: 1px solid {Colors.BORDER_SUBTLE};
    border-radius: 0px;
    background-color: {Colors.BG_BASE};
    top: 0px;
}}

QTabWidget#WorkspaceTabs > QTabBar {{
    background-color: {Colors.BG_TITLEBAR};
    qproperty-drawBase: 0;
}}

QTabWidget#WorkspaceTabs > QTabBar::tab {{
    background-color: transparent;
    color: {Colors.TEXT_SECONDARY};
    border: none;
    border-right: 1px solid {Colors.BORDER_SUBTLE};
    border-bottom: 2px solid transparent;
    border-radius: 0px;
    padding: 7px 14px;
    margin: 0px;
    font-size: 12px;
    font-weight: 500;
    min-width: 96px;
}}

QTabWidget#WorkspaceTabs > QTabBar::tab:selected {{
    background-color: {Colors.BG_BASE};
    color: {Colors.TEXT_PRIMARY};
    border-bottom: 2px solid {Colors.ACCENT};
    font-weight: 600;
}}

QTabWidget#WorkspaceTabs > QTabBar::tab:hover:!selected {{
    background-color: {Colors.BG_SURFACE};
    color: {Colors.TEXT_PRIMARY};
}}

QTabWidget::pane {{
    border: 1px solid {Colors.BORDER};
    border-radius: 10px;
    background-color: {Colors.BG_BASE};
    top: -1px;
}}

QTableWidget {{
    background-color: {Colors.BG_SURFACE};
    alternate-background-color: {Colors.BG_TABLE_ALT};
    border: 1px solid {Colors.BORDER};
    border-radius: {Colors.RADIUS_CARD};
    gridline-color: {Colors.BORDER_SUBTLE};
    selection-background-color: {Colors.ACCENT_SOFT};
    selection-color: {Colors.TEXT_PRIMARY};
    font-size: 12.5px;
}}

QHeaderView::section {{
    background-color: {Colors.BG_ELEVATED};
    color: {Colors.TEXT_SECONDARY};
    border: none;
    border-bottom: 1px solid {Colors.BORDER};
    padding: 8px 10px;
    font-size: 11.5px;
    font-weight: 600;
    text-transform: uppercase;
}}

QProgressBar {{
    background-color: {Colors.BG_ELEVATED};
    border: none;
    border-radius: 4px;
    text-align: center;
    color: {Colors.TEXT_PRIMARY};
    font-size: 11px;
    min-height: 7px;
    max-height: 7px;
}}

QProgressBar::chunk {{
    background-color: {Colors.ACCENT};
    border-radius: 4px;
}}

QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {Colors.SCROLL_HANDLE};
    border-radius: 4px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: {Colors.SCROLL_HOVER};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}

QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 2px;
}}

QScrollBar::handle:horizontal {{
    background: {Colors.SCROLL_HANDLE};
    border-radius: 4px;
    min-width: 28px;
}}

QMenu {{
    background-color: {Colors.BG_ELEVATED};
    border: 1px solid {Colors.BORDER_STRONG};
    border-radius: 10px;
    padding: 5px;
}}

QMenu::item {{
    padding: 6px 14px;
    border-radius: 6px;
    color: {Colors.TEXT_PRIMARY};
    font-size: 12.5px;
}}

QMenu::item:selected {{
    background-color: {Colors.ACCENT};
    color: {Colors.ON_ACCENT};
}}

QMenu::separator {{
    height: 1px;
    background: {Colors.BORDER};
    margin: 4px 8px;
}}

QToolTip {{
    background-color: {Colors.BG_ELEVATED};
    color: {Colors.TEXT_PRIMARY};
    border: 1px solid {Colors.BORDER_STRONG};
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 12px;
}}
{aero_extra}
{portal_extra}
{dark_aero_extra}
{vapewave_extra}
{black_mesa_extra}
{frost_extra}
"""


def _safe_qcolor(val: str, fallback: str = "#131722") -> QColor:
    c = QColor(val)
    if c.isValid():
        return c
    if val.startswith("rgba("):
        try:
            parts = [p.strip() for p in val[5:-1].split(",")]
            return QColor(int(parts[0]), int(parts[1]), int(parts[2]), int(round(float(parts[3]) * 255)))
        except Exception:
            pass
    return QColor(fallback)


def apply_theme(app: QApplication, theme_id: str = "dark", accent_id: str = "blue", force: bool = False) -> None:
    """Applies palette and QSS dynamically to the running QApplication without resetting style needlessly."""
    tid = theme_id if theme_id in THEME_PRESETS else "dark"
    aid = accent_id if accent_id in ACCENT_PRESETS else "blue"
    prev_key = getattr(app, "_crdp_last_theme_key", None)
    if not force and prev_key == (tid, aid):
        return

    configure_colors(tid, aid)
    if prev_key != (tid, aid):
        _ICON_CACHE.clear()
        _PIXMAP_CACHE.clear()
    if not getattr(app, "_crdp_fusion_applied", False):
        app.setStyle("Fusion")
        app._crdp_fusion_applied = True
    app._crdp_last_theme_key = (tid, aid)

    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, _safe_qcolor(Colors.BG_BASE, "#0B0D12"))
    pal.setColor(QPalette.ColorRole.WindowText, _safe_qcolor(Colors.TEXT_PRIMARY, "#F1F5F9"))
    pal.setColor(QPalette.ColorRole.Base, _safe_qcolor(Colors.BG_SURFACE, "#131722"))
    pal.setColor(QPalette.ColorRole.AlternateBase, _safe_qcolor(Colors.BG_ELEVATED, "#1A2030"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, _safe_qcolor(Colors.BG_ELEVATED, "#1A2030"))
    pal.setColor(QPalette.ColorRole.ToolTipText, _safe_qcolor(Colors.TEXT_PRIMARY, "#F1F5F9"))
    pal.setColor(QPalette.ColorRole.Text, _safe_qcolor(Colors.TEXT_PRIMARY, "#F1F5F9"))
    pal.setColor(QPalette.ColorRole.Button, _safe_qcolor(Colors.BG_ELEVATED, "#1A2030"))
    pal.setColor(QPalette.ColorRole.ButtonText, _safe_qcolor(Colors.TEXT_PRIMARY, "#F1F5F9"))
    pal.setColor(QPalette.ColorRole.Highlight, _safe_qcolor(Colors.ACCENT, "#6366F1"))
    pal.setColor(QPalette.ColorRole.HighlightedText, _safe_qcolor(Colors.ON_ACCENT, "#FFFFFF"))
    app.setPalette(pal)
    qss = _QSS_CACHE.get((tid, aid))
    if qss is None or force:
        qss = build_stylesheet()
        _QSS_CACHE[(tid, aid)] = qss
    app.setStyleSheet(qss)
