"""
mini-evm-interpreter :: evm.py
================================
A tiny stack-based virtual machine modeled on the Ethereum Virtual Machine (EVM).

It executes real EVM *bytecode* (a flat byte array) byte-by-byte with:
  * a 1024-deep stack of 256-bit words (all arithmetic is mod 2**256),
  * byte-addressable expandable memory,
  * persistent word->word storage,
  * gas metering with an out-of-gas halt.

Opcode numbers below match the real EVM (STOP=0x00, ADD=0x01, PUSH1=0x60, ...),
so the mental model transfers directly to Ethereum. Gas costs are a *simplified*
but representative subset of the real schedule (see GAS_COST). This is an
educational reference, not a production or consensus-accurate client.

Only the Python standard library is used. No security-sensitive randomness is
involved here; there are no keys or nonces in a VM interpreter.
"""

from __future__ import annotations

# --------------------------------------------------------------------------
# 256-bit word arithmetic
# --------------------------------------------------------------------------
WORD_BITS = 256
UINT256_MAX = (1 << WORD_BITS) - 1          # 2**256 - 1, the word mask
MAX_STACK = 1024                            # EVM stack depth limit


# --------------------------------------------------------------------------
# Exceptions (each maps to an EVM exceptional-halt condition)
# --------------------------------------------------------------------------
class EVMError(Exception):
    """Base class for all VM faults."""


class OutOfGas(EVMError):
    pass


class StackUnderflow(EVMError):
    pass


class StackOverflow(EVMError):
    pass


class InvalidJump(EVMError):
    pass


class InvalidOpcode(EVMError):
    pass


# --------------------------------------------------------------------------
# Opcode table (name -> byte). Values are the real EVM opcode numbers.
# --------------------------------------------------------------------------
OPCODES = {
    "STOP": 0x00,
    "ADD": 0x01,
    "MUL": 0x02,
    "SUB": 0x03,
    "DIV": 0x04,
    "MOD": 0x06,
    "LT": 0x10,
    "GT": 0x11,
    "EQ": 0x14,
    "ISZERO": 0x15,
    "AND": 0x16,
    "OR": 0x17,
    "NOT": 0x19,
    "POP": 0x50,
    "MLOAD": 0x51,
    "MSTORE": 0x52,
    "SLOAD": 0x54,
    "SSTORE": 0x55,
    "JUMP": 0x56,
    "JUMPI": 0x57,
    "PC": 0x58,
    "JUMPDEST": 0x5B,
    "RETURN": 0xF3,
}
# PUSH1..PUSH32 = 0x60..0x7f, DUP1..DUP16 = 0x80..0x8f, SWAP1..SWAP16 = 0x90..0x9f
for _n in range(1, 33):
    OPCODES["PUSH%d" % _n] = 0x5F + _n
for _n in range(1, 17):
    OPCODES["DUP%d" % _n] = 0x7F + _n
for _n in range(1, 17):
    OPCODES["SWAP%d" % _n] = 0x8F + _n

OPCODE_NAMES = {v: k for k, v in OPCODES.items()}


def is_push(op: int) -> bool:
    return 0x60 <= op <= 0x7F


def push_width(op: int) -> int:
    """Number of immediate bytes for a PUSHn opcode."""
    return op - 0x5F


# --------------------------------------------------------------------------
# Gas schedule (SIMPLIFIED, representative subset of the Yellow Paper).
# Real Ethereum uses warm/cold access, refunds and a complex SSTORE net-cost
# rule; we use flat costs so the total is easy to follow.
# --------------------------------------------------------------------------
G_ZERO = 0        # STOP, RETURN
G_BASE = 2        # POP, PC
G_VERYLOW = 3     # ADD, SUB, NOT, LT, GT, EQ, ISZERO, AND, OR, PUSH*, DUP*, SWAP*, MLOAD, MSTORE
G_LOW = 5         # MUL, DIV, MOD
G_MID = 8         # JUMP
G_HIGH = 10       # JUMPI
G_JUMPDEST = 1
G_SLOAD = 200     # simplified (real: 100 warm / 2100 cold)
G_SSTORE = 5000   # simplified (real: up to 20000 with refunds)

GAS_COST = {
    "STOP": G_ZERO, "RETURN": G_ZERO,
    "ADD": G_VERYLOW, "SUB": G_VERYLOW, "NOT": G_VERYLOW,
    "LT": G_VERYLOW, "GT": G_VERYLOW, "EQ": G_VERYLOW, "ISZERO": G_VERYLOW,
    "AND": G_VERYLOW, "OR": G_VERYLOW,
    "MUL": G_LOW, "DIV": G_LOW, "MOD": G_LOW,
    "POP": G_BASE, "PC": G_BASE,
    "MLOAD": G_VERYLOW, "MSTORE": G_VERYLOW,
    "SLOAD": G_SLOAD, "SSTORE": G_SSTORE,
    "JUMP": G_MID, "JUMPI": G_HIGH, "JUMPDEST": G_JUMPDEST,
}
for _n in range(1, 33):
    GAS_COST["PUSH%d" % _n] = G_VERYLOW
