"""Persistent storage for connections, favorites, and thumbnails."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from typing import Optional

from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.models import ServerConnection
from app.core.paths import app_data_dir


class ConnectionStore:
    """Manages reading/writing connections.json and thumbnail images."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        if base_dir is None:
            base_dir = app_data_dir()
        self.base_dir = Path(base_dir)
        self.thumbs_dir = self.base_dir / "thumbnails"
        self.db_path = self.base_dir / "connections.json"
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)
        self._connections: list[ServerConnection] = []
        self.load()

    def load(self) -> list[ServerConnection]:
        if not self.db_path.exists():
            self._connections = []
            return self._connections

        try:
            raw = json.loads(self.db_path.read_text(encoding="utf-8"))
        except Exception:
            self._connections = []
            return self._connections

        if not isinstance(raw, dict):
            self._connections = []
            return self._connections

        items = raw.get("connections", [])
        if not isinstance(items, list):
            self._connections = []
            return self._connections

        loaded: list[ServerConnection] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                conn = ServerConnection.from_dict(item)
                if conn.password:
                    conn.password = decrypt_secret(conn.password)
                loaded.append(conn)
            except Exception:
                continue

        self._connections = loaded
        return self._connections

    def save(self) -> None:
        serialized = []
        for conn in self._connections:
            data = conn.to_dict()
            if conn.remember_credentials and conn.password:
                try:
                    data["password"] = encrypt_secret(conn.password)
                except Exception:
                    data["password"] = ""
            else:
                data["password"] = ""
                if not conn.remember_credentials:
                    data["username"] = ""
                    data["domain"] = ""
            serialized.append(data)

        payload = {
            "version": 1,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "connections": serialized,
        }
        try:
            tmp_path = self.db_path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp_path.replace(self.db_path)
        except OSError:
            pass

    def all(self) -> list[ServerConnection]:
        return list(self._connections)

    def get(self, server_id: str) -> Optional[ServerConnection]:
        for c in self._connections:
            if c.id == server_id:
                return c
        return None

    def upsert(self, conn: ServerConnection) -> ServerConnection:
        for idx, existing in enumerate(self._connections):
            if existing.id == conn.id:
                self._connections[idx] = conn
                self.save()
                return conn
        self._connections.append(conn)
        self.save()
        return conn

    def delete(self, server_id: str) -> bool:
        target = self.get(server_id)
        if not target:
            return False
        thumb = self.thumbnail_path(target)
        if thumb and thumb.exists():
            try:
                thumb.unlink()
            except OSError:
                pass
        try:
            from app.core.notes_store import ServerNotesStore

            ServerNotesStore(self.base_dir).delete_server_data(server_id)
        except Exception:
            pass
        self._connections = [c for c in self._connections if c.id != server_id]
        self.save()
        return True

    def toggle_favorite(self, server_id: str) -> Optional[ServerConnection]:
        conn = self.get(server_id)
        if not conn:
            return None
        conn.is_favorite = not conn.is_favorite
        self.save()
        return conn

    def toggle_pinned_monitor(self, server_id: str) -> Optional[ServerConnection]:
        conn = self.get(server_id)
        if not conn:
            return None
        conn.is_pinned_monitor = not conn.is_pinned_monitor
        self.save()
        return conn

    def set_pinned_monitors(self, server_ids: set[str]) -> None:
        changed = False
        for c in self._connections:
            new_val = c.id in server_ids
            if c.is_pinned_monitor != new_val:
                c.is_pinned_monitor = new_val
                changed = True
        if changed:
            self.save()

    def mark_connected(self, server_id: str) -> Optional[ServerConnection]:
        conn = self.get(server_id)
        if not conn:
            return None
        conn.last_connected = datetime.now().isoformat(timespec="seconds")
        self.save()
        return conn

    def thumbnail_path(self, conn: ServerConnection) -> Path:
        filename = conn.thumbnail_file or f"{conn.id}.png"
        return self.thumbs_dir / filename

    def set_thumbnail_saved(self, server_id: str) -> Optional[Path]:
        conn = self.get(server_id)
        if not conn:
            return None
        conn.thumbnail_file = f"{conn.id}.png"
        self.save()
        return self.thumbnail_path(conn)

    def groups(self) -> list[str]:
        found = sorted({c.group.strip() or "General" for c in self._connections})
        return found if found else ["General"]
