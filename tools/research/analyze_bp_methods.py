#!/usr/bin/env python3
import struct
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

def analyze_bp_methods():
    with open('binaries/libagp.so', 'rb') as f:
        elf = ELFFile(f)
        text_sec = elf.get_section_by_name('.text')
        text_data = text_sec.data()
        text_addr = text_sec['sh_addr']
        
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        
        # Functions from vtable
        funcs = [
            0x14d114, 0x14d2dc, 0x14d47c, 0x14d5e4, 0x14d6f4, 0x14d804, 0x14d914,
            0x14da74, 0x14db84, 0x14dcbc, 0x14dddc, 0x14dfc8, 0x14e1f4, 0x14e410,
            0x14e5c4, 0x14e6d4, 0x14e82c, 0x14e99c, 0x14eaac, 0x14ebbc, 0x14eccc,
            0x14ee2c, 0x14efc4, 0x14f0ec, 0x14f224, 0x14f374, 0x14f4d4, 0x14f64c
        ]
        
        for idx, func_addr in enumerate(funcs):
            offset = func_addr - text_addr
            code = text_data[offset:offset+120]
            insns = list(md.disasm(code, func_addr))
            
            # Find transaction code (usually loaded into w1 before calling transact)
            tx_code = "unknown"
            for ins in insns:
                if ins.mnemonic == 'mov' and ins.op_str.startswith('w1, #'):
                    tx_code = ins.op_str.split('#')[1]
                elif ins.mnemonic == 'mov' and ins.op_str.startswith('w24, #'):
                    tx_code = ins.op_str.split('#')[1]
            
            print(f"Method #{idx+1} @ 0x{func_addr:x} -> Transaction Code: {tx_code}")

if __name__ == '__main__':
    analyze_bp_methods()
