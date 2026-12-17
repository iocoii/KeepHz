#!/usr/bin/env python3
import struct
from elftools.elf.elffile import ELFFile

def dump_vtable():
    with open('binaries/libagp.so', 'rb') as f:
        elf = ELFFile(f)
        data_sec = elf.get_section_by_name('.data.rel.ro') or elf.get_section_by_name('.data')
        dynsym = elf.get_section_by_name('.dynsym')
        
        syms_by_addr = {}
        for sym in dynsym.iter_symbols():
            if sym['st_value'] != 0:
                syms_by_addr[sym['st_value']] = sym.name
        
        # BpAGPService vtable is at 0x3079d0
        vtable_addr = 0x3079d0
        
        # Read pointers
        sec_offset = data_sec['sh_offset']
        sec_vaddr = data_sec['sh_addr']
        
        f.seek(sec_offset + (vtable_addr - sec_vaddr))
        for i in range(150):
            ptr_bytes = f.read(8)
            if len(ptr_bytes) < 8:
                break
            ptr = struct.unpack('<Q', ptr_bytes)[0]
            sym_name = syms_by_addr.get(ptr, f"0x{ptr:x}")
            print(f"vtable[{i}] = {sym_name}")

if __name__ == '__main__':
    dump_vtable()
