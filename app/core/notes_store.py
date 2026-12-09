"""Per-server DPAPI-encrypted persistent storage for Shared Notepad and Clipboard History."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import uuid

from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.paths import app_data_dir

_MAX_HISTORY_ITEMS = 60
_MAX_ENTRY_CHARS = 20_000


def _safe_encrypt(text: str) -> str:
    if not text:
        return ""
    try:
        return encrypt_secret(text)
    except Exception:
        return text


class ServerNotesStore:
    """Persists each server's shared notes and copy/paste clipboard history under data/notes/."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.notes_dir = (base_dir or app_data_dir()) / "notes"
        self.notes_dir.mkdir(parents=True, exist_ok=True)

    def _file_for(self, server_id: str) -> Path:
        safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", (server_id or "default").strip()) or "default"
        return self.notes_dir / f"{safe}.json"

    def load(self, server_id: str) -> dict:
        path = self._file_for(server_id)
        if not path.exists():
            return {"notes": "", "updated_at": "", "clipboard_history": []}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return {"notes": "", "updated_at": "", "clipboard_history": []}
            raw_notes = str(raw.get("notes") or "")
            notes = decrypt_secret(raw_notes) if raw_notes else ""
            updated_at = str(raw.get("updated_at") or "")
            hist_raw = raw.get("clipboard_history")
            history: list[dict] = []
            if isinstance(hist_raw, list):
                for item in hist_raw[:_MAX_HISTORY_ITEMS]:
                    if isinstance(item, dict):
                        enc_txt = str(item.get("text") or "")
                        dec_txt = decrypt_secret(enc_txt) if enc_txt else ""
                        if dec_txt:
                            history.append(
                                {
                                    "id": str(item.get("id") or uuid.uuid4().hex[:10]),
                                    "text": dec_txt,
                                    "ts": str(item.get("ts") or ""),
                                    "source": str(item.get("source") or "Compartido"),
                                }
                            )
            return {"notes": notes, "updated_at": updated_at, "clipboard_history": history}
        except Exception:
            return {"notes": "", "updated_at": "", "clipboard_history": []}

    def _save_decrypted(self, server_id: str, data: dict) -> None:
        path = self._file_for(server_id)
        enc_history = [
            {
                "id": h["id"],
                "text": _safe_encrypt(h["text"]),
                "ts": h.get("ts", ""),
                "source": h.get("source", "Compartido"),
            }
            for h in data.get("clipboard_history", [])[:_MAX_HISTORY_ITEMS]
            if h.get("text")
        ]
        payload = {
            "version": 2,
            "notes": _safe_encrypt(str(data.get("notes") or "")),
            "updated_at": str(data.get("updated_at") or ""),
            "clipboard_history": enc_history,
        }
        try:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass

    def save_notes(self, server_id: str, notes: str) -> None:
        data = self.load(server_id)
        data["notes"] = notes
        data["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._save_decrypted(server_id, data)

    def add_clipboard_entry(self, server_id: str, text: str, source: str = "Compartido") -> dict | None:
        """Adds or promotes a copied/pasted text entry in this server's clipboard history."""
        if not text or not text.strip():
            return None
        clipped = text[:_MAX_ENTRY_CHARS]
        data = self.load(server_id)
        history: list[dict] = data["clipboard_history"]

        now_ts = datetime.now().strftime("%H:%M:%S")
        if history and history[0]["text"] == clipped:
            history[0]["ts"] = now_ts
            if source:
                history[0]["source"] = source
            self._save_decrypted(server_id, data)
            return history[0]

        history = [h for h in history if h["text"] != clipped]
        entry = {
            "id": uuid.uuid4().hex[:10],
            "text": clipped,
            "ts": now_ts,
            "source": source or "Compartido",
        }
        history.insert(0, entry)
        data["clipboard_history"] = history[:_MAX_HISTORY_ITEMS]
        self._save_decrypted(server_id, data)
        return entry

    def remove_clipboard_entry(self, server_id: str, entry_id: str) -> None:
        data = self.load(server_id)
        data["clipboard_history"] = [h for h in data["clipboard_history"] if h["id"] != entry_id]
        self._save_decrypted(server_id, data)

    def clear_clipboard_history(self, server_id: str) -> None:
        data = self.load(server_id)
        data["clipboard_history"] = []
        self._save_decrypted(server_id, data)

    def delete_server_data(self, server_id: str) -> None:
        path = self._file_for(server_id)
        if path.exists():
            try:
                path.unlink()
            except OSError:
                pass
