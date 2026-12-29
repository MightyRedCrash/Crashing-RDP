"""Crashing-POWER: Direct interactive multi-shell console (PowerShell 5.1, PowerShell 7+, and CMD)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QTextBlock, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.i18n import tr
from app.core.models import ServerConnection
from app.core.thread_utils import retire_worker
from app.services.powershell_session import EmbeddedPowerShellWorker, detect_available_shells
from app.ui.theme import Colors, svg_icon
from app.ui.widgets.flow_layout import WrapFlowLayout


_SHELL_STYLES: dict[str, dict[str, str]] = {
    "powershell": {
        "badge": "PS 5.1",
        "bg": "#05162E",
        "border": "#163A6B",
        "text": "#F3F4F6",
        "prompt": "#60D5FF",
        "prompt_admin": "#FACC15",
        "sys": "#93C5FD",
        "err": "#FCA5A5",
        "sel": "rgba(96, 213, 255, 0.25)",
        "badge_fg": "#93C5FD",
        "badge_border": "#2563EB",
    },
    "pwsh": {
        "badge": "PS 7+",
        "bg": "#07101F",
        "border": "#1D4ED8",
        "text": "#F8FAFC",
        "prompt": "#38BDF8",
        "prompt_admin": "#FACC15",
        "sys": "#7DD3FC",
        "err": "#FCA5A5",
        "sel": "rgba(56, 189, 248, 0.25)",
        "badge_fg": "#38BDF8",
        "badge_border": "#2563EB",
    },
    "cmd": {
        "badge": "CMD",
        "bg": "#0C0C0C",
        "border": "#3F3F46",
        "text": "#CCCCCC",
        "prompt": "#F2F2F2",
        "prompt_admin": "#F59E0B",
        "sys": "#A1A1AA",
        "err": "#F87171",
        "sel": "rgba(255, 255, 255, 0.22)",
        "badge_fg": "#E5E5E5",
        "badge_border": "#52525B",
    },
}

_TOKEN_COLORS: dict[str, str] = {
    "command": "#FDE047",   # PSReadLine yellow
    "param": "#94A3B8",     # Cool slate gray
    "string": "#22D3EE",    # Cyan
    "variable": "#4ADE80",  # Green
    "keyword": "#4ADE80",   # Green
    "operator": "#C4B5FD",  # Lavender
    "number": "#FDBA74",    # Warm amber/peach
}

_KNOWN_COMMANDS: frozenset[str] = frozenset({
    "ping", "ipconfig", "tracert", "nslookup", "netstat", "net", "netsh", "arp", "route",
    "pathping", "curl", "ssh", "scp", "ftp", "telnet", "dir", "ls", "cd", "pwd", "cls",
    "clear", "echo", "cat", "type", "copy", "cp", "move", "mv", "del", "rm", "mkdir",
    "md", "rmdir", "rd", "ren", "tree", "find", "findstr", "more", "sort", "where",
    "whoami", "hostname", "systeminfo", "tasklist", "taskkill", "sc", "wmic", "reg",
    "sfc", "dism", "chkdsk", "diskpart", "gpupdate", "gpresult", "shutdown", "set",
    "chcp", "ver", "vol", "attrib", "icacls", "robocopy", "xcopy", "powershell", "pwsh",
    "cmd", "python", "git", "winget", "choco", "code", "notepad", "mstsc", "exit",
    "help", "man", "ps", "kill", "select", "ft", "fl", "iwr", "irm", "gcm", "gci",
    "gp", "gsv", "gl", "sl", "start", "timeout", "pause", "title", "color",
})

_PS_KEYWORDS: frozenset[str] = frozenset({
    "if", "else", "elseif", "foreach", "for", "while", "switch", "try", "catch",
    "finally", "function", "param", "return",
})

_CMDLET_RE = re.compile(r"^[A-Za-z]+-[A-Za-z][A-Za-z0-9]*$")
_NUMBER_OR_IP_RE = re.compile(r"^\d+(?:\.\d+)*$")
_TOKEN_SCAN_RE = re.compile(
    r"""(?P<string>"(?:\\.|""|[^"])*"|'(?:''|[^'])*')"""
    r"""|(?P<variable>\$env:[A-Za-z_][A-Za-z0-9_]*|\$\{\w+\}|\$[A-Za-z_][A-Za-z0-9_.]*|%[A-Za-z_][A-Za-z0-9_]*%)"""
    r"""|(?P<operator>2>&1|&&|\|\||>>|\||;|>|<|=|\{|\}|\(|\))"""
    r"""|(?P<word>[^\s|;&><=(){}]+)""",
    re.IGNORECASE,
)


