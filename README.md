# mini-evm-interpreter

**A tiny stack-based virtual machine that executes real EVM bytecode, with a 256-bit-word stack, memory, storage, and gas metering.**

## What this is

This is a from-scratch, educational reimplementation of the core of the **Ethereum Virtual Machine (EVM)** — the stack machine that every Ethereum node runs to execute smart-contract bytecode. Given a flat array of bytes, the interpreter walks it opcode-by-opcode, pushing and popping 256-bit words on a stack, reading and writing scratch **memory** and persistent **storage**, following **JUMP**/**JUMPI** control flow, and charging **gas** for each step until it halts or runs out. The opcode numbers match real Ethereum (`STOP=0x00`, `ADD=0x01`, `PUSH1=0x60`, `JUMPDEST=0x5b`, `RETURN=0xf3`, ...), so what you learn here maps straight onto how Solidity contracts actually run on-chain. It ships with a two-pass assembler so you can write readable mnemonics with labels instead of hand-encoding hex.

## How it works

The execution model is a classic **fetch-decode-execute** loop over a 256-bit-word machine:

1. **Assemble.** The two-pass assembler (`assembler.py`) converts assembly text to bytecode. Pass 1 computes the byte offset of every `label:`; pass 2 emits opcodes and resolves `PUSH <label>` references (encoded as a fixed-width `PUSH2` so offsets stay stable between passes). `PUSH <int>` auto-selects the narrowest `PUSH1..PUSH32`.
2. **Jump-destination analysis.** Before running, the VM scans the bytecode to find every valid `JUMPDEST`, *skipping the immediate data bytes of PUSH opcodes* — exactly like the real EVM, so a `0x5b` byte that is really PUSH data is never a legal jump target.
3. **Execute.** Each step reads the opcode at the program counter `pc`, charges its gas cost, then mutates machine state:
   - **Arithmetic / logic** (`ADD MUL SUB DIV MOD LT GT EQ ISZERO AND OR NOT`) pop operands and push the result **mod 2^256**. `DIV`/`MOD` by zero yield `0` (EVM rule). Binary ops use `a = top`, `b = second`, computing `a OP b`.
   - **Stack** (`PUSHn DUPn SWAPn POP`) manipulate the up-to-1024-deep word stack.
   - **Memory** (`MSTORE MLOAD`) is byte-addressable and grows in 32-byte words; expansion is charged with the EVM quadratic fee `C(a) = 3a + a^2/512`.
   - **Storage** (`SSTORE SLOAD`) is a persistent `word -> word` map; writing `0` clears the slot.
   - **Control** (`JUMP JUMPI PC JUMPDEST`) moves `pc`; jumps to a non-`JUMPDEST` offset fault with `InvalidJump`.
   - **Halt** (`STOP RETURN`) ends execution; `RETURN offset,length` returns a slice of memory.
4. **Gas.** Every opcode has a cost from a simplified Yellow-Paper-style schedule (VERYLOW=3, LOW=5, MID=8, etc.). When the next charge exceeds the remaining gas, the VM raises `OutOfGas` and the execution is marked failed — the same "out of gas" halt you get on mainnet.

The included demo assembles an iterative **factorial** program that loops with `JUMPI`, keeps its running product and counter in storage, and `RETURN`s the 32-byte result.

## Features

- Real EVM opcode encoding for the implemented subset (arithmetic, comparison, bitwise, stack, memory, storage, control flow, halting).
- 256-bit-word stack with the 1024-depth limit and mod-2^256 wraparound.
- Byte-addressable, auto-expanding memory with the **quadratic memory-expansion gas** formula.
- Persistent storage map with EVM zero-clears-slot semantics.
- **Gas metering** with a genuine out-of-gas exceptional halt.
- Correct **JUMPDEST analysis** that skips PUSH immediates.
- Two-pass **assembler** with labels + auto-width PUSH, plus a **disassembler**.
- `--demo` / CLI (`--n`, `--trace`, `--disasm`, `--gas`) and a 19-case test suite verifying arithmetic wraps, div-by-zero, memory/storage round-trips, control flow, invalid jumps, stack underflow, and out-of-gas.
- Pure Python standard library — no dependencies.

## Tech stack

- **Python 3.8+** (developed/verified on 3.13), standard library only (`argparse` for the CLI). No third-party packages.

## Installation

```bash
git clone https://github.com/arpitgupta369/mini-evm-interpreter.git
cd mini-evm-interpreter
python --version   # 3.8 or newer; nothing else to install
```

## Usage

Run the factorial demo:

```bash
python demo.py
```

Expected output:

```text
============================================================
 mini-EVM demo :  factorial(5)
============================================================
bytecode      : 0x600160005560056001555b6001541561002a576000546001540260005560016001540360015561000a565b60005460005260206000f3
bytecode size : 54 bytes
------------------------------------------------------------
success       : True
return (hex)  : 0x0000000000000000000000000000000000000000000000000000000000000078
return (int)  : 120
expected n!   : 120
match         : True
gas used      : 64736
gas left      : 935264
final storage : {0: 120}
============================================================
```

Other examples:

```bash
python demo.py --n 8 --disasm   # 8! with a bytecode disassembly listing
python demo.py --n 5 --trace    # step-by-step pc/opcode/gas/stack trace
python test_evm.py              # run the 19-case correctness suite
```

## Project structure

```
mini-evm-interpreter/
|-- evm.py            # the interpreter: opcodes, stack/memory/storage, gas, run loop
|-- assembler.py      # two-pass assembler (labels, auto-width PUSH) + disassembler
|-- programs.py       # sample assembly programs (factorial, arithmetic)
|-- demo.py           # CLI demo: assemble -> run -> print result/gas/storage
|-- test_evm.py       # correctness tests (arithmetic, control flow, gas, faults)
|-- requirements.txt  # (empty: standard library only)
|-- .gitignore
|-- LICENSE
`-- README.md
```

## Security / Educational disclaimer

This is an **educational / reference implementation** built to teach how the EVM works. It is **NOT audited, NOT constant-time, and NOT for production or real funds.**

Deliberate simplifications (all faithful to the *shape* of the EVM, but not consensus-accurate):

- The **gas schedule is a simplified subset** of the real Yellow Paper — flat costs, no warm/cold access accounting, no SSTORE net-metering or refunds, no gas refund cap. Absolute gas numbers here will not match mainnet.
- Only a **subset of opcodes** is implemented (no `SDIV/SMOD/EXP/SIGNEXTEND`, no `KECCAK256`, no environment/CALL/LOG/CREATE opcodes, no signed comparisons `SLT/SGT`).
- There is **no signature checking, no account model, and no external calls** — this executes a single piece of bytecode in isolation.

Do not use this to run untrusted bytecode as a sandbox or to reason about real gas costs. It exists to make the machinery legible, not to be a client.

---

Built by **Arpit Gupta** - [GitHub](https://github.com/arpitgupta369) . [LinkedIn](https://linkedin.com/in/arpit-gupta-060b302a7/)
