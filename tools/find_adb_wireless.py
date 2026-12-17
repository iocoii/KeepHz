#!/usr/bin/env python3
"""Print open high TCP ports on one LAN host for ADB TLS probing."""
import asyncio
import sys

HOST = sys.argv[1] if len(sys.argv) > 1 else "192.0.2.10"
START = int(sys.argv[2]) if len(sys.argv) > 2 else 30000
END = int(sys.argv[3]) if len(sys.argv) > 3 else 65535
BATCH = 512
TIMEOUT = 0.12


async def probe(port: int):
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(HOST, port), timeout=TIMEOUT
        )
        writer.close()
        await writer.wait_closed()
        return port
    except (OSError, asyncio.TimeoutError):
        return None


async def main():
    for first in range(START, END + 1, BATCH):
        last = min(first + BATCH, END + 1)
        results = await asyncio.gather(*(probe(p) for p in range(first, last)))
        for port in results:
            if port is not None:
                print(port, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
