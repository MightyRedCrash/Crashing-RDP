"""Persistent portable user preferences (theme, accent, refresh, tile layout, local pin)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from app.core.i18n import VALID_LANGUAGES, detect_system_language, normalize_language
from app.core.paths import app_data_dir

VALID_THEMES = (
    "dark",
    "portal2",
    "black_mesa",
    "matrix",
    "scifi",
    "older_brother",
    "vapewave",
    "frost_throne",
)
VALID_ACCENTS = ("blue", "green", "red", "yellow", "magenta")
VALID_REFRESH_SECS = (1, 2, 5)


class AppSettings:
    """Stores portable UI preferences atomically in data/settings.json."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self.base_dir = Path(base_dir) if base_dir else app_data_dir()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.base_dir / "settings.json"

        self.theme: str = "dark"
        self.accent: str = "blue"
        self.refresh_sec: int = 2
        self.local_pinned: bool = False
        self.tile_sizes: dict[str, list[int]] = {}
        self.tile_order: list[str] = []
        self.window_geometry: Optional[list[int]] = None
        self.window_maximized: bool = False
        self.sidebar_expanded: bool = True
        self.skip_update_version: str = ""
        self.language: str = detect_system_language()
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(data, dict):
            return
        t = str(data.get("theme", "dark")).lower()
        a = str(data.get("accent", "blue")).lower()
        try:
            r = int(data.get("refresh_sec", 2) or 2)
        except (TypeError, ValueError):
            r = 2
        self.theme = t if t in VALID_THEMES else "dark"
        self.accent = a if a in VALID_ACCENTS else "blue"
        self.refresh_sec = r if r in VALID_REFRESH_SECS else 2
        self.local_pinned = bool(data.get("local_pinned", False))
        self.window_maximized = bool(data.get("window_maximized", False))
        self.sidebar_expanded = bool(data.get("sidebar_expanded", True))
        self.skip_update_version = str(data.get("skip_update_version", "") or "").strip()
        raw_lang = str(data.get("language", "") or "").strip().lower()
        if raw_lang in VALID_LANGUAGES:
            self.language = raw_lang
        else:
            self.language = detect_system_language()

        raw_geom = data.get("window_geometry")
        self.window_geometry = None
        if isinstance(raw_geom, (list, tuple)) and len(raw_geom) == 4:
            try:
                gx, gy, gw, gh = int(raw_geom[0]), int(raw_geom[1]), int(raw_geom[2]), int(raw_geom[3])
                if gw >= 800 and gh >= 540:
                    gw = max(960, min(7680, gw))
                    gh = max(640, min(4320, gh))
                    self.window_geometry = [gx, gy, gw, gh]
            except (TypeError, ValueError):
                self.window_geometry = None

        raw_sizes = data.get("tile_sizes", {})
        cleaned: dict[str, list[int]] = {}
        if isinstance(raw_sizes, dict):
            for sid, pair in raw_sizes.items():
                if isinstance(pair, (list, tuple)) and len(pair) == 2:
                    try:
                        w = max(240, min(3840, int(pair[0])))
                        h = max(220, min(1600, int(pair[1])))
                        cleaned[str(sid)] = [w, h]
                    except (TypeError, ValueError):
                        continue
        self.tile_sizes = cleaned

        raw_order = data.get("tile_order", [])
        if isinstance(raw_order, list):
            seen: set[str] = set()
            order: list[str] = []
            for item in raw_order:
                sid = str(item)
                if sid and sid not in seen:
                    seen.add(sid)
                    order.append(sid)
            self.tile_order = order
        else:
            self.tile_order = []

    def set_window_state(
        self,
        geometry: Optional[list[int]],
        maximized: bool,
        sidebar_expanded: bool,
    ) -> None:
        if isinstance(geometry, (list, tuple)) and len(geometry) == 4:
            try:
                gx, gy, gw, gh = int(geometry[0]), int(geometry[1]), int(geometry[2]), int(geometry[3])
                self.window_geometry = [gx, gy, max(960, min(7680, gw)), max(640, min(4320, gh))]
            except (TypeError, ValueError):
                pass
        self.window_maximized = bool(maximized)
        self.sidebar_expanded = bool(sidebar_expanded)
        self.save()

    def set_local_pinned(self, pinned: bool) -> None:
        if self.local_pinned != bool(pinned):
            self.local_pinned = bool(pinned)
            self.save()

    def set_tile_order(self, order: list[str]) -> None:
        self.tile_order = list(dict.fromkeys(str(s) for s in order if s))
        self.save()

    def set_tile_layout(self, order: list[str], sizes: dict[str, tuple[int, int]]) -> None:
        if order:
            self.tile_order = list(dict.fromkeys(str(s) for s in order if s))
        for sid, pair in sizes.items():
            if pair and len(pair) == 2:
                self.tile_sizes[str(sid)] = [
                    max(240, min(3840, int(pair[0]))),
                    max(220, min(1600, int(pair[1]))),
                ]
        self.save()

    def get_tile_size(self, server_id: str) -> Optional[tuple[int, int]]:
        pair = self.tile_sizes.get(server_id)
        if pair and len(pair) == 2:
            return int(pair[0]), int(pair[1])
        return None

    def set_tile_size(self, server_id: str, width: int, height: int) -> None:
        self.tile_sizes[server_id] = [
            max(240, min(3840, int(width))),
            max(220, min(1600, int(height))),
        ]
        self.save()

    def clear_tile_size(self, server_id: str) -> None:
        if server_id in self.tile_sizes:
            self.tile_sizes.pop(server_id, None)
            self.save()

    def reset_tile_layout(self) -> None:
        """Clears all custom tile dimensions and custom drag order so tiles reflow responsively."""
        if self.tile_sizes or self.tile_order:
            self.tile_sizes.clear()
            self.tile_order.clear()
            self.save()

    def remove_server(self, server_id: str) -> None:
        changed = False
        if server_id in self.tile_sizes:
            self.tile_sizes.pop(server_id, None)
            changed = True
        if server_id in self.tile_order:
            self.tile_order = [s for s in self.tile_order if s != server_id]
            changed = True
        if changed:
            self.save()

    def set_skip_update_version(self, ver: str) -> None:
        cleaned = str(ver or "").strip()
        if self.skip_update_version != cleaned:
            self.skip_update_version = cleaned
            self.save()

    def set_language(self, lang: str) -> None:
        cleaned = normalize_language(lang)
        if self.language != cleaned:
            self.language = cleaned
            self.save()

    def save(self) -> None:
        payload = {
            "theme": self.theme,
            "accent": self.accent,
            "refresh_sec": self.refresh_sec,
            "local_pinned": self.local_pinned,
            "tile_sizes": self.tile_sizes,
            "tile_order": self.tile_order,
            "window_geometry": self.window_geometry,
            "window_maximized": self.window_maximized,
            "sidebar_expanded": self.sidebar_expanded,
            "skip_update_version": self.skip_update_version,
            "language": self.language,
        }
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass
