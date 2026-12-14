"""Small RV32IM subset for this freestanding test image, without a host compiler."""

MASK = (1 << 32) - 1


def signed(value, bits=32):
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def run_image(blob, pc):
    memory = bytearray(1 << 18)
    memory[0x1000:0x1000 + len(blob)] = blob
    regs = [0] * 32
    regs[2] = len(memory) - 16  # stack pointer
    for _ in range(2000000):
        if pc == 0:
            return regs[10]  # a0 after return from entry()
        regs[0] = 0
        word = int.from_bytes(memory[pc:pc + 4], "little")
        op, rd, kind = word & 127, (word >> 7) & 31, (word >> 12) & 7
        a, b = regs[(word >> 15) & 31], regs[(word >> 20) & 31]
        top, imm = word >> 25, signed(word >> 20, 12)
        after = pc + 4
        if op == 0x37:  # LUI
            regs[rd] = word & 0xfffff000
        elif op == 0x17:  # AUIPC
            regs[rd] = pc + (word & 0xfffff000)
        elif op == 0x6f:  # JAL
            jump = ((word >> 31) << 20 | (word & 0xff000) |
                    ((word >> 20) & 1) << 11 | ((word >> 20) & 2046))
            regs[rd], after = after, pc + signed(jump, 21)
        elif op == 0x67:  # JALR
            regs[rd], after = after, (a + imm) & ~1
        elif op == 0x63:  # branch
            cond = {0: a == b, 1: a != b, 4: signed(a) < signed(b),
                    5: signed(a) >= signed(b), 6: a < b, 7: a >= b}
            if cond[kind]:
                delta = (top >> 6) << 12 | (rd & 1) << 11 | (top & 63) << 5 | (rd & 30)
                after = pc + signed(delta, 13)
            pc = after
            continue
        elif op == 0x03:  # load
            n = 1 << (kind & 3)
            address = a + imm
            val = int.from_bytes(memory[address:address + n], "little")
            regs[rd] = val if kind >= 4 else signed(val, n * 8)
        elif op == 0x23:  # store
            n = 1 << kind
            address = a + signed((top << 5) | rd, 12)
            memory[address:address + n] = b.to_bytes(4, "little")[:n]
            pc = after
            continue
        elif op == 0x33 and top == 1:  # multiply / unsigned divide / remainder
            if kind == 5:
                regs[rd] = a // b
            elif kind == 7:
                regs[rd] = a % b
            else:
                regs[rd] = (a * b, signed(a) * signed(b) >> 32,
                            signed(a) * b >> 32, a * b >> 32)[kind]
        elif op in (0x13, 0x33):  # integer register and immediate instructions
            u = b if op == 0x33 else imm & MASK
            regs[rd] = (a - u if op == 0x33 and top == 32 else a + u,
                        a << (u & 31), int(signed(a) < signed(u)), int(a < u), a ^ u,
                        (signed(a) if top == 32 else a) >> (u & 31), a | u, a & u)[kind]
        else:
            raise RuntimeError(f"Unsupported RV32 instruction {word:#x} at {pc:#x}")
        regs[rd] &= MASK
        pc = after & MASK
    raise TimeoutError("RV32 test exceeded instruction budget")
