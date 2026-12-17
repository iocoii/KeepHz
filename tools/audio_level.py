#!/usr/bin/env python3
"""Live level meter for the KeepHz playback-only audio track.

Demuxes the unified MPEG-TS with ffmpeg, reads the decoded PCM as float32 and
prints one line per second: left/right RMS in dBFS, stereo correlation, sample
peak and clipped count.  This is how a silent or microphone-contaminated tap is
told apart quickly:

  * rms -91 dB / flat  -> the loopback is not seeing the player at all
  * corr ~ +1.0         -> mono-folded input (a microphone, not game playback)
  * corr well below 1   -> genuine stereo playback
  * clipping            -> pre-encoder gain (AUDIO_GAIN_DB) set too high

    ./tools/audio_level.py [port] [seconds]
    ./tools/audio_level.py 12347 20

Works on any host that has ffmpeg, so the same command applies to Pop!_OS and
to the Windows 11 laptop later.
"""
import math
import struct
import subprocess
import sys

SAMPLE_RATE = 48000
CHANNELS = 2


def dbfs(value):
    return float("-inf") if value <= 0.0 else 20.0 * math.log10(value)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 12347
    seconds = int(sys.argv[2]) if len(sys.argv) > 2 else 10
    url = "tcp://127.0.0.1:%d?listen=0" % port
    decoder = subprocess.Popen(
        # MPEG-TS over TCP needs real probing: the PAT/PMT have to be seen and
        # the AAC stream identified before the demuxer will hand out samples.
        [
        "ffmpeg", "-v", "error", "-fflags", "+genpts",
         "-analyzeduration", "1000000", "-probesize", "2000000",
         "-rw_timeout", "8000000", "-f", "mpegts", "-i", url,
         "-map", "0:a:0", "-vn", "-ac", str(CHANNELS), "-ar", str(SAMPLE_RATE),
         "-f", "f32le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    print("listening on %s for %d s (one line per half second; make some noise)"
          % (url, seconds), flush=True)
    # One second of stereo float32: 48000 frames * 2 channels * 4 bytes.
    frame_bytes = SAMPLE_RATE * CHANNELS * 4
    step = SAMPLE_RATE // 2  # half-second resolution: 24000 frames
    chunk = step * CHANNELS * 4
    remaining = seconds * frame_bytes
    printed = 0
    try:
        while remaining > 0 and printed < seconds * 2:
            data = decoder.stdout.read(chunk)
            if not data or len(data) < chunk:
                break
            remaining -= len(data)
            printed += 1
            samples = struct.unpack("<%df" % (len(data) // 4), data)
            left = samples[0::2]
            right = samples[1::2]
            sum_l = sum_r = sum_lr = sum_ll = sum_rr = 0.0
            peak = 0.0
            clipped = 0
            for index in range(len(left)):
                l = left[index]
                r = right[index]
                sum_l += l * l
                sum_r += r * r
                sum_lr += l * r
                sum_ll += l * l
                sum_rr += r * r
                magnitude = max(abs(l), abs(r))
                if magnitude > peak:
                    peak = magnitude
                if magnitude >= 0.999:
                    clipped += 1
            rms = math.sqrt((sum_l + sum_r) / (2.0 * len(left)))
            denominator = math.sqrt(sum_ll * sum_rr) or 1e-12
            correlation = sum_lr / denominator
            print("  t=%4.1fs rms %7.1f dBFS  L %7.1f  R %7.1f  peak %7.1f  corr %+0.3f  clip %d"
                  % (printed * 0.5, dbfs(rms), dbfs(math.sqrt(sum_l / len(left))),
                     dbfs(math.sqrt(sum_r / len(right))), dbfs(peak), correlation, clipped), flush=True)
    finally:
        decoder.terminate()
        try:
            decoder.wait(timeout=2)
        except subprocess.TimeoutExpired:
            decoder.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
