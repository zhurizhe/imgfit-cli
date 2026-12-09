from pathlib import Path

from .batch import Options


def encode(source: Path, options: Options) -> bytes:
    """Return a validated static image including final metadata, or raise ValueError.

    The codec owns decoding, display orientation, dimensions, metadata and candidate
    selection. The batch layer checks the final byte budget and commits the result.
    """
    raise ValueError("image codec is not implemented")
