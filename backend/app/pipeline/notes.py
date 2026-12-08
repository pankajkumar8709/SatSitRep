"""Plain-text helpers with no numpy or scipy, so the deployed API can import them."""
from __future__ import annotations


def split_note(note: str | None) -> tuple[str | None, str | None]:
    """'[code] text' -> (code, text). Notes without a prefix return (None, note)."""
    if not note or not note.startswith("["):
        return None, note
    end = note.find("]")
    return note[1:end], note[end + 1:].strip()