def tokenize_command_line(text: str) -> list[tuple[int, int, str]]:
    """Tokenizes a PowerShell/CMD line into (start, length, kind) spans for syntax highlighting."""
    if not text:
        return []
    spans: list[tuple[int, int, str]] = []
    expect_cmd = True
    for m in _TOKEN_SCAN_RE.finditer(text):
        start, end = m.start(), m.end()
        length = end - start
        if m.group("string") is not None:
            spans.append((start, length, "string"))
            expect_cmd = False
        elif m.group("variable") is not None:
            spans.append((start, length, "variable"))
            expect_cmd = False
        elif m.group("operator") is not None:
            op = m.group("operator")
            spans.append((start, length, "operator"))
            if op in ("|", ";", "&&", "||", "{", "("):
                expect_cmd = True
            else:
                expect_cmd = False
        else:
            word = m.group("word")
            low = word.lower()
            if low in _PS_KEYWORDS:
                spans.append((start, length, "keyword"))
                expect_cmd = False
            elif expect_cmd:
                if low in _KNOWN_COMMANDS or _CMDLET_RE.match(word):
                    spans.append((start, length, "command"))
                elif _NUMBER_OR_IP_RE.match(word):
                    spans.append((start, length, "number"))
                expect_cmd = False
            elif (word.startswith("-") and len(word) > 1 and word[1].isalpha()) or (
                word.startswith("--") and len(word) > 2
            ) or (word.startswith("/") and len(word) > 1 and word[1].isalpha()):
                spans.append((start, length, "param"))
            elif _NUMBER_OR_IP_RE.match(word):
                spans.append((start, length, "number"))
    return spans

_QUICK_COMMANDS_PS: list[tuple[str, str]] = [
    ("ipconfig /all", "ipconfig /all"),
    (
        "Top Procesos (CPU / RAM)",
        "Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 20 "
        "Name,Id,@{N='RAM_MB';E={[math]::Round($_.WorkingSet64/1MB,1)}},CPU | Format-Table -AutoSize",
    ),
    (
        "Servicios activos (Get-Service)",
        "Get-Service | Where-Object {$_.Status -eq 'Running'} | Select-Object -First 35 "
        "Name,DisplayName,Status | Format-Table -AutoSize",
    ),
    (
        "Información del sistema",
        "Get-ComputerInfo | Select-Object CsName,WindowsProductName,OsVersion,CsProcessors | Format-List",
    ),
    (
        "Discos y espacio libre",
        "Get-PSDrive -PSProvider FileSystem | Select-Object Name,"
        "@{N='Usado_GB';E={[math]::Round($_.Used/1GB,1)}},"
        "@{N='Libre_GB';E={[math]::Round($_.Free/1GB,1)}},Root | Format-Table -AutoSize",
    ),
    (
        "Puertos en escucha (TCP)",
        "Get-NetTCPConnection -State Listen | Sort-Object LocalPort | Select-Object -First 35 "
        "LocalAddress,LocalPort,OwningProcess | Format-Table -AutoSize",
    ),
]

_QUICK_COMMANDS_CMD: list[tuple[str, str]] = [
    ("ipconfig /all", "ipconfig /all"),
    ("Procesos (tasklist)", "tasklist /FO TABLE"),
    ("Servicios (sc query)", "sc query state= all"),
    ("Información del sistema (systeminfo)", "systeminfo"),
    ("Puertos en escucha (netstat)", "netstat -ano | findstr LISTENING"),
    ("Usuario y privilegios (whoami /all)", "whoami /all"),
]


