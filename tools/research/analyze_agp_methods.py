#!/usr/bin/env python3
import struct
from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM

def analyze_agp_methods():
    with open('binaries/libagp.so', 'rb') as f:
        elf = ELFFile(f)
        text_sec = elf.get_section_by_name('.text')
        text_data = text_sec.data()
        text_addr = text_sec['sh_addr']
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        
        # BpAGPService addresses
        # 0x14e82c: CheckAppSetFrameRate
        # 0x14e410: SetFrameFlowApsPolicy
        # 0x14e99c: SetAGPFrameRateState
        # 0x14efc4: NotifyGameDynamicSwitchEvent
        
        funcs = [
            ("CheckAppSetFrameRate (Tx 251)", 0x14e82c),
            ("SetFrameFlowApsPolicy (Tx 63)", 0x14e410),
            ("SetAGPFrameRateState (Tx 66)", 0x14e99c),
            ("NotifyGameDynamicSwitchEvent (Tx 184)", 0x14efc4)
        ]
        
        for name, addr in funcs:
            print(f"\n==================== {name} @ 0x{addr:x} ====================")
            off = addr - text_addr
            code = text_data[off:off+150]
            for ins in md.disasm(code, addr):
                print(f"0x{ins.address:x}:\t{ins.mnemonic}\t{ins.op_str}")

if __name__ == '__main__':
    analyze_agp_methods()
