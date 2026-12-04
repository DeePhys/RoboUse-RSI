# Adapted from XPolicyLab; see LICENSE.
"""Decode RoboDojo observations stored with the XPolicyLab image convention.

OpenCV returns RGB directly for legacy channel-reversed buffers. A JPEG
carrying the XPL-RGB1 comment uses standard channel order and needs a swap.
"""

import cv2
import numpy as np

_RGB_MARKER_PAYLOAD = b"XPL-RGB1"

_JPEG_PAD = 0xFF
_JPEG_STUFF = 0x00
_JPEG_TEM = 0x01
_JPEG_RST_FIRST = 0xD0
_JPEG_RST_LAST = 0xD7
_JPEG_SOI = 0xD8
_JPEG_EOI = 0xD9
_JPEG_SOS = 0xDA
_JPEG_COM = 0xFE

_COM_SEGMENT_LENGTH_BYTES = 2
_RGB_MARKER_SEGMENT_LENGTH = len(_RGB_MARKER_PAYLOAD) + _COM_SEGMENT_LENGTH_BYTES


def _normalize_image_buffer(image_bit):
    """Unwrap HDF5 byte columns and make array buffers contiguous for OpenCV."""
    if isinstance(image_bit, np.ndarray) and image_bit.dtype.kind in {"S", "U"}:
        image_bit = image_bit.item() if image_bit.ndim == 0 else image_bit.tobytes()

    if isinstance(image_bit, str):
        image_bit = image_bit.encode("utf-8")
    elif isinstance(image_bit, memoryview):
        image_bit = image_bit.tobytes()

    if isinstance(image_bit, (bytes, bytearray)):
        # Fixed-width HDF5 byte columns pad the tail with NUL. Stripping is safe
        # for what is actually stored: a JPEG ends with FF D9 and a PNG with the
        # fixed IEND CRC, so neither can end in NUL. A RIFF container such as
        # WebP pads itself to an even length with NUL and would be damaged.
        image_bit = image_bit.rstrip(b"\0")
    elif isinstance(image_bit, np.ndarray):
        image_bit = np.ascontiguousarray(image_bit)

    return image_bit


def _has_rgb_marker(view: memoryview) -> bool:
    """Look for the RGB comment among JPEG header segments before the scan data."""
    size = len(view)

    if size < 4 or view[0] != _JPEG_PAD or view[1] != _JPEG_SOI:
        return False

    offset = 2

    while offset + 4 <= size:
        if view[offset] != _JPEG_PAD:
            return False

        marker = view[offset + 1]

        if marker == _JPEG_PAD:  # fill byte ahead of the real marker
            offset += 1
            continue

        if marker == _JPEG_STUFF:  # only valid inside entropy-coded data
            return False

        if marker in (_JPEG_TEM, _JPEG_SOI, _JPEG_EOI) or (
            _JPEG_RST_FIRST <= marker <= _JPEG_RST_LAST
        ):
            offset += 2
            continue

        if marker == _JPEG_SOS:  # entropy-coded data starts; no header left
            return False

        length = (view[offset + 2] << 8) | view[offset + 3]

        if length < _COM_SEGMENT_LENGTH_BYTES:
            return False

        if marker == _JPEG_COM and length == _RGB_MARKER_SEGMENT_LENGTH:
            payload = view[offset + 4 : offset + 2 + length]
            if bytes(payload) == _RGB_MARKER_PAYLOAD:
                return True

        offset += 2 + length

    return False


def _decode_single_image_bit(image_bit):
    """Decode one encoded image buffer into an HWC uint8 RGB array."""
    image_bit = _normalize_image_buffer(image_bit)

    encoded = np.frombuffer(image_bit, dtype=np.uint8)
    image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)

    if image is None:
        buffer_length = len(image_bit) if hasattr(image_bit, "__len__") else "?"
        buffer_size = getattr(image_bit, "size", buffer_length)
        raise ValueError(
            f"Failed to decode image bits (type={type(image_bit).__name__}, size={buffer_size})."
        )

    if _has_rgb_marker(memoryview(encoded)):
        image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

    return image


def _decode_image_bit_sequence(image_bits):
    frames = []

    for index, image_bit in enumerate(image_bits):
        try:
            frames.append(decode_image_bit(image_bit))
        except ValueError as exc:
            raise ValueError(f"Frame {index}: {exc}") from exc

    if not frames:
        return np.zeros((0,), dtype=np.uint8)

    return np.stack(frames, axis=0)


def decode_image_bit(image_bits):
    """Decode one encoded image or a batch of encoded rows to RGB. Preserve the batch
    dimension for two-dimensional byte arrays.
    """
    if isinstance(image_bits, (bytes, bytearray, memoryview, str)):
        return _decode_single_image_bit(image_bits)

    if isinstance(image_bits, np.ndarray):
        if image_bits.dtype.kind in {"S", "U", "O"}:
            if image_bits.ndim == 0:
                return _decode_single_image_bit(image_bits.item())
            return _decode_image_bit_sequence(image_bits)

        if image_bits.dtype == np.uint8:
            if image_bits.ndim == 1:
                return _decode_single_image_bit(image_bits)
            if image_bits.ndim == 2:
                return _decode_image_bit_sequence(image_bits)

        return image_bits

    if isinstance(image_bits, (list, tuple)):
        return _decode_image_bit_sequence(image_bits)

    return _decode_single_image_bit(image_bits)
