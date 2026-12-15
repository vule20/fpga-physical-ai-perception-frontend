#!/usr/bin/env python3
"""Tune DAC230 and DMA a finite 2 GS/s capture from ADC226."""

import argparse
import json
import math
from pathlib import Path
import time

from dma_play import SAMPLES, WAVEFORM_RAM, WRAPPED_MASK, copy, reset_cdma
from tone_ctl import ACTIVE, ENABLE, TILE, run, wait_for

ADC_RAM = 0xA1002000
ADC_SAMPLES = 2048
ADC_SAMPLE_RATE_HZ = 2_000_000_000
UNWRITTEN = -32767  # Raw 14-bit RFDC ADC samples are left-aligned in int16.
PLL_LOCKED = 2


def test(bitstream, frequency_mhz, seconds):
    import numpy as np
    from pynq import Overlay, allocate
    import xrfdc

    overlay = Overlay(str(bitstream.resolve()), download=False)
    if "capture_gpio" not in overlay.ip_dict:
        raise RuntimeError("Use an RFDC overlay built with --rf-test")
    run(bitstream, "load")

    dac = overlay.rfdc.dac_tiles[TILE]
    adc = overlay.rfdc.adc_tiles[TILE]
    adc.StartUp()
    wait_for(lambda: adc.PLLLockStatus == PLL_LOCKED
             and dac.PLLLockStatus == PLL_LOCKED
             and adc.blocks[0].BlockStatus["DataPathClocksStatus"],
             "DAC or ADC PLL did not lock, or ADC datapath clocks are unavailable")
    adc_rate = adc.blocks[0].BlockStatus["SamplingFreq"]
    decimation = adc.blocks[0].DecimationFactor
    if not math.isclose(adc_rate * 1e9 / decimation, ADC_SAMPLE_RATE_HZ):
        raise RuntimeError("Unexpected ADC sample rate or decimation")

    mixer = dict(dac.blocks[0].MixerSettings)
    if (mixer["MixerType"] != xrfdc.MIXER_TYPE_FINE
            or mixer["MixerMode"] != xrfdc.MIXER_MODE_C2R):
        raise RuntimeError("Expected the DAC fine mixer in I/Q-to-real mode")
    mixer.update(Freq=float(frequency_mhz), PhaseOffset=0.0,
                 EventSource=xrfdc.EVNT_SRC_IMMEDIATE)
    dac.blocks[0].MixerSettings = mixer
    nco_mhz = dac.blocks[0].MixerSettings["Freq"]
    if not math.isclose(nco_mhz, frequency_mhz, rel_tol=0.0, abs_tol=1e-6):
        raise RuntimeError(f"DAC mixer read back {nco_mhz:g} MHz")

    cdma = overlay.waveform_dma.mmio
    tx = overlay.tone_gpio
    rx = overlay.capture_gpio
    with allocate(shape=(SAMPLES,), dtype="<i2") as baseband, \
            allocate(shape=(ADC_SAMPLES,), dtype="<i2") as capture:
        # Constant I and zero Q produce a tone at the mixer frequency.
        baseband[0::2] = 4096
        baseband[1::2] = 0
        baseband.flush()
        capture[:] = UNWRITTEN
        capture.flush()
        try:
            copy(cdma, baseband.device_address, WAVEFORM_RAM, baseband.nbytes)
            # Seed the FPGA buffer so even an all-zero capture proves it was overwritten.
            copy(cdma, capture.device_address, ADC_RAM, capture.nbytes)
            capture[:] = 0
            capture.flush()
            copy(cdma, ADC_RAM, capture.device_address, capture.nbytes)
            capture.invalidate()
            if np.any(capture != UNWRITTEN):
                raise RuntimeError("ADC RAM initialization did not read back exactly")
            tx.write(ENABLE, 1)
            wait_for(lambda: tx.read(ACTIVE) & WRAPPED_MASK,
                     "DAC stream did not accept one baseband period")
            rx.write(ENABLE, 1)
            wait_for(lambda: rx.read(ACTIVE) & 1, "ADC capture timed out")
            copy(cdma, ADC_RAM, capture.device_address, capture.nbytes)
            capture.invalidate()
            samples = np.array(capture)
            if np.any(samples == UNWRITTEN):
                raise RuntimeError("ADC DMA readback left unwritten samples")
            time.sleep(seconds)
        except (RuntimeError, KeyboardInterrupt):
            reset_cdma(cdma)
            raise
        finally:
            tx.write(ENABLE, 0)
            rx.write(ENABLE, 0)
        wait_for(lambda: not tx.read(ACTIVE) & 1, "DAC stream did not mute")

    info = {
        "dac_mixer_mhz": nco_mhz,
        "adc_sample_rate_gsps": adc_rate,
        "adc_decimation": decimation,
        "captured_samples": int(samples.size),
        "captured_bytes": int(samples.nbytes),
        "adc_min_code": int(samples.min()),
        "adc_max_code": int(samples.max()),
    }
    return samples, info


def main():
    import numpy as np

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bitstream", type=Path, help="RF test bitstream with adjacent .hwh")
    parser.add_argument("--mhz", type=int, choices=(500, 1000), required=True)
    parser.add_argument("--seconds", type=float, default=0.2, help="hold RF output for the instrument")
    parser.add_argument("--capture", type=Path, help="save raw signed int16 LE ADC data")
    parser.add_argument("--verify-loopback", action="store_true",
                        help="verify a cabled 500 MHz DAC-to-ADC signal by FFT")
    args = parser.parse_args()
    if not math.isfinite(args.seconds) or args.seconds < 0:
        parser.error("--seconds must be finite and nonnegative")
    if args.verify_loopback and args.mhz != 500:
        parser.error("1 GHz is at Nyquist for this real ADC capture")
    try:
        samples, info = test(args.bitstream, args.mhz, args.seconds)
        if args.capture:
            samples.tofile(args.capture)
        if args.verify_loopback:
            signal = samples.astype(float) - samples.mean()
            power = abs(np.fft.rfft(signal * np.hanning(samples.size))) ** 2
            peak = 1 + int(np.argmax(power[1:]))
            bin_hz = ADC_SAMPLE_RATE_HZ / samples.size
            info["loopback_peak_hz"] = peak * bin_hz
            floor = max(float(np.median(power[1:])), np.finfo(float).tiny)
            if abs(peak * bin_hz - 500e6) > bin_hz or power[peak] < 100 * floor:
                raise RuntimeError(f"500 MHz loopback tone check failed: {info}")
        print(json.dumps(info, sort_keys=True))
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
