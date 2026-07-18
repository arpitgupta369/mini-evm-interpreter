"""
mini-evm-interpreter :: demo.py
================================
Assemble a small program, run it on the mini-EVM, and print the result,
gas used and final storage.

Usage:
    python demo.py               # factorial(5)
    python demo.py --n 8         # factorial(8)
    python demo.py --trace       # step-by-step execution trace
    python demo.py --disasm      # also print the disassembled bytecode
"""

from __future__ import annotations
import argparse

from assembler import assemble, disassemble
from evm import run
from programs import factorial_src


def main():
    ap = argparse.ArgumentParser(description="mini-EVM factorial demo")
    ap.add_argument("--n", type=int, default=5, help="compute n! (default 5)")
    ap.add_argument("--gas", type=int, default=1_000_000, help="gas limit")
    ap.add_argument("--trace", action="store_true", help="print execution trace")
    ap.add_argument("--disasm", action="store_true", help="print disassembly")
    ap.add_argument("--demo", action="store_true", help="run the default demo")
    args = ap.parse_args()

    n = args.n
    src = factorial_src(n)
    code = assemble(src)

    print("=" * 60)
    print(" mini-EVM demo :  factorial(%d)" % n)
    print("=" * 60)
    print("bytecode      : 0x%s" % code.hex())
    print("bytecode size : %d bytes" % len(code))
    if args.disasm:
        print("-" * 60)
        print(disassemble(code))
    print("-" * 60)

    result = run(code, gas=args.gas, trace=args.trace)

    expected = 1
    for k in range(2, n + 1):
        expected *= k

    print("success       : %s" % result.success)
    print("return (hex)  : 0x%s" % result.return_data.hex())
    print("return (int)  : %d" % result.return_int())
    print("expected n!   : %d" % expected)
    print("match         : %s" % (result.return_int() == expected))
    print("gas used      : %d" % result.gas_used)
    print("gas left      : %d" % result.gas_left)
    print("final storage : %s" % {k: v for k, v in sorted(result.storage.items())})
    print("=" * 60)


if __name__ == "__main__":
    main()