class _InteractiveConsole(QPlainTextEdit):
    """True inline terminal widget with per-shell styling, history, Tab, Esc, Home, Ctrl+C/L."""

    command_submitted = Signal(str)
    interrupt_requested = Signal()
    clear_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setReadOnly(False)
        self.setUndoRedoEnabled(False)
        self.setMaximumBlockCount(1500)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setCursorWidth(2)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)

        self._shell_kind: str = "powershell"
        self._fmt_cache: dict[tuple[str, str], QTextCharFormat] = {}
        self._anchor_block: Optional[QTextBlock] = None
        self._anchor_col: int = 0
        self._prompt_active: bool = False
        self._current_prompt: str = "PS>"
        self._history: list[str] = []
        self._history_idx: int = 0
        self._draft_cmd: str = ""
        self._is_remote_prompt: bool = False
        self._highlighting: bool = False
        self.set_shell_style("powershell")

    def set_shell_style(self, kind: str) -> None:
        k = (kind or "powershell").lower()
        self._shell_kind = k if k in _SHELL_STYLES else "powershell"
        pal = _SHELL_STYLES[self._shell_kind]
        self.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {pal['bg']}; color: {pal['text']}; "
            f"font-family: 'Cascadia Mono', 'Consolas', monospace; font-size: 12.5px; "
            f"padding: 10px 12px; border: 1px solid {pal['border']}; border-radius: 10px; "
            f"selection-background-color: {pal['sel']}; }}"
        )

    def _end_pos(self) -> int:
        c = self.textCursor()
        c.movePosition(QTextCursor.MoveOperation.End)
        return c.position()

    def _input_start_pos(self) -> int:
        if self._anchor_block is not None and self._anchor_block.isValid():
            return min(self._anchor_block.position() + self._anchor_col, self._end_pos())
        return self._end_pos()

    def _char_format(self, kind: str) -> QTextCharFormat:
        key = (self._shell_kind, kind)
        cached = self._fmt_cache.get(key)
        if cached is not None:
            return cached
        pal = _SHELL_STYLES.get(self._shell_kind, _SHELL_STYLES["powershell"])
        color_hex = _TOKEN_COLORS.get(kind)
        if color_hex is None:
            if kind == "err":
                color_hex = pal["err"]
            elif kind == "sys":
                color_hex = pal["sys"]
            elif kind == "prompt":
                color_hex = pal["prompt"]
            elif kind == "prompt_admin":
                color_hex = pal["prompt_admin"]
            else:
                color_hex = pal["text"]
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color_hex))
        self._fmt_cache[key] = fmt
        return fmt

    def _highlight_active_input(self) -> None:
        if self._highlighting or not self._prompt_active:
            return
        self._highlighting = True
        try:
            start = self._input_start_pos()
            cmd = self.current_command()
            if not cmd:
                return
            doc = self.document()
            base_fmt = self._char_format("cmd")
            hc = QTextCursor(doc)
            hc.beginEditBlock()
            try:
                hc.setPosition(start)
                hc.setPosition(start + len(cmd), QTextCursor.MoveMode.KeepAnchor)
                hc.setCharFormat(base_fmt)

                for tok_start, tok_len, tok_kind in tokenize_command_line(cmd):
                    if tok_kind in _TOKEN_COLORS:
                        hc.setPosition(start + tok_start)
                        hc.setPosition(start + tok_start + tok_len, QTextCursor.MoveMode.KeepAnchor)
                        hc.setCharFormat(self._char_format(tok_kind))
            finally:
                hc.endEditBlock()
        finally:
            self._highlighting = False

    def _record_history(self, cmd: str) -> None:
        s = cmd.strip()
        if not s:
            return
        if not self._history or self._history[-1] != s:
            self._history.append(s)
            if len(self._history) > 200:
                self._history = self._history[-200:]
        self._history_idx = len(self._history)
        self._draft_cmd = ""

    def append_output(self, text: str, kind: str = "out") -> None:
        c = QTextCursor(self.document())
        c.movePosition(QTextCursor.MoveOperation.End)
        if self.document().characterCount() > 1:
            c.insertText("\n", self._char_format(kind))
        c.insertText(text, self._char_format(kind))
        self.setTextCursor(c)
        self.ensureCursorVisible()

    def show_prompt(self, prompt: str, is_remote: bool = False) -> None:
        default_p = ">" if self._shell_kind == "cmd" else "PS>"
        clean = (prompt or default_p).strip() or default_p
        if len(clean) > 64:
            clean = "…" + clean[-63:]
        self._current_prompt = clean
        self._is_remote_prompt = is_remote

        c = QTextCursor(self.document())
        c.movePosition(QTextCursor.MoveOperation.End)
        if self.document().characterCount() > 1:
            c.insertText("\n", self._char_format("out"))

        p_kind = "prompt_admin" if "[ADMIN]" in clean else "prompt"
        prompt_text = f"{clean} "
        c.insertText(prompt_text, self._char_format(p_kind))

        self._anchor_block = c.block()
        self._anchor_col = c.positionInBlock()
        self._prompt_active = True
        self._history_idx = len(self._history)
        self._draft_cmd = ""

        c.setCharFormat(self._char_format("cmd"))
        self.setTextCursor(c)
        self.ensureCursorVisible()

    def current_command(self) -> str:
        if not self._prompt_active:
            return ""
        c = QTextCursor(self.document())
        c.setPosition(self._input_start_pos())
        c.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        return c.selectedText().replace("\u2029", "\n")

    def set_current_command(self, text: str) -> None:
        if not self._prompt_active:
            return
        c = QTextCursor(self.document())
        c.setPosition(self._input_start_pos())
        c.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
        c.setCharFormat(self._char_format("cmd"))
        c.insertText(text, self._char_format("cmd"))
        self.setTextCursor(c)
        self._highlight_active_input()
        self.ensureCursorVisible()

    def submit_external_command(self, cmd: str) -> None:
        if not self._prompt_active:
            self.show_prompt(self._current_prompt, is_remote=self._is_remote_prompt)
        self.set_current_command(cmd)
        self._commit_current_command()

    def clear_and_reprompt(self, reprompt: bool = True) -> None:
        self.clear()
        self._anchor_block = None
        self._anchor_col = 0
        if reprompt and self._prompt_active:
            self.show_prompt(self._current_prompt, is_remote=self._is_remote_prompt)
        else:
            self._prompt_active = False

    def set_prompt_inactive(self) -> None:
        self._prompt_active = False

    def _commit_current_command(self) -> None:
        cmd = self.current_command()
        self._record_history(cmd)
        c = QTextCursor(self.document())
        c.movePosition(QTextCursor.MoveOperation.End)
        self.setTextCursor(c)
        self._prompt_active = False
        self.ensureCursorVisible()
        self.command_submitted.emit(cmd)

    def _complete_tab(self) -> None:
        if not self._prompt_active:
            return
        cmd = self.current_command()
        if not cmd:
            return
        idx = max(cmd.rfind(" "), cmd.rfind("\t"))
        prefix = cmd[: idx + 1] if idx >= 0 else ""
        token = cmd[idx + 1 :] if idx >= 0 else cmd
        if not token:
            return

        if not self._is_remote_prompt and ("\\" in token or "/" in token or ":" in token or token.startswith(".")):
            try:
                stripped = token.strip('"')
                if stripped.endswith(("\\", "/")):
                    parent_dir = Path(stripped)
                    stem_low = ""
                else:
                    p = Path(stripped)
                    parent_dir = p.parent if str(p.parent) else Path(".")
                    stem_low = p.name.lower()
                if parent_dir.exists() and parent_dir.is_dir():
                    matches = sorted(
                        entry.name for entry in parent_dir.iterdir()
                        if entry.name.lower().startswith(stem_low)
                    )
                    if matches:
                        best = str(parent_dir / matches[0])
                        if " " in best:
                            best = f'"{best}"'
                        self.set_current_command(prefix + best)
                        return
            except OSError:
                pass

        cmd_low = cmd.lower()
        for entry in reversed(self._history):
            if entry.lower().startswith(cmd_low) and entry != cmd:
                self.set_current_command(entry)
                return

    def _snap_cursor_to_input(self) -> None:
        start = self._input_start_pos()
        c = self.textCursor()
        if c.position() < start or c.anchor() < start:
            c.movePosition(QTextCursor.MoveOperation.End)
            self.setTextCursor(c)

    def insertFromMimeData(self, source) -> None:
        if not self._prompt_active:
            return
        text = source.text() if source is not None else ""
        if not text:
            return
        sep = " & " if self._shell_kind == "cmd" else "; "
        clean = text.replace("\r\n", sep).replace("\r", sep).replace("\n", sep)
        self._snap_cursor_to_input()
        c = self.textCursor()
        c.insertText(clean, self._char_format("cmd"))
        self.setTextCursor(c)
        self._highlight_active_input()
        self.ensureCursorVisible()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)

        if ctrl and key == Qt.Key.Key_C:
            if self.textCursor().hasSelection():
                self.copy()
            else:
                self.append_output("^C", "sys")
                self._prompt_active = False
                self.interrupt_requested.emit()
            return

        if ctrl and key == Qt.Key.Key_A:
            super().keyPressEvent(event)
            return

        if ctrl and key == Qt.Key.Key_L:
            self.clear_requested.emit()
            return

        if not self._prompt_active:
            if key in (
                Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right,
                Qt.Key.Key_PageUp, Qt.Key.Key_PageDown, Qt.Key.Key_Home, Qt.Key.Key_End,
            ):
                super().keyPressEvent(event)
            return

        if key == Qt.Key.Key_Up:
            if not self._history:
                return
            if self._history_idx == len(self._history):
                self._draft_cmd = self.current_command()
            if self._history_idx > 0:
                self._history_idx -= 1
                self.set_current_command(self._history[self._history_idx])
            return

        if key == Qt.Key.Key_Down:
            if not self._history:
                return
            if self._history_idx < len(self._history) - 1:
                self._history_idx += 1
                self.set_current_command(self._history[self._history_idx])
            else:
                self._history_idx = len(self._history)
                self.set_current_command(self._draft_cmd)
            return

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._commit_current_command()
            return

        if key == Qt.Key.Key_Escape:
            self.set_current_command("")
            self._history_idx = len(self._history)
            self._draft_cmd = ""
            return

        if key == Qt.Key.Key_Tab:
            self._complete_tab()
            return

        start = self._input_start_pos()
        c = self.textCursor()

        if key == Qt.Key.Key_Backspace:
            if c.hasSelection():
                if min(c.anchor(), c.position()) < start:
                    return
                super().keyPressEvent(event)
                self._highlight_active_input()
            elif c.position() > start:
                super().keyPressEvent(event)
                self._highlight_active_input()
            return

        if key == Qt.Key.Key_Delete:
            if c.hasSelection() and min(c.anchor(), c.position()) < start:
                return
            if c.position() < start:
                return
            super().keyPressEvent(event)
            self._highlight_active_input()
            return

        if key == Qt.Key.Key_Left:
            if not shift and c.position() <= start:
                return
            if shift and c.position() <= start and c.anchor() >= start:
                return
            super().keyPressEvent(event)
            return

        if key == Qt.Key.Key_Home:
            mode = QTextCursor.MoveMode.KeepAnchor if shift else QTextCursor.MoveMode.MoveAnchor
            c.setPosition(start, mode)
            self.setTextCursor(c)
            return

        if ctrl and key == Qt.Key.Key_V:
            super().keyPressEvent(event)
            return

        if event.text() and not ctrl:
            self._snap_cursor_to_input()
            self.setCurrentCharFormat(self._char_format("cmd"))
            super().keyPressEvent(event)
            self._highlight_active_input()
            return

        super().keyPressEvent(event)