for _n in range(1, 17):
    GAS_COST["DUP%d" % _n] = G_VERYLOW
for _n in range(1, 17):
    GAS_COST["SWAP%d" % _n] = G_VERYLOW


def memory_cost(num_words: int) -> int:
    """Total gas to have expanded memory to `num_words` 32-byte words.

    EVM formula: C(a) = 3*a + floor(a**2 / 512). The marginal cost of an
    expansion is C(new) - C(old); it is quadratic, which discourages huge
    memory use.
    """
    return 3 * num_words + (num_words * num_words) // 512


# --------------------------------------------------------------------------
# Execution result
# --------------------------------------------------------------------------
class ExecutionResult:
    def __init__(self, success, return_data, gas_used, gas_left,
                 storage, stack, error=None):
        self.success = success
        self.return_data = return_data
        self.gas_used = gas_used
        self.gas_left = gas_left
        self.storage = storage
        self.stack = stack
        self.error = error

    def return_int(self) -> int:
        """Interpret the return data as a big-endian unsigned integer."""
        return int.from_bytes(self.return_data, "big") if self.return_data else 0

    def __repr__(self):
        status = "OK" if self.success else ("REVERT/FAULT: %s" % self.error)
        return "<ExecutionResult %s return=0x%s gas_used=%d>" % (
            status, self.return_data.hex(), self.gas_used)


