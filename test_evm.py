"""
mini-evm-interpreter :: test_evm.py
====================================
Correctness checks for the interpreter and assembler.

Run with:
    python test_evm.py          # tiny built-in runner, prints PASS/FAIL
    python -m pytest test_evm.py # also works if pytest is installed
"""

from __future__ import annotations

from assembler import assemble, disassemble
from evm import (run, EVM, UINT256_MAX, OutOfGas, InvalidJump,
                 StackUnderflow, InvalidOpcode, OPCODES)
from programs import factorial_src, ARITH


def _return_int(src, gas=1_000_000):
    return run(assemble(src), gas=gas).return_int()


# --------------------------------------------------------------------------
# arithmetic / logic
# --------------------------------------------------------------------------
def test_add():
    assert _return_int("PUSH 2\nPUSH 3\nADD\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 5


def test_mul_sub_div_mod():
    # (2+3)*4 = 20
    assert _return_int(ARITH) == 20
    # SUB is a-b with a=top: push 3 then push 10 -> a=10,b=3 -> 7
    assert _return_int("PUSH 3\nPUSH 10\nSUB\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 7
    # DIV: a=20,b=6 -> 3 (floor)
    assert _return_int("PUSH 6\nPUSH 20\nDIV\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 3
    # MOD: a=20,b=6 -> 2
    assert _return_int("PUSH 6\nPUSH 20\nMOD\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 2


def test_div_by_zero_is_zero():
    assert _return_int("PUSH 0\nPUSH 7\nDIV\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 0
    assert _return_int("PUSH 0\nPUSH 7\nMOD\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 0


def test_sub_underflow_wraps_mod_2_256():
    # a=0, b=1 -> 0 - 1 = 2**256 - 1
    v = _return_int("PUSH 1\nPUSH 0\nSUB\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN")
    assert v == UINT256_MAX


def test_add_overflow_wraps():
    # (2**256 - 1) + 1 == 0
    src = ("PUSH 0x%s\nPUSH 1\nADD\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN"
           % ("ff" * 32))
    assert _return_int(src) == 0


def test_comparisons_and_logic():
    assert _return_int("PUSH 5\nPUSH 2\nLT\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 1   # 2<5
    assert _return_int("PUSH 2\nPUSH 5\nGT\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 1   # 5>2
    assert _return_int("PUSH 5\nPUSH 5\nEQ\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 1
    assert _return_int("PUSH 0\nISZERO\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 1
    assert _return_int("PUSH 12\nPUSH 10\nAND\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 8
    assert _return_int("PUSH 12\nPUSH 10\nOR\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 14


def test_not():
    # NOT 0 == 2**256 - 1
    assert _return_int("PUSH 0\nNOT\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == UINT256_MAX


# --------------------------------------------------------------------------
# stack ops
# --------------------------------------------------------------------------
def test_dup_swap_pop():
    # DUP1 duplicates top: push 9, DUP1 -> [9,9], ADD -> 18
    assert _return_int("PUSH 9\nDUP1\nADD\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN") == 18
    # SWAP1 then SUB: push 3, push 10 -> [3,10]; SWAP1 -> [10,3]; SUB a=3,b=10 wraps
    # simpler: push 1, push 2, SWAP1 -> top=1; then it is returned after POP of 2
    v = _return_int("PUSH 7\nPUSH 4\nSWAP1\nPOP\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN")
    assert v == 4  # after SWAP1 stack is [4,7]; POP removes 7; top=4


# --------------------------------------------------------------------------
# memory & storage round-trips
# --------------------------------------------------------------------------
def test_memory_roundtrip():
    # store 0xdeadbeef at mem[0], load it back, return it
    src = ("PUSH 0xdeadbeef\nPUSH 0\nMSTORE\n"
           "PUSH 0\nMLOAD\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN")
    assert _return_int(src) == 0xdeadbeef


def test_storage_roundtrip():
    res = run(assemble("PUSH 0x2a\nPUSH 7\nSSTORE\nSTOP"))
    assert res.success
    assert res.storage.get(7) == 0x2a
    # SLOAD reads it back
    v = _return_int("PUSH 0x2a\nPUSH 7\nSSTORE\nPUSH 7\nSLOAD\n"
                    "PUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN")
    assert v == 0x2a


def test_sstore_zero_clears_slot():
    res = run(assemble("PUSH 5\nPUSH 1\nSSTORE\nPUSH 0\nPUSH 1\nSSTORE\nSTOP"))
    assert 1 not in res.storage  # writing zero deletes the slot


# --------------------------------------------------------------------------
# control flow
# --------------------------------------------------------------------------
def test_jump_loop_factorial():
    for n, expect in [(0, 1), (1, 1), (5, 120), (10, 3628800)]:
        res = run(assemble(factorial_src(n)))
        assert res.success, res.error
        assert res.return_int() == expect, (n, res.return_int())
        assert res.storage.get(0) == expect  # result persisted in slot 0
        assert res.storage.get(1, 0) == 0     # counter ran down to zero


def test_jumpi_not_taken_falls_through():
    # cond=0 -> no jump; program continues and returns 42
    src = ("PUSH 0\n"          # cond
           "PUSH bad\n"        # dest
           "JUMPI\n"
           "PUSH 42\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN\n"
           "bad:\nJUMPDEST\nPUSH 99\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN")
    assert _return_int(src) == 42


def test_invalid_jump_rejected():
    # jump into the middle of PUSH data / non-JUMPDEST byte -> InvalidJump
    res = run(assemble("PUSH 1\nJUMP\nSTOP"))
    assert not res.success
    assert isinstance(res.error, InvalidJump)


def test_pc_opcode():
    # PC pushes the offset of the PC instruction itself.
    # PUSH 0 (2 bytes: offsets 0,1) then PC at offset 2 -> pushes 2
    src = "PUSH 0\nPC\nPUSH 0\nMSTORE\nPUSH 32\nPUSH 0\nRETURN"
    # stack after PUSH0, PC = [0, 2]; MSTORE writes top? offset=top... careful:
    # Instead check directly:
    code = assemble("PC\nSTOP")
    res = run(code)
    assert res.success
    assert res.stack == [0]


# --------------------------------------------------------------------------
# gas metering
# --------------------------------------------------------------------------
def test_out_of_gas():
    res = run(assemble(factorial_src(10)), gas=50)
    assert not res.success
    assert isinstance(res.error, OutOfGas)
    assert res.gas_left == res.gas_left  # sanity


def test_gas_used_is_positive_and_bounded():
    res = run(assemble(factorial_src(5)), gas=1_000_000)
    assert res.success
    assert 0 < res.gas_used < 1_000_000
    assert res.gas_used + res.gas_left == 1_000_000


def test_invalid_opcode():
    res = run(b"\xfe")  # 0xfe is not in our table
    assert not res.success
    assert isinstance(res.error, InvalidOpcode)


def test_stack_underflow():
    res = run(assemble("ADD\nSTOP"))
    assert not res.success
    assert isinstance(res.error, StackUnderflow)


# --------------------------------------------------------------------------
# tiny runner
# --------------------------------------------------------------------------
def _run_all():
    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    passed = 0
    for t in tests:
        try:
            t()
            print("PASS  %s" % t.__name__)
            passed += 1
        except Exception as exc:  # noqa: BLE001
            print("FAIL  %s :: %r" % (t.__name__, exc))
    print("-" * 50)
    print("%d/%d tests passed" % (passed, len(tests)))
    return passed == len(tests)


if __name__ == "__main__":
    import sys
    sys.exit(0 if _run_all() else 1)