class PowerShellView(QWidget):
    """Embedded multi-shell console (PowerShell 5.1, PowerShell 7+, CMD) inside Crashing-RDP."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._servers: list[ServerConnection] = []
        self._active_ids: set[str] = set()
        self._worker: Optional[EmbeddedPowerShellWorker] = None
        self._started_once = False
        self._conn_state: str = "idle"
        self._conn_detail: str = ""
        self._suppress_target_restart = False
        self._pending_quick_cmd: Optional[str] = None
        self._shells = detect_available_shells()

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # Compact top control bar
        self.topbar = QFrame()
        self.topbar.setObjectName("ToolbarStrip")
        tl = WrapFlowLayout(self.topbar, margin=8, h_spacing=8, v_spacing=6)

        self.lbl_status = QLabel("● Crashing-POWER")
        self.lbl_status.setObjectName("Mono")
        tl.addWidget(self.lbl_status)

        self.lbl_shell_badge = QLabel("PS 5.1")
        self.lbl_shell_badge.setObjectName("Mono")
        tl.addWidget(self.lbl_shell_badge)

        self.cb_target = QComboBox()
        self.cb_target.setMinimumWidth(185)
        self.cb_target.setMaximumWidth(300)
        self.cb_target.setToolTip(
            tr("Elegí si trabajar en este equipo local o en un servidor conectado", "Choose local PC or a connected server")
        )
        self.cb_target.currentIndexChanged.connect(self._on_target_changed)
        tl.addWidget(self.cb_target)

        self.cb_shell = QComboBox()
        self.cb_shell.setMinimumWidth(175)
        self.cb_shell.setToolTip(
            tr("Alterná entre las versiones de PowerShell y CMD detectadas", "Switch between detected PowerShell versions and CMD")
        )
        for opt in self._shells:
            self.cb_shell.addItem(opt.label, (opt.exe, opt.kind))
        self.cb_shell.currentIndexChanged.connect(self._on_shell_changed)
        tl.addWidget(self.cb_shell)

        self.chk_admin = QCheckBox(tr("Admin (UAC)", "Admin (UAC)"))
        self.chk_admin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_admin.setToolTip(
            tr(
                "Reinicia la consola integrada pidiendo permisos de Administrador (UAC)",
                "Restarts the embedded console requesting Administrator (UAC) elevation",
            )
        )
        self.chk_admin.toggled.connect(self._on_admin_toggled)
        tl.addWidget(self.chk_admin)

        self.btn_quick = QPushButton(tr("  Accesos rápidos ▾", "  Quick access ▾"))
        self.btn_quick.setIcon(svg_icon("terminal", Colors.CYAN, 13))
        self.btn_quick.setCursor(Qt.CursorShape.PointingHandCursor)
        self.quick_menu = QMenu(self)
        self.btn_quick.setMenu(self.quick_menu)
        tl.addWidget(self.btn_quick)

        self.btn_connect = QPushButton(tr("  Reconectar", "  Reconnect"))
        self.btn_connect.setObjectName("PrimaryBtn")
        self.btn_connect.setIcon(svg_icon("refresh", Colors.ON_ACCENT, 13))
        self.btn_connect.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_connect.clicked.connect(self.start_session)
        tl.addWidget(self.btn_connect)

        self.btn_stop = QPushButton(tr("Detener", "Stop"))
        self.btn_stop.setObjectName("DangerBtn")
        self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop.clicked.connect(self.stop_session)
        tl.addWidget(self.btn_stop)

        self.btn_clear = QPushButton(tr("Limpiar", "Clear"))
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.clicked.connect(self.clear_terminal)
        tl.addWidget(self.btn_clear)

        root.addWidget(self.topbar)

        # Full-height direct interactive console (color-coded by active shell)
        self.terminal = _InteractiveConsole(self)
        self.terminal.command_submitted.connect(self._on_command_submitted)
        self.terminal.interrupt_requested.connect(self._on_interrupt)
        self.terminal.clear_requested.connect(self.clear_terminal)
        root.addWidget(self.terminal, 1)

        self._rebuild_target_combo()
        self._apply_shell_visuals()
        self._rebuild_quick_menu()
        self.refresh_theme()

    def _selected_shell(self) -> tuple[str, str]:
        data = self.cb_shell.currentData()
        if isinstance(data, tuple) and len(data) == 2:
            return str(data[0]), str(data[1])
        return ("powershell.exe", "powershell")

    def _apply_shell_visuals(self) -> None:
        _exe, kind = self._selected_shell()
        pal = _SHELL_STYLES.get(kind, _SHELL_STYLES["powershell"])
        self.terminal.set_shell_style(kind)
        self.lbl_shell_badge.setText(pal["badge"])
        self.lbl_shell_badge.setStyleSheet(
            f"font-size: 10.5px; font-weight: 700; color: {pal['badge_fg']}; "
            f"background-color: {pal['bg']}; border: 1px solid {pal['badge_border']}; "
            f"border-radius: 6px; padding: 2px 8px;"
        )

    def _rebuild_quick_menu(self) -> None:
        _exe, kind = self._selected_shell()
        items = _QUICK_COMMANDS_CMD if kind == "cmd" else _QUICK_COMMANDS_PS
        self.quick_menu.clear()
        for label, cmd in items:
            act = self.quick_menu.addAction(label)
            act.triggered.connect(lambda _=False, c=cmd: self.run_quick_command(c))
        self.quick_menu.addSeparator()
        act_cls = self.quick_menu.addAction(tr("Limpiar consola (cls)", "Clear console (cls)"))
        act_cls.triggered.connect(self.clear_terminal)
        act_rst = self.quick_menu.addAction(tr("Reiniciar sesión", "Restart session"))
        act_rst.triggered.connect(self.start_session)

    def set_servers(self, servers: list[ServerConnection], active_ids: Optional[set[str]] = None) -> None:
        self._servers = list(servers)
        if active_ids is not None:
            self._active_ids = set(active_ids)
        self._rebuild_target_combo()

    def set_active_server_ids(self, active_ids: set[str]) -> None:
        if active_ids == self._active_ids:
            return
        self._active_ids = set(active_ids)
        self._rebuild_target_combo()

    def _rebuild_target_combo(self) -> None:
        cur_data = self.cb_target.currentData()
        self._suppress_target_restart = True
        self.cb_target.blockSignals(True)
        self.cb_target.clear()
        self.cb_target.addItem(tr("Equipo local (esta PC)", "Local PC (this machine)"), "__local__")

        active = [s for s in self._servers if s.id in self._active_ids]
        others = [s for s in self._servers if s.id not in self._active_ids]

        for s in active:
            self.cb_target.addItem(
                tr(f"● Conectado · {s.name} ({s.host})", f"● Connected · {s.name} ({s.host})"),
                s.id,
            )
        for s in others:
            self.cb_target.addItem(f"{s.name} ({s.host})", s.id)

        if cur_data:
            idx = self.cb_target.findData(cur_data)
            if idx >= 0:
                self.cb_target.setCurrentIndex(idx)
        self.cb_target.blockSignals(False)
        self._suppress_target_restart = False

    def _selected_connection(self) -> Optional[ServerConnection]:
        tid = self.cb_target.currentData()
        if not tid or tid == "__local__":
            return None
        return next((s for s in self._servers if s.id == tid), None)

    def ensure_started(self) -> None:
        if not self._started_once and self._worker is None:
            self._started_once = True
            self.start_session()
        self.terminal.setFocus()

    def _on_target_changed(self, _index: int) -> None:
        if self._suppress_target_restart or not self._started_once:
            return
        self.start_session()

    def _on_shell_changed(self, _index: int) -> None:
        self._apply_shell_visuals()
        self._rebuild_quick_menu()
        if self._started_once:
            self.terminal.clear_and_reprompt(reprompt=False)
            self.start_session()

    def _on_admin_toggled(self, _checked: bool) -> None:
        if self._started_once:
            self.start_session()

    def start_session(self) -> None:
        self._started_once = True
        self.stop_session(silent=True)
        self.terminal.set_prompt_inactive()
        self._apply_shell_visuals()

        conn = self._selected_connection()
        shell_exe, shell_kind = self._selected_shell()
        as_admin = self.chk_admin.isChecked()
        target_lbl = tr("Equipo local", "Local PC") if conn is None else f"{conn.name} ({conn.host})"
        mode_lbl = "ADMIN (UAC)" if as_admin else tr("estándar", "standard")
        shell_tag = _SHELL_STYLES.get(shell_kind, _SHELL_STYLES["powershell"])["badge"]
        self.terminal.append_output(
            f"─── Crashing-POWER [{shell_tag}] · {target_lbl} · {mode_lbl} ───",
            "sys",
        )
        self._update_status("connecting", "admin" if as_admin else "local")

        wk = EmbeddedPowerShellWorker(
            shell_exe=shell_exe,
            shell_kind=shell_kind,
            as_admin=as_admin,
            target_conn=conn,
            parent=self,
        )
        wk.output_line.connect(self.terminal.append_output)
        wk.prompt_changed.connect(self._on_prompt_changed)
        wk.state_changed.connect(self._update_status)
        self._worker = wk
        wk.start()
        self.terminal.setFocus()

    def stop_session(self, silent: bool = False) -> None:
        self._pending_quick_cmd = None
        if self._worker is not None:
            retire_worker(
                self._worker,
                self._worker.output_line,
                self._worker.prompt_changed,
                self._worker.state_changed,
            )
            self._worker = None
        self.terminal.set_prompt_inactive()
        if not silent:
            self.terminal.append_output(tr("─── Sesión detenida ───", "─── Session stopped ───"), "sys")
            self._update_status("closed", "")

    def shutdown(self) -> None:
        self.stop_session(silent=True)

    def clear_terminal(self) -> None:
        reprompt = self._worker is not None and self._worker.isRunning() and self._conn_state == "ready"
        self.terminal.clear_and_reprompt(reprompt=reprompt)
        self.terminal.setFocus()

    def run_quick_command(self, cmd: str) -> None:
        if self._worker is None or not self._worker.isRunning() or self._conn_state != "ready":
            self._pending_quick_cmd = cmd
            if self._worker is None or not self._worker.isRunning():
                self.start_session()
            return
        self.terminal.submit_external_command(cmd)
        self.terminal.setFocus()

    def _on_command_submitted(self, cmd: str) -> None:
        stripped = (cmd or "").strip()
        if stripped.lower() in ("cls", "clear", "clear-host"):
            self.terminal.clear_and_reprompt(reprompt=True)
            return
        if self._worker is None or not self._worker.isRunning():
            if stripped:
                self._pending_quick_cmd = cmd
            self.start_session()
            return
        self._worker.send_command(cmd)

    def _on_interrupt(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self.terminal.append_output("(reiniciando sesión integrada...)", "sys")
            self.start_session()

    def _on_prompt_changed(self, prompt: str) -> None:
        is_remote = self._selected_connection() is not None
        self.terminal.show_prompt(prompt, is_remote=is_remote)
        if self._pending_quick_cmd is not None:
            cmd = self._pending_quick_cmd
            self._pending_quick_cmd = None
            self.terminal.submit_external_command(cmd)

    def _update_status(self, state: str, detail: str) -> None:
        self._conn_state = state
        self._conn_detail = detail
        conn = self._selected_connection()
        target_short = tr("Local", "Local") if conn is None else (conn.name or conn.host)

        if state == "ready":
            if detail == "admin":
                txt = tr(f"● ADMIN · {target_short}", f"● ADMIN · {target_short}")
                col = Colors.WARNING
            elif detail == "remote":
                txt = tr(f"● Remoto · {target_short}", f"● Remote · {target_short}")
                col = Colors.CYAN
            else:
                txt = f"● {target_short}"
                col = Colors.SUCCESS
        elif state == "connecting":
            txt = tr(f"● Conectando · {target_short}", f"● Connecting · {target_short}")
            col = Colors.WARNING
        elif state == "error":
            txt = tr(f"● Error · {target_short}", f"● Error · {target_short}")
            col = Colors.DANGER
        else:
            txt = tr(f"○ Detenido · {target_short}", f"○ Stopped · {target_short}")
            col = Colors.TEXT_MUTED

        self.lbl_status.setText(txt)
        self.lbl_status.setStyleSheet(f"font-size: 11.5px; font-weight: 700; color: {col}; padding: 0px 4px;")

    def refresh_language(self) -> None:
        self.btn_quick.setText(tr("  Accesos rápidos ▾", "  Quick access ▾"))
        self.btn_connect.setText(tr("  Reconectar", "  Reconnect"))
        self.btn_stop.setText(tr("Detener", "Stop"))
        self.btn_clear.setText(tr("Limpiar", "Clear"))
        self._rebuild_quick_menu()
        self._rebuild_target_combo()
        self._update_status(self._conn_state, self._conn_detail)

    def refresh_theme(self) -> None:
        self.chk_admin.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {Colors.TEXT_PRIMARY};")
        self._apply_shell_visuals()
        self.btn_quick.setIcon(svg_icon("terminal", Colors.CYAN, 13))
        self.btn_connect.setIcon(svg_icon("refresh", Colors.ON_ACCENT, 13))
        self._update_status(self._conn_state, self._conn_detail)
