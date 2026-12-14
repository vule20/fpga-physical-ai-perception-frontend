#!/usr/bin/env python3
"""Control the standalone ZCU216 RF-DAC tone overlay from board-side PYNQ."""

import argparse
import json
import os
from pathlib import Path
import time

TILE = 2  # Physical DAC tile 230
FREQUENCY_HZ = 200_000_000  # Programmed waveform, not an RF measurement
ENABLE = 0x00  # AXI GPIO channel 1 data, bit 0 (write)
ACTIVE = 0x08  # AXI GPIO channel 2 data, bit 0 (read)
TILE_RUNNING = 15  # RFDC startup state machine completed


def wait_for(predicate, message, timeout=2.0):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise RuntimeError(message)
        time.sleep(0.01)


def run(bitstream, command):
    from pynq import Overlay
    import xrfdc  # noqa: F401  Registers the RFDC driver before loading the overlay.

    overlay = Overlay(str(bitstream.resolve()), download=False)
    if command == "load":
        # A bare sudo invocation drops the board name set by PYNQ's login shell.
        os.environ.setdefault("BOARD", "ZCU216")
        import xrfclk

        # Apply the PL clock mux pins, then program CLK104 and restart the DAC.
        overlay.download()
        overlay.tone_gpio.write(ENABLE, 0)
        xrfclk.set_ref_clks(lmk_freq=500.0, lmx_freq=4000.0)
        overlay.rfdc.dac_tiles[TILE].StartUp()
    elif not overlay.is_loaded():
        raise RuntimeError("This overlay is not loaded. Run the load command first.")

    gpio = overlay.tone_gpio
    rfdc = overlay.rfdc

    def status():
        tile = rfdc.IPStatus["DACTileStatus"][TILE]
        block = rfdc.dac_tiles[TILE].blocks[0].BlockStatus
        return {
            "requested_tone_hz": FREQUENCY_HZ,
            "dac_tile_state": tile["TileState"],
            "dac_powered": bool(tile["PowerUpState"]),
            "datapath_clocks_ready": bool(block["DataPathClocksStatus"]),
            "dac_sample_rate_gsps": block["SamplingFreq"],
            "stream_tone_active": bool(gpio.read(ACTIVE) & 1),
        }

    def ready():
        current = status()
        return (current["dac_tile_state"] == TILE_RUNNING
                and current["dac_powered"] and current["datapath_clocks_ready"])

    if command in ("load", "start"):
        wait_for(ready, "DAC tile did not finish startup with datapath clocks ready")
    if command in ("start", "stop"):
        enabled = command == "start"
        gpio.write(ENABLE, int(enabled))
        try:
            wait_for(lambda: bool(gpio.read(ACTIVE) & 1) == enabled,
                     "DAC stream did not acknowledge the tone state")
        except BaseException:
            gpio.write(ENABLE, 0)
            raise

    return status()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bitstream", type=Path, help="bitstream with adjacent .hwh file")
    parser.add_argument("command", choices=("load", "start", "stop", "status"))
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.bitstream, args.command), sort_keys=True))
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
