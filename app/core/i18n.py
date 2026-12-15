from __future__ import annotations

import ctypes
import locale
import os
import sys

VALID_LANGUAGES: tuple[str, ...] = ("es", "en")
_CURRENT_LANGUAGE: str = "es"


def detect_system_language() -> str:
    """Detect OS UI language: 'es' if Spanish, otherwise 'en'."""
    if sys.platform == "win32":
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            # Primary language ID is the lower 10 bits; Spanish = 0x0A
            if (int(lang_id) & 0x03FF) == 0x0A:
                return "es"
            return "en"
        except Exception:
            pass

    candidates: list[str] = []
    try:
        loc, _ = locale.getlocale()
        if loc:
            candidates.append(loc)
    except Exception:
        pass
    try:
        loc, _ = locale.getdefaultlocale()  # type: ignore[deprecated]
        if loc:
            candidates.append(loc)
    except Exception:
        pass
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        val = os.environ.get(var, "")
        if val:
            candidates.append(val)

    for raw in candidates:
        norm = str(raw).strip().lower()
        if norm.startswith("es") or "spanish" in norm or "español" in norm:
            return "es"
    return "en"


def normalize_language(lang: str) -> str:
    cleaned = str(lang or "").strip().lower()
    if cleaned.startswith("es"):
        return "es"
    if cleaned in VALID_LANGUAGES:
        return cleaned
    return "en"


def get_language() -> str:
    return _CURRENT_LANGUAGE


def set_language(lang: str) -> str:
    global _CURRENT_LANGUAGE
    _CURRENT_LANGUAGE = normalize_language(lang)
    return _CURRENT_LANGUAGE


def tr(es: str, en: str) -> str:
    return es if _CURRENT_LANGUAGE == "es" else en
