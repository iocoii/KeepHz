#!/usr/bin/env python3
import struct
from elftools.elf.elffile import ELFFile

def parse_transactions():
    with open('binaries/libagp.so', 'rb') as f:
        elf = ELFFile(f)
        text_sec = elf.get_section_by_name('.text')
        rodata_sec = elf.get_section_by_name('.rodata')
        dynsym = elf.get_section_by_name('.dynsym')
        
        # Read rodata jump table
        # 0x148544: adr x9, #0xc19e8 -> 0x148544 + 0xc19e8 = 0x209f2c
        table_addr = 0x148544 + 0xc19e8
        base_addr = 0x148558
        
        rodata_offset = rodata_sec['sh_offset']
        rodata_vaddr = rodata_sec['sh_addr']
        
        f.seek(rodata_offset + (table_addr - rodata_vaddr))
        table_bytes = f.read(0x401 * 2)
        offsets = struct.unpack(f'<{0x401}H', table_bytes)
        
        print(f"Jump table entries: {len(offsets)}")
        for code_minus_1, offset in enumerate(offsets):
            code = code_minus_1 + 1
            target_addr = base_addr + (offset << 2)
            # Find which cases are interesting
            print(f"Code {code} (0x{code:x}) -> Target Handler @ 0x{target_addr:x}")

if __name__ == '__main__':
    parse_transactions()
