from __future__ import annotations

from typing import Dict, List, Iterable

ANSWER_KEYS: Dict[str, List[str]] = {"A": [], "B": [], "C": [], "D": []}


def _normalize_key_items(items: Iterable[str]) -> List[str]:
    out: List[str] = []
    for x in items:
        s = str(x).strip().upper()
        if not s:
            continue
        if s not in {"A", "B", "C", "D"}:
            raise ValueError(f"Invalid answer '{x}'. Allowed: A/B/C/D.")
        out.append(s)
    return out


def parse_key_text(text: str) -> List[str]:
    """
    Accepts any of these formats:
      - ABCDABCD...
      - A B C D A ...
      - A,B,C,D,A,...
      - lines with spaces/commas
    Returns list like ["A","B","C",...]
    """
    if text is None:
        return []
    t = str(text).strip().upper()
    if not t:
        return []

    # If looks like plain letters without separators, just take A/B/C/D chars
    if all(ch in {"A", "B", "C", "D"} for ch in t if not ch.isspace()):
        letters = [ch for ch in t if ch in {"A", "B", "C", "D"}]
        return _normalize_key_items(letters)

    # Otherwise split by common separators
    for sep in [",", "\n", "\t", " "]:
        t = t.replace(sep, " ")
    parts = [p for p in t.split(" ") if p]
    return _normalize_key_items(parts)


def set_answer_key(set_no: str, key: Iterable[str], total_questions: int) -> None:
    s = str(set_no).strip().upper()
    if s not in {"A", "B", "C", "D"}:
        raise ValueError("set_no must be A/B/C/D")

    normalized = _normalize_key_items(list(key))
    if len(normalized) != int(total_questions):
        raise ValueError(f"Answer key length for set {s} must be {total_questions}, got {len(normalized)}")

    ANSWER_KEYS[s] = normalized


def get_answer_key(set_no: str) -> List[str]:
    return ANSWER_KEYS.get(str(set_no).strip().upper(), [])