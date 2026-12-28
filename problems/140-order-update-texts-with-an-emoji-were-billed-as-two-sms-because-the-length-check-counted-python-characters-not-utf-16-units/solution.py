"""Keep order-update SMS inside one billed segment even when they contain emoji.

The notification service trimmed every non-GSM text (emoji, Hindi, ...) to 70
characters with ``text[:70]``, because a single UCS-2 SMS holds 70 characters.
But carriers count UTF-16 *code units*, and an emoji outside the Basic
Multilingual Plane takes two of them. Python's ``len`` counts it as one, so
"trimmed" messages were 71-72 units long and were sent, and billed, as two
concatenated segments.

The fix measures text in UTF-16 code units and trims on code-point boundaries,
so a two-unit emoji is either kept whole or dropped, never split in half.
"""
from __future__ import annotations

import string

GSM_SINGLE_SEGMENT = 160
GSM_PER_PART = 153          # 7 septets per part go to the concatenation header
UCS2_SINGLE_SEGMENT = 70
UCS2_PER_PART = 67          # 3 units per part go to the concatenation header
ELLIPSIS = "…"              # one UTF-16 unit, forces UCS-2 (already the case here)

# A conservative subset of the GSM 03.38 basic alphabet. Characters outside it
# (emoji, accented letters not in GSM, Devanagari, ...) force UCS-2 encoding.
GSM_SAFE_CHARACTERS = set(string.ascii_letters + string.digits + " .,!?-:;'\"()/@&%+=#*$\n")


def naive_trim(text: str) -> str:
    """Original code: trim to 70 Python characters (code points)."""
    return text[:UCS2_SINGLE_SEGMENT]


def is_gsm_text(text: str) -> bool:
    """True if every character can be sent in the 7-bit GSM alphabet."""
    for char in text:
        if char not in GSM_SAFE_CHARACTERS:
            return False
    return True


def utf16_units(text: str) -> int:
    """Length as a carrier counts it for UCS-2/UTF-16 messages."""
    # Characters above U+FFFF are stored as a surrogate pair: 4 bytes, 2 units.
    return len(text.encode("utf-16-le")) // 2


def sms_segments(text: str) -> int:
    """Number of segments the carrier will bill for this text."""
    if is_gsm_text(text):
        length, single, per_part = len(text), GSM_SINGLE_SEGMENT, GSM_PER_PART
    else:
        length, single, per_part = utf16_units(text), UCS2_SINGLE_SEGMENT, UCS2_PER_PART
    if length <= single:
        return 1
    # Ceiling division: a partly filled last part is still a whole part.
    return -(-length // per_part)


def trim_to_utf16_units(text: str, max_units: int) -> str:
    """Longest prefix of whole code points that fits in ``max_units`` units."""
    kept = []
    used_units = 0
    for char in text:
        char_units = utf16_units(char)
        if used_units + char_units > max_units:
            break
        kept.append(char)
        used_units += char_units
    return "".join(kept)


def fit_one_segment(text: str) -> str:
    """Return the text unchanged if it fits one SMS, else trimmed with an ellipsis."""
    if sms_segments(text) == 1:
        return text
    if is_gsm_text(text):
        # Adding "…" would switch the message to UCS-2, so mark the cut with dots.
        return text[: GSM_SINGLE_SEGMENT - 3] + "..."
    room_for_text = UCS2_SINGLE_SEGMENT - utf16_units(ELLIPSIS)
    return trim_to_utf16_units(text, room_for_text) + ELLIPSIS
