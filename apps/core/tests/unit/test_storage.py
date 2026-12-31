import pytest

from kairo_core.infra.storage import LocalFileStorage


@pytest.mark.parametrize("key", ["../x", "/x", "a/../../x", "..\\x", "C:/x", ""])
async def test_storage_keys_stay_inside(tmp_path, key):
    with pytest.raises(ValueError, match="unsafe"):
        await LocalFileStorage(tmp_path).get(key)
