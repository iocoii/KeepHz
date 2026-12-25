#!/usr/bin/env python3
import sys
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

def get_string_at(f, rodata_sec, vaddr):
    rodata_vaddr = rodata_sec['sh_addr']
    rodata_size = rodata_sec['sh_size']
    if rodata_vaddr <= vaddr < rodata_vaddr + rodata_size:
        offset = rodata_sec['sh_offset'] + (vaddr - rodata_vaddr)
        f.seek(offset)
        s = b""
        while True:
            c = f.read(1)
            if not c or c == b'\x00':
                break
            s += c
        return s.decode('utf-8', errors='replace')
    return None

def analyze_strings(addr, length=200):
    with open('binaries/libagp.so', 'rb') as f:
        elf = ELFFile(f)
        text_sec = elf.get_section_by_name('.text')
        rodata_sec = elf.get_section_by_name('.rodata')
        text_data = text_sec.data()
        text_addr = text_sec['sh_addr']
        
        offset = addr - text_addr
        code = text_data[offset:offset+length]
        
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        insns = list(md.disasm(code, addr))
        
        for i, ins in enumerate(insns):
            # Check for adrp + add
            if ins.mnemonic == 'adrp' and i + 1 < len(insns) and insns[i+1].mnemonic == 'add':
                reg1 = ins.op_str.split(',')[0].strip()
                page = int(ins.op_str.split('#')[1], 16)
                next_ins = insns[i+1]
                if next_ins.op_str.startswith(f"{reg1}, {reg1}, #"):
                    page_off = int(next_ins.op_str.split('#')[1], 16)
                    target = (ins.address & ~0xfff) + page + page_off
                    st = get_string_at(f, rodata_sec, target)
                    if st:
                        print(f"0x{ins.address:x}: [{reg1}] -> \"{st}\"")
            elif ins.mnemonic == 'adr':
                reg = ins.op_str.split(',')[0].strip()
                off = int(ins.op_str.split('#')[1], 16)
                target = ins.address + off
                st = get_string_at(f, rodata_sec, target)
                if st:
                    print(f"0x{ins.address:x}: [{reg}] -> \"{st}\"")

if __name__ == '__main__':
    funcs = [
        0x14d114, 0x14d2dc, 0x14d47c, 0x14d5e4, 0x14d6f4, 0x14d804, 0x14d914,
        0x14da74, 0x14db84, 0x14dcbc, 0x14dddc, 0x14dfc8, 0x14e1f4, 0x14e410,
        0x14e5c4, 0x14e6d4, 0x14e82c, 0x14e99c, 0x14eaac, 0x14ebbc, 0x14eccc,
        0x14ee2c, 0x14efc4, 0x14f0ec, 0x14f224, 0x14f374, 0x14f4d4, 0x14f64c
    ]
    for idx, faddr in enumerate(funcs):
        print(f"=== BpAGPService Method #{idx+1} @ 0x{faddr:x} ===")
        analyze_strings(faddr, 300)
