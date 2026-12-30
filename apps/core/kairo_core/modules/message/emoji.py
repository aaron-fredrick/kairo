import unicodedata

_JOINER = "\u200d"
_KEYCAP = "\u20e3"
# Invisible letters that some flags are spelled with.
_FLAG_TAGS = range(0xE0020, 0xE0080)


def require_emoji(text: str) -> str:
    """Refuse anything but emoji: a reaction is not a way to write under someone's message."""
    is_keycap = text.endswith(_KEYCAP) and text[0] in "0123456789#*"
    symbols = text[1:] if is_keycap else text
    has_symbol = is_keycap or any(unicodedata.category(char) == "So" for char in symbols)
    if not has_symbol or not all(_may_be_in_emoji(char) for char in symbols):
        raise ValueError("must be an emoji")
    return text


def _may_be_in_emoji(char: str) -> bool:
    return (
        unicodedata.category(char) in ("So", "Sk", "Mn", "Me")
        or char == _JOINER
        or ord(char) in _FLAG_TAGS
    )
