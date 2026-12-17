#!/usr/bin/env python3
import struct
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

def examine_cases():
    with open('binaries/libagp.so', 'rb') as f:
        elf = ELFFile(f)
        text_sec = elf.get_section_by_name('.text')
        rodata_sec = elf.get_section_by_name('.rodata')
        text_data = text_sec.data()
        text_addr = text_sec['sh_addr']
        
        # Jump table
        table_addr = 0x148544 + 0xc19e8
        base_addr = 0x148558
        rodata_offset = rodata_sec['sh_offset']
        rodata_vaddr = rodata_sec['sh_addr']
        f.seek(rodata_offset + (table_addr - rodata_vaddr))
        table_bytes = f.read(0x401 * 2)
        offsets = struct.unpack(f'<{0x401}H', table_bytes)
        
        target_codes = [0x37, 0x42, 0x9a, 0x3f, 0xfb]
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        
        for code in target_codes:
            offset = offsets[code - 1]
            target_addr = base_addr + (offset << 2)
            print(f"\n==================================================")
            print(f"Transaction Code 0x{code:x} ({code}) -> Handler @ 0x{target_addr:x}")
            print(f"==================================================")
            
            t_off = target_addr - text_addr
            code_bytes = text_data[t_off:t_off+100]
            insns = list(md.disasm(code_bytes, target_addr))
            for ins in insns:
                print(f"0x{ins.address:x}:\t{ins.mnemonic}\t{ins.op_str}")

if __name__ == '__main__':
    examine_cases()
