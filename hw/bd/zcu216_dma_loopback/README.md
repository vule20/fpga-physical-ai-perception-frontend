# ZCU216 DDR replay loopback

The block design connects AXI DMA's memory-to-stream output directly to its
stream-to-memory input. Both memory channels use the Zynq UltraScale+ PS
DDR through HP0. The PYNQ image exposes PS DDR through `pynq.allocate`, so
this check can reuse the board's existing memory setup. The Arm cores
schedule transfers at the fixture frame rate and verify the returned bytes.

## Build

From the repository root, use Vivado 2025.2 with the ZCU216 2.0 board files
and a synthesis license for `xczu49dr-ffvf1760-2-e`. The design targets a
100 MHz PL clock.

```sh
repo=$PWD
build=$(mktemp -d)
(cd "$build" && vivado -mode batch -source "$repo/hw/bd/zcu216_dma_loopback/build.tcl")
```

The build writes `replay_loopback.bit`, `replay_loopback.hwh`, `timing.rpt`,
and `utilization.rpt` to the build directory. To validate the block design
and generate its IP outputs without synthesis, add `-tclargs --validate-only`
to the Vivado command in a fresh build directory.

## Verify on the board

Generate the fixture with `python3 tools/prepare_droid_replay.py`. Copy
`data/droid-replay/` as `fixture/`, along with `check_replay.py` and the
paired `.bit` and `.hwh` files, to a working directory on the ZCU216. From
that directory, run with the
board's PYNQ environment and privileges to program the PL. The script loads
the loopback overlay in place of the current PL design.

```sh
sudo -n env XILINX_XRT=/usr /usr/local/share/pynq-venv/bin/python3 \
  check_replay.py replay_loopback.bit fixture --frames 1
```

After one frame passes, repeat with `--frames 44` for the full fixture and
`--frames 18000` for a nominal 10-minute run at 30 fps. The source cycles
when the requested count exceeds the fixture length. Ctrl-C stops the run.
The script checks the returned length and SHA-256 every time. It reports
submission intervals and absolute jitter relative to the target period from
an Arm software clock. The reported DMA DDR bandwidth counts one frame
read and one frame write per completed transfer over elapsed time. It is
an effective data rate and excludes other DDR traffic.

## Verification status

Vivado 2025.2 validated the block design and generated the hardware handoff
for the target part at the configured 100 MHz. Synthesis was blocked by an
expired device license. SSH identified the ZCU216 Rev A and PYNQ 3.0.0, and
all 44 file checksums matched after copying the fixture to the board. That
check covered file transfer. The FPGA readback and 10-minute measurements
still require a built overlay.
