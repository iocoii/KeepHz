#!/usr/bin/env python3
import zipfile
import struct
import hashlib
import zlib
import io
import shutil

def patch_dex(dex_bytes, old_str, new_str):
    # We can add new_str at the end of the dex and update the string_id offset for old_str
    string_ids_size = struct.unpack('<I', dex_bytes[0x38:0x3c])[0]
    string_ids_off = struct.unpack('<I', dex_bytes[0x3c:0x40])[0]
    
    dex_buf = bytearray(dex_bytes)
    
    # Encode new_str with uleb128 length
    def encode_uleb128(val):
        res = bytearray()
        while True:
            b = val & 0x7f
            val >>= 7
            if val != 0:
                res.append(b | 0x80)
            else:
                res.append(b)
                break
        return bytes(res)
    
    new_str_data = encode_uleb128(len(new_str)) + new_str.encode('utf-8') + b'\x00'
    
    # Append new string data at the end of DEX
    new_str_offset = len(dex_buf)
    dex_buf.extend(new_str_data)
    
    # Find string_id pointing to old_str
    found = 0
    for i in range(string_ids_size):
        off_pos = string_ids_off + i * 4
        s_off = struct.unpack('<I', dex_buf[off_pos:off_pos+4])[0]
        # Read string at s_off
        # skip uleb128
        pos = s_off
        while dex_buf[pos] & 0x80:
            pos += 1
        pos += 1
        # Check if matches old_str
        if dex_buf[pos:pos+len(old_str)+1] == old_str.encode('utf-8') + b'\x00':
            print(f"Found string '{old_str}' at index {i}, offset {hex(s_off)}")
            # Update string_id offset to point to new_str_offset
            dex_buf[off_pos:off_pos+4] = struct.pack('<I', new_str_offset)
            found += 1
            
    print(f"Patched {found} string references to '{new_str}'")
    
    # Update file size in header (offset 0x20)
    dex_buf[0x20:0x24] = struct.pack('<I', len(dex_buf))
    
    # Update SHA-1 signature (offset 0x0c, 20 bytes) of data from 0x20 to end
    sha1 = hashlib.sha1(dex_buf[0x20:]).digest()
    dex_buf[0x0c:0x20] = sha1
    
    # Update adler32 checksum (offset 0x08, 4 bytes) of data from 0x0c to end
    adler = zlib.adler32(dex_buf[0x0c:]) & 0xffffffff
    dex_buf[0x08:0x0c] = struct.pack('<I', adler)
    
    return bytes(dex_buf)

def patch_server():
    shutil.copy('tools/scrcpy-linux-x86_64-v4.1/scrcpy-server', 'tools/scrcpy-server-patched')
    with zipfile.ZipFile('tools/scrcpy-linux-x86_64-v4.1/scrcpy-server', 'r') as zin:
        dex = zin.read('classes.dex')
        patched_dex = patch_dex(dex, 'scrcpy', 'EncodeVirtualTest')
        
        # Build new jar
        with zipfile.ZipFile('tools/scrcpy-server-patched', 'w') as zout:
            for item in zin.infolist():
                if item.filename == 'classes.dex':
                    zout.writestr(item, patched_dex)
                else:
                    zout.writestr(item, zin.read(item.filename))
    print("Patched scrcpy-server saved to tools/scrcpy-server-patched")

if __name__ == '__main__':
    patch_server()
