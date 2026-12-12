"""Pure-Python ISO/IEC 18004 QR Code (Byte mode, ECC Level L, Versions 1–6) to SVG renderer."""

from __future__ import annotations

# Capacity (data codewords) and ECC codewords per block for Level L, Versions 1–6 (single block)
_VERSION_SPECS: dict[int, tuple[int, int, list[int]]] = {
    # version: (total_data_codewords, ec_codewords, alignment_centers)
    1: (19, 7, []),
    2: (34, 10, [6, 18]),
    3: (55, 15, [6, 22]),
    4: (80, 20, [6, 26]),
    5: (108, 26, [6, 30]),
    6: (136, 18, [6, 34]),  # Note: V6-L uses 2 blocks of (68 data, 18 ec)
}

# GF(256) lookup tables with primitive polynomial 0x11d
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(ec_len: int) -> list[int]:
    poly = [1]
    for i in range(ec_len):
        factor = [1, _GF_EXP[i]]
        nxt = [0] * (len(poly) + 1)
        for j, a in enumerate(poly):
            for k, b in enumerate(factor):
                nxt[j + k] ^= _gf_mul(a, b)
        poly = nxt
    return poly


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator(ec_len)
    buf = data + [0] * ec_len
    for i in range(len(data)):
        coef = buf[i]
        if coef != 0:
            for j in range(1, len(gen)):
                buf[i + j] ^= _gf_mul(gen[j], coef)
    return buf[len(data) :]


def _choose_version(byte_len: int) -> int:
    # Byte mode overhead: 4-bit mode + 8-bit length + 4-bit terminator = 2 bytes max
    needed = byte_len + 2
    for ver in range(1, 7):
        cap = _VERSION_SPECS[ver][0]
        if needed <= cap:
            return ver
    raise ValueError("Text too long for QR Version 1–6 (max 134 bytes).")


def _build_codewords(payload: bytes, version: int) -> list[int]:
    total_data, ec_per_block, _ = _VERSION_SPECS[version]
    bits: list[int] = []

    def push(val: int, width: int) -> None:
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    push(0b0100, 4)  # Byte mode indicator
    push(len(payload), 8)
    for b in payload:
        push(b, 8)

    max_bits = total_data * 8
    term_len = min(4, max_bits - len(bits))
    push(0, term_len)
    while len(bits) % 8 != 0:
        bits.append(0)

    data_bytes = [
        int("".join(str(b) for b in bits[i : i + 8]), 2)
        for i in range(0, len(bits), 8)
    ]
    pad_cycle = (0xEC, 0x11)
    p = 0
    while len(data_bytes) < total_data:
        data_bytes.append(pad_cycle[p % 2])
        p += 1

    if version == 6:
        # Version 6-L: 2 blocks of 68 data + 18 EC codewords interleaved
        b1, b2 = data_bytes[:68], data_bytes[68:]
        e1, e2 = _rs_encode(b1, ec_per_block), _rs_encode(b2, ec_per_block)
        out: list[int] = []
        for i in range(68):
            out.append(b1[i])
            out.append(b2[i])
        for i in range(ec_per_block):
            out.append(e1[i])
            out.append(e2[i])
        return out

    return data_bytes + _rs_encode(data_bytes, ec_per_block)


def _format_bits(mask: int) -> int:
    # ECC level L = 01 (bits 4..3), mask = 0..7 (bits 2..0)
    data = (0b01 << 3) | mask
    rem = data << 10
    for shift in range(4, -1, -1):
        if rem & (1 << (shift + 10)):
            rem ^= 0x537 << shift
    return ((data << 10) | rem) ^ 0x5412


def encode_qr_matrix(text: str) -> list[list[bool]]:
    """Return a 2D boolean matrix representing a scannable QR code."""
    payload = text.encode("utf-8")
    version = _choose_version(len(payload))
    size = 17 + 4 * version
    codewords = _build_codewords(payload, version)

    matrix: list[list[bool]] = [[False] * size for _ in range(size)]
    is_func: list[list[bool]] = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            matrix[r][c] = val
            is_func[r][c] = True

    # Finder patterns + separators
    def draw_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    dark = (
                        dr in (0, 6)
                        or dc in (0, 6)
                        or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                else:
                    dark = False
                set_func(r, c, dark)

    draw_finder(0, 0)
    draw_finder(0, size - 7)
    draw_finder(size - 7, 0)

    # Alignment patterns
    centers = _VERSION_SPECS[version][2]
    for r_c in centers:
        for c_c in centers:
            if (r_c == 6 and c_c == 6) or (r_c == 6 and c_c == size - 7) or (r_c == size - 7 and c_c == 6):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    dark = max(abs(dr), abs(dc)) != 1
                    set_func(r_c + dr, c_c + dc, dark)

    # Timing patterns
    for i in range(8, size - 8):
        val = (i % 2) == 0
        if not is_func[6][i]:
            set_func(6, i, val)
        if not is_func[i][6]:
            set_func(i, 6, val)

    # Dark module & reserve format info areas
    set_func(size - 8, 8, True)
    for i in range(9):
        if i != 6:
            is_func[8][i] = True
            is_func[i][8] = True
    for i in range(size - 8, size):
        is_func[8][i] = True
        is_func[i][8] = True

    # Place data bits in zigzag order
    bit_stream = [((cw >> shift) & 1) == 1 for cw in codewords for shift in range(7, -1, -1)]
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[r][c]:
                    matrix[r][c] = bit_stream[bit_idx] if bit_idx < len(bit_stream) else False
                    bit_idx += 1
        upward = not upward
        col -= 2

    # Apply mask 0: (r + c) % 2 == 0
    mask = 0
    for r in range(size):
        for c in range(size):
            if not is_func[r][c] and (r + c) % 2 == 0:
                matrix[r][c] = not matrix[r][c]

    # Write format info bits
    fmt = _format_bits(mask)
    for i in range(6):
        bit = bool((fmt >> i) & 1)
        matrix[8][i] = bit
        matrix[size - 1 - i][8] = bit
    matrix[8][7] = bool((fmt >> 6) & 1)
    matrix[8][8] = bool((fmt >> 7) & 1)
    matrix[7][8] = bool((fmt >> 8) & 1)
    matrix[size - 7][8] = bool((fmt >> 6) & 1)
    matrix[8][size - 8] = bool((fmt >> 7) & 1)
    matrix[8][size - 7] = bool((fmt >> 8) & 1)
    for i in range(9, 15):
        bit = bool((fmt >> i) & 1)
        matrix[14 - i][8] = bit
        matrix[8][size - 15 + i] = bit

    return matrix


def render_qr_svg(text: str, scale: int = 8, border: int = 4) -> str:
    """Render a crisp, scannable SVG QR code string for `text`."""
    matrix = encode_qr_matrix(text)
    size = len(matrix)
    total = (size + 2 * border) * scale
    rects: list[str] = []
    for r, row in enumerate(matrix):
        for c, dark in enumerate(row):
            if dark:
                x = (c + border) * scale
                y = (r + border) * scale
                rects.append(f'<rect x="{x}" y="{y}" width="{scale}" height="{scale}"/>')
    path_group = "".join(rects)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{total}" height="{total}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<g fill="#0f172a">{path_group}</g>'
        f"</svg>"
    )