# --------------------------------------------------------------------------
# The interpreter
# --------------------------------------------------------------------------
class EVM:
    def __init__(self, code: bytes, gas: int, trace: bool = False):
        self.code = bytes(code)
        self.gas = gas
        self.gas_limit = gas
        self.pc = 0
        self.stack = []           # top of stack == end of list
        self.memory = bytearray()
        self.storage = {}         # dict[int -> int]
        self.trace = trace
        self.stopped = False
        self.return_data = b""
        self.error = None
        self.valid_jumpdests = self._analyze_jumpdests(self.code)

    # -- jump-destination analysis (skips bytes that are PUSH immediates) --
    @staticmethod
    def _analyze_jumpdests(code: bytes):
        dests = set()
        i = 0
        n = len(code)
        while i < n:
            op = code[i]
            if op == OPCODES["JUMPDEST"]:
                dests.add(i)
                i += 1
            elif is_push(op):
                i += 1 + push_width(op)   # skip immediate data bytes
            else:
                i += 1
        return dests

    # -- gas --
    def _use_gas(self, amount: int):
        if amount > self.gas:
            raise OutOfGas("need %d gas, have %d" % (amount, self.gas))
        self.gas -= amount

    # -- stack helpers --
    def _pop(self) -> int:
        if not self.stack:
            raise StackUnderflow("pop from empty stack")
        return self.stack.pop()

    def _push(self, value: int):
        if len(self.stack) >= MAX_STACK:
            raise StackOverflow("stack limit %d exceeded" % MAX_STACK)
        self.stack.append(value & UINT256_MAX)

    # -- memory helpers --
    def _mem_words(self) -> int:
        return (len(self.memory) + 31) // 32

    def _mem_expand(self, offset: int, size: int):
        """Charge for and perform memory expansion covering [offset, offset+size)."""
        if size == 0:
            return
        needed_words = (offset + size + 31) // 32
        cur_words = self._mem_words()
        if needed_words > cur_words:
            fee = memory_cost(needed_words) - memory_cost(cur_words)
            self._use_gas(fee)
            self.memory.extend(b"\x00" * (needed_words * 32 - len(self.memory)))

    def _mstore(self, offset: int, value: int):
        self._mem_expand(offset, 32)
        self.memory[offset:offset + 32] = value.to_bytes(32, "big")

    def _mload(self, offset: int) -> int:
        self._mem_expand(offset, 32)
        return int.from_bytes(self.memory[offset:offset + 32], "big")

    # -- main loop --
    def run(self) -> ExecutionResult:
        try:
            while not self.stopped and self.pc < len(self.code):
                self._step()
        except EVMError as exc:
            self.error = exc
            return ExecutionResult(False, b"", self.gas_limit - self.gas,
                                   self.gas, dict(self.storage),
                                   list(self.stack), error=exc)
        return ExecutionResult(True, self.return_data, self.gas_limit - self.gas,
                               self.gas, dict(self.storage), list(self.stack))

    def _step(self):
        op = self.code[self.pc]
        name = OPCODE_NAMES.get(op)
        if name is None:
            raise InvalidOpcode("0x%02x at pc=%d" % (op, self.pc))

        if self.trace:
            print("pc=%3d  %-9s  gas=%-6d stack=%s"
                  % (self.pc, name, self.gas,
                     [hex(x) for x in self.stack][-6:]))

        # Charge the fixed per-opcode cost first (memory ops charge extra inside).
        self._use_gas(GAS_COST[name])

        # PUSH family: read immediate bytes.
        if is_push(op):
            w = push_width(op)
            data = self.code[self.pc + 1:self.pc + 1 + w]
            self._push(int.from_bytes(data, "big"))
            self.pc += 1 + w
            return

        # DUP family.
        if 0x80 <= op <= 0x8F:
            depth = op - 0x7F
            if len(self.stack) < depth:
                raise StackUnderflow("DUP%d underflow" % depth)
            self._push(self.stack[-depth])
            self.pc += 1
            return

        # SWAP family.
        if 0x90 <= op <= 0x9F:
            depth = op - 0x8F
            if len(self.stack) < depth + 1:
                raise StackUnderflow("SWAP%d underflow" % depth)
            self.stack[-1], self.stack[-1 - depth] = \
                self.stack[-1 - depth], self.stack[-1]
            self.pc += 1
            return

        # Everything else dispatches by name.
        handler = getattr(self, "_op_" + name.lower(), None)
        if handler is None:
            raise InvalidOpcode("unimplemented %s" % name)
        handler()

    # ----- arithmetic / logic (a = top, b = second; matches EVM mu_s) -----
    def _op_add(self):
        a, b = self._pop(), self._pop(); self._push(a + b); self.pc += 1

    def _op_sub(self):
        a, b = self._pop(), self._pop(); self._push(a - b); self.pc += 1

    def _op_mul(self):
        a, b = self._pop(), self._pop(); self._push(a * b); self.pc += 1

    def _op_div(self):
        a, b = self._pop(), self._pop()
        self._push(0 if b == 0 else a // b); self.pc += 1

    def _op_mod(self):
        a, b = self._pop(), self._pop()
        self._push(0 if b == 0 else a % b); self.pc += 1

    def _op_lt(self):
        a, b = self._pop(), self._pop(); self._push(1 if a < b else 0); self.pc += 1

    def _op_gt(self):
        a, b = self._pop(), self._pop(); self._push(1 if a > b else 0); self.pc += 1

    def _op_eq(self):
        a, b = self._pop(), self._pop(); self._push(1 if a == b else 0); self.pc += 1

    def _op_iszero(self):
        a = self._pop(); self._push(1 if a == 0 else 0); self.pc += 1

    def _op_and(self):
        a, b = self._pop(), self._pop(); self._push(a & b); self.pc += 1

    def _op_or(self):
        a, b = self._pop(), self._pop(); self._push(a | b); self.pc += 1

    def _op_not(self):
        a = self._pop(); self._push(UINT256_MAX ^ a); self.pc += 1

    # ----- stack / control -----
    def _op_pop(self):
        self._pop(); self.pc += 1

    def _op_pc(self):
        self._push(self.pc); self.pc += 1

    def _op_jump(self):
        dest = self._pop()
        if dest not in self.valid_jumpdests:
            raise InvalidJump("bad JUMP dest %d" % dest)
        self.pc = dest

    def _op_jumpi(self):
        dest, cond = self._pop(), self._pop()
        if cond != 0:
            if dest not in self.valid_jumpdests:
                raise InvalidJump("bad JUMPI dest %d" % dest)
            self.pc = dest
        else:
            self.pc += 1

    def _op_jumpdest(self):
        self.pc += 1

    # ----- memory -----
    def _op_mstore(self):
        offset, value = self._pop(), self._pop()
        self._mstore(offset, value); self.pc += 1

    def _op_mload(self):
        offset = self._pop()
        self._push(self._mload(offset)); self.pc += 1

    # ----- storage -----
    def _op_sstore(self):
        key, value = self._pop(), self._pop()
        if value == 0:
            self.storage.pop(key, None)
        else:
            self.storage[key] = value
        self.pc += 1

    def _op_sload(self):
        key = self._pop()
        self._push(self.storage.get(key, 0)); self.pc += 1

    # ----- halting -----
    def _op_stop(self):
        self.return_data = b""
        self.stopped = True

    def _op_return(self):
        offset, length = self._pop(), self._pop()
        if length:
            self._mem_expand(offset, length)
            self.return_data = bytes(self.memory[offset:offset + length])
        else:
            self.return_data = b""
        self.stopped = True


def run(code: bytes, gas: int = 1_000_000, trace: bool = False) -> ExecutionResult:
    """Convenience wrapper: build an EVM and run the given bytecode."""
    return EVM(code, gas, trace=trace).run()
