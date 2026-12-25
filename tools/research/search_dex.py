#!/usr/bin/env python3
import zipfile
import re

def search_jar(jar_path, keywords):
    print(f"Searching {jar_path} for {keywords}...")
    with zipfile.ZipFile(jar_path, 'r') as z:
        for name in z.namelist():
            if name.endswith('.dex'):
                data = z.read(name)
                for kw in keywords:
                    pattern = kw.encode('utf-8')
                    matches = [m.start() for m in re.finditer(re.escape(pattern), data)]
                    if matches:
                        print(f"  [{name}] Found {len(matches)} occurrences of '{kw}'")
                        for idx in matches[:5]:
                            # Print surrounding ascii string
                            start = max(0, idx - 40)
                            end = min(len(data), idx + 60)
                            snippet = re.sub(rb'[^\x20-\x7e]', rb'.', data[start:end]).decode('ascii')
                            print(f"    0x{idx:x}: {snippet}")

if __name__ == '__main__':
    search_jar('framework/services-magic.jar', ['VirtualDisplay', 'DisplayModeDirector', 'displayManagerPolicy', 'ScreenRecord', 'unControlVd', 'LocalDisplayDevice', 'setDisplaySpecs'])
    search_jar('framework/services.jar', ['VirtualDisplayAdapter', 'DisplayModeDirector', 'enable_mode_limit_for_external_display', 'DisplayDeviceConfig'])
