"""Generated usernames such as `quiet-otter-4821`."""

import secrets
from functools import cache
from importlib.resources import files


@cache
def _load_words(filename: str) -> tuple[str, ...]:
    text = files(__package__).joinpath("words", filename).read_text(encoding="utf-8")
    return tuple(line.strip().lower() for line in text.splitlines() if line.strip())


def generate_guest_username() -> str:
    adjective = secrets.choice(_load_words("adjectives.txt"))
    noun = secrets.choice(_load_words("nouns.txt"))
    return f"{adjective}-{noun}-{1000 + secrets.randbelow(9000)}"
