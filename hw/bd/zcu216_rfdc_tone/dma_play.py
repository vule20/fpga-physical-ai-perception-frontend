#!/usr/bin/env python3
"""DMA a Python-generated waveform to the ZCU216 and play it in a loop."""

import argparse
import json
import math
from pathlib import Path
import time

from tone_ctl import ACTIVE, ENABLE, run, wait_for

SAMPLES = 2000
SAMPLE_RATE_HZ = 1_000_000_000
WAVEFORM_RAM = 0xA1000000
WRAPPED_MASK = 2

CDMA_CR = 0x00
CDMA_SR = 0x04
CDMA_ADDRESS_PAIRS = (0x18, 0x20)
CDMA_BTT = 0x28
CDMA_RESET = 1 << 2
CDMA_IDLE = 1 << 1
CDMA_IOC = 1 << 12
CDMA_ERRORS = (1 << 14) | (7 << 4)


def copy(cdma, source, destination, byte_count):
    if not cdma.read(CDMA_SR) & CDMA_IDLE:
        raise RuntimeError("Waveform CDMA is busy")
    cdma.write(CDMA_SR, CDMA_IOC)
    for offset, address in zip(CDMA_ADDRESS_PAIRS, (source, destination)):
        cdma.write(offset, address & 0xFFFFFFFF)
        cdma.write(offset + 4, address >> 32)
    cdma.write(CDMA_BTT, byte_count)

    def complete():
        status = cdma.read(CDMA_SR)
        if status & CDMA_ERRORS:
            raise RuntimeError(f"Waveform CDMA error (status {status:#010x})")
        return status & (CDMA_IDLE | CDMA_IOC) == (CDMA_IDLE | CDMA_IOC)

    wait_for(complete, "Waveform CDMA timed out")


def reset_cdma(cdma):
    cdma.write(CDMA_CR, CDMA_RESET)
    wait_for(lambda: not cdma.read(CDMA_CR) & CDMA_RESET,
             "Waveform CDMA did not acknowledge reset")


def play(bitstream, frequency_hz, samples_file, seconds):
    import numpy as np
    from pynq import Overlay, allocate

    if samples_file is None:
        phase = 2 * np.pi * frequency_hz * np.arange(SAMPLES) / SAMPLE_RATE_HZ
        samples = np.rint(4096 * np.sin(phase)).astype("<i2")
    else:
        if samples_file.stat().st_size != SAMPLES * 2:
            raise ValueError(f"Expected exactly {SAMPLES} little-endian int16 samples")
        samples = np.fromfile(samples_file, dtype="<i2")

    # Validate the overlay type before replacing the active design.
    overlay = Overlay(str(bitstream.resolve()), download=False)
    if "waveform_dma" not in overlay.ip_dict or "capture_gpio" in overlay.ip_dict:
        raise RuntimeError("Use an RFDC overlay built with --dma")
    run(bitstream, "load")

    cdma = overlay.waveform_dma.mmio
    gpio = overlay.tone_gpio
    with allocate(shape=(SAMPLES,), dtype="<i2") as source, \
            allocate(shape=(SAMPLES,), dtype="<i2") as result:
        source[:] = samples
        source.flush()
        result[:] = 0
        result.flush()
        try:
            copy(cdma, source.device_address, WAVEFORM_RAM, source.nbytes)
            copy(cdma, WAVEFORM_RAM, result.device_address, result.nbytes)
        except (RuntimeError, KeyboardInterrupt):
            reset_cdma(cdma)
            raise

        result.invalidate()
        if not np.array_equal(samples, result):
            raise RuntimeError("BRAM DMA round trip differed from the input samples")

    try:
        gpio.write(ENABLE, 1)
        wait_for(lambda: gpio.read(ACTIVE) & WRAPPED_MASK,
                 "DAC stream did not accept a complete waveform period")
        time.sleep(seconds)
    finally:
        gpio.write(ENABLE, 0)
        wait_for(lambda: not gpio.read(ACTIVE) & 1, "DAC stream did not mute")

    return {
        "dma_round_trip_bytes_verified": samples.nbytes,
        "dac_accepted_complete_period": True,
        "stream_muted_after_stop": True,
        "requested_tone_hz": frequency_hz if samples_file is None else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bitstream", type=Path, help="DMA overlay bitstream with adjacent .hwh")
    waveform = parser.add_mutually_exclusive_group()
    waveform.add_argument("--frequency-hz", type=int, default=200_000_000)
    waveform.add_argument("--samples", type=Path, help=f"raw {SAMPLES} signed int16 LE samples")
    parser.add_argument("--seconds", type=float, default=1.0, help="time to play before muting")
    args = parser.parse_args()
    bin_hz = SAMPLE_RATE_HZ // SAMPLES
    if args.samples is None and (not 0 < args.frequency_hz < SAMPLE_RATE_HZ // 2
                                 or args.frequency_hz % bin_hz):
        parser.error(f"frequency must be a multiple of {bin_hz} Hz between DC and Nyquist")
    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("--seconds must be finite and positive")
    try:
        print(json.dumps(play(args.bitstream, args.frequency_hz, args.samples, args.seconds)))
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
