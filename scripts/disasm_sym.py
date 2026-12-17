#!/usr/bin/env python3
import sys
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

def disassemble_func(path, sym_name):
    with open(path, 'rb') as f:
        elf = ELFFile(f)
        symtab = elf.get_section_by_name('.dynsym')
        text_sec = elf.get_section_by_name('.text')
        text_data = text_sec.data()
        text_addr = text_sec['sh_addr']
        
        target_sym = None
        for sym in symtab.iter_symbols():
            if sym_name in sym.name:
                target_sym = sym
                break
        
        if not target_sym:
            print(f"Symbol {sym_name} not found")
            return

        addr = target_sym['st_value']
        size = target_sym['st_size']
        print(f"Disassembling {target_sym.name} @ 0x{addr:x} (size: {size} bytes)")
        
        offset = addr - text_addr
        code = text_data[offset:offset+size]
        
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        md.detail = True
        
        for ins in md.disasm(code, addr):
            print(f"0x{ins.address:x}:\t{ins.mnemonic}\t{ins.op_str}")

if __name__ == '__main__':
    sym = sys.argv[1] if len(sys.argv) > 1 else '_ZN3AGP12BnAGPService10onTransactEjRKN7android6ParcelEPS2_j'
    disassemble_func('binaries/libagp.so', sym)
