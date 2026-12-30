"""Where files are kept in the storage."""


def blob_key(content_hash: str) -> str:
    return f"blobs/sha256/{content_hash[:2]}/{content_hash[2:4]}/{content_hash}"


def thumbnail_key(content_hash: str, size: str) -> str:
    return f"thumbnails/sha256/{content_hash[:2]}/{content_hash[2:4]}/{content_hash}_{size}.webp"


def avatar_key(avatar_hash: str, size: str) -> str:
    return f"pfps/{avatar_hash}_{size}.webp"
