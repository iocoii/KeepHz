#!/usr/bin/env python3
import sys
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

def disasm_range(addr, length):
    with open('binaries/libagp.so', 'rb') as f:
        elf = ELFFile(f)
        text_sec = elf.get_section_by_name('.text')
        text_data = text_sec.data()
        text_addr = text_sec['sh_addr']
        
        offset = addr - text_addr
        code = text_data[offset:offset+length]
        
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        for ins in md.disasm(code, addr):
            print(f"0x{ins.address:x}:\t{ins.mnemonic}\t{ins.op_str}")

if __name__ == '__main__':
    addr = int(sys.argv[1], 16) if len(sys.argv) > 1 else 0x14d114
    length = int(sys.argv[2]) if len(sys.argv) > 2 else 80
    disasm_range(addr, length)
