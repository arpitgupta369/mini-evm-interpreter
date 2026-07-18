"""
mini-evm-interpreter :: assembler.py
=====================================
A two-pass assembler that turns human-readable EVM assembly into bytecode.

Syntax
------
  * One instruction (or label) per line.
  * Comments start with '#' or ';' and run to end of line.
  * A label is `name:` (it marks the byte offset of the next instruction).
  * `PUSH <int>`    pushes an integer literal (decimal, or 0x-hex). The narrowest
                    PUSH1..PUSH32 that fits is chosen automatically.
  * `PUSH <label>`  pushes the resolved byte offset of `label`, always encoded as
                    a fixed-width PUSH2 so offsets stay stable between the two
                    passes.
  * All other mnemonics (ADD, MSTORE, JUMPDEST, DUP1, SWAP2, STOP, ...) map
    straight to their opcode byte.

Pass 1 walks the instructions to compute every label's byte offset.
Pass 2 emits the bytecode now that all offsets are known.
"""

from __future__ import annotations
from evm import OPCODES


def _parse_int(token: str) -> int:
    token = token.strip()
    if token.lower().startswith("0x"):
        return int(token, 16)
    return int(token, 10)


def _push_bytes_for_int(value: int) -> bytes:
    """Encode `PUSH<n> value` choosing the smallest width that fits."""
    if value < 0:
        raise ValueError("PUSH value must be non-negative")
    if value == 0:
        body = b"\x00"
    else:
        nbytes = (value.bit_length() + 7) // 8
        body = value.to_bytes(nbytes, "big")
    if len(body) > 32:
        raise ValueError("PUSH value exceeds 32 bytes")
    opcode = 0x5F + len(body)          # PUSH<len>
    return bytes([opcode]) + body


def _tokenize(source: str):
    """Yield (line_no, mnemonic, operand-or-None) and record label definitions."""
    items = []
    for line_no, raw in enumerate(source.splitlines(), start=1):
        # strip comments
        for marker in ("#", ";"):
            idx = raw.find(marker)
            if idx != -1:
                raw = raw[:idx]
        line = raw.strip()
        if not line:
            continue
        # a line may be "label:" possibly followed by an instruction
        while ":" in line:
            label, _, rest = line.partition(":")
            items.append((line_no, "__LABEL__", label.strip()))
            line = rest.strip()
            if not line:
                break
        if not line:
            continue
        parts = line.split(None, 1)
        mnemonic = parts[0].upper()
        operand = parts[1].strip() if len(parts) > 1 else None
        items.append((line_no, mnemonic, operand))
    return items


def assemble(source: str) -> bytes:
    items = _tokenize(source)

    # ---- Pass 1: compute the byte offset of every label. ----
    labels = {}
    offset = 0
    for line_no, mnemonic, operand in items:
        if mnemonic == "__LABEL__":
            if operand in labels:
                raise ValueError("duplicate label '%s' (line %d)" % (operand, line_no))
            labels[operand] = offset
            continue
        if mnemonic == "PUSH":
            if operand is None:
                raise ValueError("PUSH needs an operand (line %d)" % line_no)
            if _is_int_literal(operand):
                offset += len(_push_bytes_for_int(_parse_int(operand)))
            else:
                offset += 3          # PUSH2 + 2 bytes for a label reference
        else:
            if mnemonic not in OPCODES:
                raise ValueError("unknown mnemonic '%s' (line %d)" % (mnemonic, line_no))
            offset += 1

    # ---- Pass 2: emit bytecode. ----
    out = bytearray()
    for line_no, mnemonic, operand in items:
        if mnemonic == "__LABEL__":
            continue
        if mnemonic == "PUSH":
            if _is_int_literal(operand):
                out += _push_bytes_for_int(_parse_int(operand))
            else:
                if operand not in labels:
                    raise ValueError("undefined label '%s' (line %d)" % (operand, line_no))
                out += bytes([OPCODES["PUSH2"]]) + labels[operand].to_bytes(2, "big")
        else:
            out.append(OPCODES[mnemonic])
    return bytes(out)


def _is_int_literal(token: str) -> bool:
    try:
        _parse_int(token)
        return True
    except (ValueError, AttributeError):
        return False


def disassemble(code: bytes) -> str:
    """Human-readable listing of bytecode (handy for debugging)."""
    from evm import OPCODE_NAMES, is_push, push_width
    lines = []
    i = 0
    while i < len(code):
        op = code[i]
        name = OPCODE_NAMES.get(op, "INVALID(0x%02x)" % op)
        if is_push(op):
            w = push_width(op)
            data = code[i + 1:i + 1 + w]
            lines.append("%4d: %-7s 0x%s" % (i, name, data.hex()))
            i += 1 + w
        else:
            lines.append("%4d: %s" % (i, name))
            i += 1
    return "\n".join(lines)
