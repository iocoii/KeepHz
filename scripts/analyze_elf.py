#!/usr/bin/env python3
import sys
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

def analyze_lib(path):
    with open(path, 'rb') as f:
        elf = ELFFile(f)
        symtab = elf.get_section_by_name('.dynsym')
        text_sec = elf.get_section_by_name('.text')
        text_data = text_sec.data()
        text_addr = text_sec['sh_addr']
        
        symbols = {}
        for sym in symtab.iter_symbols():
            if sym['st_value'] != 0:
                symbols[sym.name] = sym['st_value']

        print(f"Total symbols: {len(symbols)}")
        target_syms = [s for s in symbols if 'onTransact' in s or 'AGPService' in s or 'FrameRate' in s or 'ForceFPS' in s]
        for s in target_syms[:30]:
            print(f"0x{symbols[s]:x} : {s}")

if __name__ == '__main__':
    analyze_lib('binaries/libagp.so')
