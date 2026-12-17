#!/usr/bin/env python3
"""Render curated doctor probes without exposing adb identities or raw dumps."""

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sys

if __package__:
    from .display_modes import capture_size, parse_display_modes, parse_wm_size
else:
    from display_modes import capture_size, parse_display_modes, parse_wm_size


# Every measurement so far comes from one device: HONOR MagicPad 2, Snapdragon 8s Gen 3, MagicOS 10.
TESTED_SOC = "SM8635"
TESTED_SOC_NAME = "Snapdragon 8s Gen 3"
TESTED_MAGICOS_MAJOR = 10


def overall_verdict(soc: str, magicos: str, token: str) -> str:
    """One sentence a non-technical user can act on; token is OK, MISSING or UNKNOWN."""
    if token == "MISSING":
        return "Not supported on this firmware: the EncodeVirtualTest whitelist is not in libagp.so."
    if token != "OK":
        return "Unknown: libagp.so could not be inspected, so the bypass cannot be predicted."
    major = re.match(r"\D*(\d+)", magicos or "")
    older = bool(major) and int(major[1]) < TESTED_MAGICOS_MAJOR
    if soc.upper() == TESTED_SOC:
        if older:
            return (f"Likely: same chip as the tested device ({TESTED_SOC_NAME}), but an older MagicOS "
                    f"than the tested {TESTED_MAGICOS_MAJOR}; the 120 Hz behaviour must be checked during a capture.")
        return f"Very likely: same chip ({TESTED_SOC_NAME}) and MagicOS generation as the tested device."
    return ("Uncertain: the whitelist is present, but the chip differs from the tested "
            f"{TESTED_SOC_NAME}; untested, please send a device report.")


def render_report(probes: Path) -> tuple[str, str]:
    def read(name: str) -> str:
        path = probes / name
        return path.read_text(encoding="utf-8", errors="replace").strip() if path.exists() else ""

    def success(name: str) -> bool:
        return (probes / f"{name}.ok").exists()

    def safe(value: str) -> str:
        serial = os.environ.get("ADB_SERIAL", "")
        if serial:
            value = value.replace(serial, "[redacted]")
        return " ".join(value.split()).replace("|", "\\|").replace("`", "'")

    rows = []

    def row(label: str, status: str, detail: str) -> None:
        rows.append(f"| {label} | {status} | {safe(detail) or 'Not available'} |")

    row("ADB / shell permissions", "OK", "Authorized device; read-only probes")
    labels = {
        "ro.product.brand": "HONOR brand", "ro.product.model": "Model",
        "ro.product.device": "Device", "ro.build.version.magic": "MagicOS",
        "ro.build.version.release": "Android", "ro.build.display.id": "Build",
        "ro.soc.model": "SoC", "ro.board.platform": "Platform",
    }
    for prop, label in labels.items():
        value = read(prop) if success(prop) else ""
        status = "OK" if value else "UNKNOWN"
        if prop == "ro.product.brand" and value and value.casefold() != "honor":
            status = "MISSING"
        row(label, status, value)

    wm = read("wm_size") if success("wm_size") else ""
    sizes = re.findall(r"(?im)^\s*((?:Physical|Override) size:\s*\d+\s*x\s*\d+)\s*$", wm)
    row("wm size", "OK" if parse_wm_size(wm) else "UNKNOWN", "; ".join(sizes))
    density = re.findall(r"(?im)^\s*((?:Physical|Override) density:\s*\d+)\s*$",
                         read("wm_density") if success("wm_density") else "")
    row("wm density", "OK" if density else "UNKNOWN", "; ".join(density))
    width, height = capture_size(wm)
    row("Automatic capture size", "OK" if parse_wm_size(wm) else "UNKNOWN",
        f"{width}x{height}" + (" (fallback)" if not parse_wm_size(wm) else ""))

    display = parse_display_modes(read("display") if success("display") else "")

    def mode_text(mode: dict) -> str:
        return f"id {mode['id']}: {mode['width']}x{mode['height']} @ {mode['fps']:g} Hz"

    row("Supported modes (internal panel)", "OK" if display["modes"] else "UNKNOWN",
        "; ".join(mode_text(mode) for mode in display["modes"]))
    active = display["active_mode"]
    row("Active mode", "OK" if active else "UNKNOWN", mode_text(active) if active else "")
    maximum = display["max_refresh_rate"]
    row("Maximum refresh rate / 120 Hz support", "UNKNOWN" if maximum is None else
        ("OK" if maximum >= 119.5 else "MISSING"), f"{maximum:g} Hz" if maximum else "")

    services = read("services")
    agp = bool(re.search(r"\bAGPService\s*:", services))
    row("AGPService", ("OK" if agp else "MISSING") if success("services") else "UNKNOWN",
        "Present" if agp else "Not detected" if success("services") else "Cannot read service list")
    libraries = [line.split("\t") for line in read("libraries").splitlines() if "\t" in line]
    complete = all(success(f"lib_{directory.replace('/', '_')}") for directory in
                   ("/system/lib64", "/vendor/lib64", "/system_ext/lib64", "/product/lib64"))
    row("libagp.so", "OK" if libraries else "MISSING" if complete else "UNKNOWN",
        "; ".join(path for path, _ in libraries) or "Not detected in the four lib64 paths")
    for path, status in libraries:
        row("Whitelist EncodeVirtualTest", status, path)
    if not libraries:
        row("Whitelist EncodeVirtualTest", "UNKNOWN", "No library to inspect")

    soc = read("ro.soc.model") if success("ro.soc.model") else ""
    row("Same chip as the tested device", "UNKNOWN" if not soc else "OK" if soc.upper() == TESTED_SOC else "MISSING",
        f"{soc or 'unknown'} (tested: {TESTED_SOC}, {TESTED_SOC_NAME})")
    tokens = [status for _, status in libraries]
    token = "OK" if "OK" in tokens else "MISSING" if tokens and set(tokens) == {"MISSING"} else "UNKNOWN"
    verdict = overall_verdict(soc, read("ro.build.version.magic") if success("ro.build.version.magic") else "", token)

    report = "\n".join([
        "# KeepHz — device diagnostics", "",
        f"Date UTC: {datetime.now(timezone.utc).isoformat(timespec='seconds')}", "",
        "OK = detected; MISSING = not detected / requirement absent; UNKNOWN = unreadable data or unrecognized format.", "",
        f"**Overall: {verdict}**", "",
        "| Requirement / data | Verdict | Details |", "| --- | --- | --- |", *rows, "",
        "The whitelist and supported modes do not guarantee 120 Hz during capture: verify this on the device.", "",
    ])

    def filename_part(value: str) -> str:
        return re.sub(r"[^A-Za-z0-9_-]+", "_", safe(value)).strip("_")[:80] or "unknown"

    filename = f"{filename_part(read('ro.product.model'))}_{filename_part(read('ro.build.display.id'))}.md"
    return report, filename


def main() -> None:
    report, filename = render_report(Path(sys.argv[1]))
    destination = Path(sys.argv[2])
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / filename
    path.write_text(report, encoding="utf-8")
    print(report, end="")
    print(f"Report saved: results/devices/{filename}")


if __name__ == "__main__":
    main()
