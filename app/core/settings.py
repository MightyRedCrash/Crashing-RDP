"""Persistent portable user preferences (theme, accent, refresh, tile layout, local pin)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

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

        raw_sizes = data.get("tile_sizes", {})
        cleaned: dict[str, list[int]] = {}
        if isinstance(raw_sizes, dict):
            for sid, pair in raw_sizes.items():
                if isinstance(pair, (list, tuple)) and len(pair) == 2:
                    try:
                        w = max(250, min(1800, int(pair[0])))
                        h = max(230, min(860, int(pair[1])))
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

    def set_local_pinned(self, pinned: bool) -> None:
        if self.local_pinned != bool(pinned):
            self.local_pinned = bool(pinned)
            self.save()

    def set_tile_order(self, order: list[str]) -> None:
        self.tile_order = list(dict.fromkeys(str(s) for s in order if s))
        self.save()

    def get_tile_size(self, server_id: str) -> Optional[tuple[int, int]]:
        pair = self.tile_sizes.get(server_id)
        if pair and len(pair) == 2:
            return int(pair[0]), int(pair[1])
        return None

    def set_tile_size(self, server_id: str, width: int, height: int) -> None:
        self.tile_sizes[server_id] = [
            max(250, min(1800, int(width))),
            max(230, min(860, int(height))),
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

    def save(self) -> None:
        payload = {
            "theme": self.theme,
            "accent": self.accent,
            "refresh_sec": self.refresh_sec,
            "local_pinned": self.local_pinned,
            "tile_sizes": self.tile_sizes,
            "tile_order": self.tile_order,
        }
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass
