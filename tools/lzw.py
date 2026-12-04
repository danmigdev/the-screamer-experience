"""Screamer LZW decoder (reimplementation of STARTH.EXE sub_04D360/04D3FC/04D4C4/04D844).

Format, as implemented by the game:
    - variable-width codes, LSB-first bit packing, 9 bits initially, 12 bits maximum
    - 256 = clear (reset to 9 bits, next free code 258), 257 = end of stream
    - width grows when the next free code reaches 2^width (GIF semantics)
    - after a clear, the next code is a literal byte
    - KwKwK case: code == next free code -> previous string + its first byte
"""

CLEAR = 256
END = 257
FIRST_FREE = 258
MAX_BITS = 12


class LzwError(Exception):
    pass


def decode(src: bytes, limit: int = None, *, strict_limit: bool = False) -> bytes:
    """Decode with the game's output limit; strict extraction rejects entry overflow."""
    if strict_limit and (type(limit) is not int or limit <= 0):
        raise ValueError('Strict decoding requires a positive output limit')
    data = bytes(src) + b"\0\0\0"
    nbits = len(src) * 8
    bitpos = 0
    width = 9
    max_code = 1 << width
    next_code = FIRST_FREE
    table = [bytes([i]) for i in range(256)] + [b"", b""] + [b""] * (4096 - FIRST_FREE)
    out = bytearray()
    prev = None

    while bitpos + width <= nbits:
        p = bitpos >> 3
        code = ((data[p] | (data[p + 1] << 8) | (data[p + 2] << 16)) >> (bitpos & 7)) & (max_code - 1)
        bitpos += width
        if code == END:
            break
        if code == CLEAR:
            width = 9
            max_code = 1 << width
            next_code = FIRST_FREE
            prev = None
            continue
        if prev is None:
            if code > 255:
                raise LzwError("first code after clear is not a literal: %d" % code)
            entry = table[code]
        elif code < next_code:
            entry = table[code]
            if next_code < 4096:
                table[next_code] = prev + entry[:1]
                next_code += 1
        elif code == next_code:
            entry = prev + prev[:1]
            if next_code < 4096:
                table[next_code] = entry
                next_code += 1
        else:
            raise LzwError("invalid code %d (next free %d) at bit %d" % (code, next_code, bitpos - width))
        if strict_limit and len(out) + len(entry) > limit:
            raise LzwError('decoded entry exceeds declared output length')
        out += entry
        prev = entry
        if limit is not None and len(out) >= limit:
            return bytes(out[:limit])
        if next_code >= max_code and width < MAX_BITS:
            width += 1
            max_code <<= 1
    return bytes(out)
