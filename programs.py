"""
mini-evm-interpreter :: programs.py
====================================
Sample EVM assembly programs used by the demo and tests.

Reminder on operand order: binary ops take a = top-of-stack, b = second, and
compute (a OP b). SSTORE/MSTORE take key/offset on top and the value beneath;
JUMPI takes dest on top and the condition beneath. These mirror the real EVM.
"""

# factorial(n): iterative n! using storage slot 0 = result, slot 1 = counter i.
#
#   result = 1
#   i = n
#   while i != 0:
#       result = result * i
#       i = i - 1
#   return result
FACTORIAL = """
    # --- initialise: storage[0] = 1 (result) ---
    PUSH 1
    PUSH 0
    SSTORE
    # --- initialise: storage[1] = N (counter) ---
    PUSH {N}
    PUSH 1
    SSTORE

loop:
    JUMPDEST
    PUSH 1
    SLOAD               # i
    ISZERO              # i == 0 ?
    PUSH end
    JUMPI               # if i == 0 jump to end

    # result = result * i
    PUSH 0
    SLOAD               # result
    PUSH 1
    SLOAD               # i
    MUL                 # result * i
    PUSH 0
    SSTORE              # store back into slot 0

    # i = i - 1     (need top = i, second = 1  so that SUB gives i - 1)
    PUSH 1              # the literal 1 (b)
    PUSH 1
    SLOAD               # i (a, now on top)
    SUB                 # a - b = i - 1
    PUSH 1
    SSTORE              # store back into slot 1

    PUSH loop
    JUMP                # repeat

end:
    JUMPDEST
    PUSH 0
    SLOAD               # load final result
    PUSH 0
    MSTORE              # write it to memory[0..32)
    PUSH 32
    PUSH 0
    RETURN              # return the 32-byte word at memory[0]
"""


def factorial_src(n: int) -> str:
    return FACTORIAL.replace("{N}", str(n))


# A one-liner arithmetic sanity program: (2 + 3) * 4 = 20, returned as a word.
ARITH = """
    PUSH 3
    PUSH 2
    ADD                 # 2 + 3 = 5
    PUSH 4
    MUL                 # 5 * 4 = 20
    PUSH 0
    MSTORE
    PUSH 32
    PUSH 0
    RETURN
"""
