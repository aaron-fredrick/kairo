import pytest

from kairo_core.modules.message.emoji import require_emoji


@pytest.mark.parametrize("text", ["abc", "a", "7", "<b>", "\u0441", "\U0001f44d!"])
def test_text_is_refused(text):
    with pytest.raises(ValueError, match="emoji"):
        require_emoji(text)


@pytest.mark.parametrize(
    "emoji", ["\U0001f44d", "\u2764\ufe0f", "1\ufe0f\u20e3", "\U0001f469\u200d\U0001f4bb"]
)
def test_single_and_composed_emoji_are_accepted(emoji):
    assert require_emoji(emoji) == emoji
