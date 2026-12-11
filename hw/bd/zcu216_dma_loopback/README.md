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
paired `.bit` and `.hwh` files, to a working directory on the ZCU216. Run
with the board's PYNQ environment and privileges to program the PL. The
script loads the loopback overlay in place of the current PL design.

```sh
sudo -n env XILINX_XRT=/usr /usr/local/share/pynq-venv/bin/python3 \
  check_replay.py replay_loopback.bit fixture --frames 1
```

After one frame passes, repeat with `--frames 44` for the full fixture and
`--frames 18001` to schedule 10 minutes between the first and last frame at
30 fps. The source cycles when the requested count exceeds the fixture
length. Ctrl-C stops the run.
The script checks the returned length and SHA-256 every time. It reports
submission intervals and absolute jitter relative to the target period from
an Arm software clock. The reported DMA DDR bandwidth counts one frame
read and one frame write per completed transfer over elapsed time. It is
an effective data rate and excludes other DDR traffic.

## Verification status

Vivado 2025.2 implemented the design on `xczu49dr-ffvf1760-2-e` at 100 MHz
with +6.423 ns setup slack and +0.013 ns hold slack. The post-implementation
report shows 4,554 LUTs, 7,356 registers, three BRAM tiles, and no URAM or DSPs.

On a ZCU216 Rev A with PYNQ 3.0.0, all 44 fixture frames matched the manifest
after AXI DMA readback. The initial run averaged 20.31 fps. On-board profiling
showed SHA-256 over the DMA mapping took about 42 ms per frame. The checker
now hashes a CPU-cached copy of each readback buffer so every frame can be
verified at the target rate.

The 10-minute hardware run used the ZCU216 Rev A, PYNQ 3.0.0, and the
Vivado 2025.2 overlay at 100 MHz. Frame intervals use Arm software timestamps.

| Metric | Result |
| --- | ---: |
| Frames verified | 18,001 |
| SHA-256 mismatches | 0 |
| Elapsed time | 600.030 s |
| Sustained rate | 30.000 fps |
| Median / p99 frame interval | 33.334 / 33.354 ms |
| Median / p99 absolute interval jitter | 0.009 / 0.029 ms |
| Effective DMA DDR read and write bandwidth | 165.889 MB/s |

## Replay through the HLS resize

The resize variant keeps the PS DDR, HP0, and AXI DMA path at 100 MHz. The
HLS resize IP runs on PL1 at 300 MHz. An AXI-Stream clock converter on each
side carries the 64-bit stream and per-frame `TLAST`. The control SmartConnect
also bridges the Arm's AXI-Lite connection into the resize clock domain.

```mermaid
flowchart LR
    DDR[PS DDR4] -->|HP0 read| TX[DMA MM2S at 100 MHz]
    TX --> IN[AXI Stream clock converter]
    IN --> RESIZE[RGB8 resize at 300 MHz]
    RESIZE --> OUT[AXI Stream clock converter]
    OUT --> RX[DMA S2MM at 100 MHz]
    RX -->|HP0 write| DDR
```

Run the C simulation and C synthesis in the
[resize kernel README](../../hls/resize/README.md) and keep the generated
`resize_hls` project and `reference` directory. In the following commands,
`repo` is the repository root and `work` is that HLS build directory.

```sh
RESIZE_HLS_PROJECT="$work/resize_hls" RESIZE_IP_ZIP="$work/resize_top.zip" \
  vitis-run --mode hls --tcl "$repo/hw/bd/zcu216_dma_loopback/package_resize.tcl"
mkdir "$work/ip" "$work/board-build"
unzip -q "$work/resize_top.zip" -d "$work/ip"
(cd "$work/board-build" && RESIZE_IP_REPO="$work/ip" \
  vivado -mode batch -source "$repo/hw/bd/zcu216_dma_loopback/build.tcl")
```

With `RESIZE_IP_REPO` set, the build writes `replay_resize.bit` and
`replay_resize.hwh`. Copy both files, the `reference` directory, and both
`check_resize.py` and `check_replay.py` to the ZCU216. From that directory:

```sh
sudo -n env XILINX_XRT=/usr /usr/local/share/pynq-venv/bin/python3 \
  check_resize.py replay_resize.bit reference --frames 20
```

The checker verifies the DMA receive length and compares every output
channel sample against OpenCV with a 1 LSB tolerance. Its transfer time
covers the Arm's resize start through DMA completion and cache synchronization.

### Resize verification results

Vivado 2025.2 post-implementation results for `xczu49dr-ffvf1760-2-e` at
100 MHz DMA and 300 MHz resize (2026-12-03):

| Metric | Result |
| --- | ---: |
| DMA setup / hold slack | +5.654 / +0.006 ns |
| Resize setup / hold slack | +0.639 / +0.008 ns |
| LUTs / registers / DSPs | 6,483 / 10,689 / 16 |
| BRAM tiles / URAM | 7.5 / 0 |

On a ZCU216 Rev A with PYNQ 3.0.0, the clock registers reported 99.999 MHz
for DMA and 299.997 MHz for resize. The first frame and then the 20-frame
DROID run passed. Across the 20 full-frame readbacks, the maximum absolute
error against OpenCV 4.11.0 `INTER_LINEAR` was 1 LSB and the mean was 0.268512 LSB.
The median transfer time from Arm software timestamps was 24.989 ms per
frame in the 20-frame run.

## Local replay controls

The controlled variant adds a PL BRAM-backed [AXI-Lite register page](../../../docs/design.md#camera-replay-registers-on-zcu216)
and a [register-controlled AXI-Stream switch](https://docs.amd.com/r/en-US/pg085-axi4stream-infrastructure/AXI4-Stream-Switch).
The switch selects the resize path or sends the original RGB8 frame straight
back to DMA. The PYNQ driver commits the route between runs, submits DMA
frames while active, and publishes the counters through MMIO. Drive one
instance per loaded overlay and poll `step()` to submit frames as they become
due. `stop()` lets any current transfer finish and prevents the next one.
Frame deadlines are spaced one period apart; after a stall of a period or more
the schedule restarts instead of bursting. The server copies output frames out
of the DMA buffer only when it writes a frame log.

With the resize IP packaged as above, build from a new directory:

```sh
mkdir "$work/controlled-build"
(cd "$work/controlled-build" && REPLAY_CONTROLS=1 RESIZE_IP_REPO="$work/ip" \
  vivado -mode batch -source "$repo/hw/bd/zcu216_dma_loopback/build.tcl")
```

Copy `replay_controlled.bit`, `replay_controlled.hwh`, the OpenCV `reference`
directory, and `check_replay.py`, `replay_driver.py`, and
`check_replay_controls.py` to the board. From the board work directory:

```sh
sudo -n env XILINX_XRT=/usr /usr/local/share/pynq-venv/bin/python3 \
  check_replay_controls.py replay_controlled.bit reference
```

The checker exercises short runs for source exhaustion, loop and frame-count
limits, rate, bypass and return to resize, readback counters, and stop. The
host test suite covers these driver transitions with simulated MMIO and DMA,
including a DMA fault that requires the overlay to be reloaded.

### Controlled replay results

Vivado 2025.2 implemented the controlled variant for `xczu49dr-ffvf1760-2-e`
at 100 MHz DMA and 300 MHz resize. Routed setup slack was +6.399 ns in the
DMA domain and +0.611 ns in the resize domain. Overall hold slack was
+0.002 ns. The post-implementation report shows 7,450 LUTs, 11,469 registers,
16 DSPs, 9.5 BRAM tiles, and no URAM.

On the ZCU216 Rev A with PYNQ 3.0.0, three resized readbacks matched the
OpenCV reference within 1 LSB. Three bypass readbacks matched the original
RGB8 bytes, including wrapping to the first frame. The median bypass frame
interval was 202.437 ms at a requested 5 fps, measured by the Arm software
clock at completion. After stopping a restarted resize run, `frames_in`
and `frames_out` both read 1, with zero DMA errors.

### Controlled replay with the faster resize

Rebuilt with the one-pixel-per-clock resize kernel (2026-12-03). Vivado 2025.2
post-implementation results for `xczu49dr-ffvf1760-2-e` at 100 MHz DMA and
300 MHz resize:

| Metric | Result |
| --- | ---: |
| DMA setup slack | +5.012 ns |
| Resize setup slack | +0.537 ns |
| Overall hold slack | +0.006 ns |
| LUTs / registers / DSPs | 7,413 / 11,153 / 16 |
| BRAM tiles / URAM | 9.5 / 0 |

On the ZCU216 Rev A with PYNQ 3.0.0, DMA plus resize took 4.603 ms median and
4.788 ms maximum over 60 frames (Arm software clock, resize start through DMA
completion), down from 25.1 ms. Resized readback stayed within 1 LSB of OpenCV
on all 20 reference frames.

A 10-minute run of this overlay through the UDP server at 60 fps requested, in
resize mode and without a frame log, measured 60.0007 fps over 599.1 s on the
same board, with 36,000 frames in, 36,000 out and no errors (code at
`9528428`). The rate is the `frames_out` difference over desktop clock time,
from `tools/measure_replay_rate.py --rate 60`. The server did not copy output
frames. The run did not check pixel content or per-frame jitter, did not cover
bypass, and replayed one stream, so it does not demonstrate two cameras.

## Frame timestamps

The controlled overlay includes
[`frame_timestamp`](../../rtl/timestamp/README.md) after the DMA read channel;
registers are in
[design.md](../../../docs/design.md#frame-timestamp-registers). The server reads each frame's capture
time for [streaming](#streaming-frames-to-the-host). Copy `check_timestamp.py` with the controlled replay files and run:

```sh
sudo -n env XILINX_XRT=/usr /usr/local/share/pynq-venv/bin/python3 \
  check_timestamp.py replay_controlled.bit reference/input.rgb
```

It replays 900 frames at 30 fps in each mode and checks that every frame is
counted once, that capture times increase, and that the median interval is
within 2% of the period.

Vivado 2025.2 post-implementation, `xczu49dr-ffvf1760-2-e`, 100 MHz DMA and
300 MHz resize (2026-12-04): setup slack +6.116 / +0.646 ns, overall hold
+0.013 ns, 7,629 LUTs, 11,466 registers, 16 DSPs, 9.5 BRAM tiles, no URAM.

On the ZCU216 Rev A with PYNQ 3.0.0, capture times from the PL counter:

| Interval, 900 frames at 30 fps | Mean | Median | p99 | Min | Max |
| --- | ---: | ---: | ---: | ---: | ---: |
| Resize (ms) | 33.332 | 32.956 | 34.434 | 32.329 | 34.467 |
| Bypass (ms) | 33.334 | 33.554 | 33.941 | 32.347 | 33.973 |

The spread is the Arm's software scheduling of DMA submissions, which the
counter records; it is not counter jitter. Against the Arm's monotonic clock
over each run the PL counter was 5.6 and 6.0 ppm slow.

If a Vivado synthesis run stops with `Abnormal program termination`, rebuild in
a new directory with `VIVADO_JOBS=2`.

## Streaming frames to the host

With `--stream-to HOST` the server sends each completed frame in the
[data-plane format](../../../docs/design.md#61-wire-format-data-plane-udp).
Also copy `frame_sender.py` and `host/fe_packet.py` to the board work directory;
the server needs both even without streaming. Receive with
[`host/fe_receive.py`](../../../host/README.md) bound to the desktop address.

A separate thread paces each frame over at least half its period, extending
the send window up to 80% for larger frames to target a payload rate of
500 Mb/s within the window. The DMA wait yields between polls so the
sender can run. If the four-frame queue fills, dropped frames still consume
a sequence number and are counted in the shutdown log. Streaming copies every
output out of the DMA buffer.

`t_capture` is the PL counter at the frame's first beat into the PL, and
`t_emit` is on the same time base
([design.md](../../../docs/design.md#61-wire-format-data-plane-udp)). The
server needs the overlay's `frame_time` block and stops at start without it.

### Capture-to-host latency

With the server streaming, start the receiver with `--log`, then the offset
measurement, then the replay. The measurement must run longer than the replay.

```sh
python3 host/fe_receive.py --bind "$HOST_IP" --expect 18000 --idle-timeout 3 --log frames.csv
python3 tools/clock_offset.py measure --host "$BOARD_IP" --seconds 640 --output offsets.csv
python3 tools/replay_ctl.py --host "$BOARD_IP" start --frames 18000 --rate 30 --loop
python3 tools/clock_offset.py latency offsets.csv frames.csv
```

Run each of the first two in its own terminal. `measure` reports the round-trip
distribution and the drift of the PL counter against the host's `time.time_ns()`.
`latency` reports capture to complete frame at the host. Each offset sample
assumes equal delay in both directions and can be wrong by half its round trip
(`offset_bound_ms` is the worst). The fit is a straight line, so check
`max_fit_residual_ms` for host clock adjustments during the run.

A smoke test on the ZCU216 Rev A with PYNQ 3.0.0 (2026-12-04, Vivado 2025.2
overlay, 100 MHz DMA and 300 MHz resize) streamed 150 resized frames at 5 fps.
The board was wired to a router and the desktop was on Wi-Fi, so these numbers
show that the path works and are not the latency result.

| Hardware measurement, software host clock | Result |
| --- | ---: |
| Frames sent by the board / complete at the desktop | 150 / 76 |
| Packets lost | 12,943 |
| Complete frames against OpenCV, maximum error | 1 LSB |
| Capture to first packet emit, median (board time only) | 10.40 ms |
| Ping round trip, median / p99 | 2.52 / 22.65 ms |
| PL counter drift against the desktop clock, 45 s | -9.5 ppm |
| Capture to complete frame, median / p99 | 111.8 / 159.3 ms |

Capture times increased with a median step of 200.4 ms. The sender spreads a
frame over at least half the period (100 ms at 5 fps), which dominates the
capture-to-complete time. The desktop granted a 425,984-byte receive buffer;
the loss was not split between the socket and the Wi-Fi path. Latency covers
complete frames only.

### Wired PL capture timestamps on the campus LAN

On 2026-12-09 the ZCU216 Rev A and Core i7-14700 desktop shared a campus
Ethernet subnet. Both ports negotiated 1 Gbps full duplex and exchanged
packets directly. The ZCU216 used PYNQ 3.0.0, Linux 5.15.19-xilinx-v2022.1
and Python 3.10.4. It ran the Vivado 2025.2 controlled overlay for
`xczu49dr-ffvf1760-2-e` at 100 MHz DMA and 300 MHz resize. The receiver
used Linux 6.8.0-151, Python 3.11.10 and a 64 MiB UDP receive buffer.
Live display was off. A temporary source-address check on the board accepted
control requests only from the test desktop.

| Measurement | Result | Source |
| --- | --- | --- |
| Frames completed on board / desktop | 18,000 / 18,000 | Replay counters and desktop reassembly |
| Packet loss / reorder | 0 / 0 | Desktop reassembly, 9,846,000 received datagrams |
| DMA errors | 0 | Board replay counters |
| Receive rate over 599.96 s | 30.000 fps | Desktop complete-frame timestamps |
| PL capture interval, median / p99 | 33.289 / 34.326 ms | PL capture stamps in consecutive frames |
| Offset measurement | 640.16 s, 5,096 replies, 0 lost | UDP time-block exchanges |
| Ping RTT, median / p99 | 0.417 / 12.884 ms | Desktop monotonic clock |
| PL drift relative to desktop | -8.75 ppm | Linear fit to the shortest ping of each burst |
| Offset bound / maximum fit residual | 1.553 / 1.352 ms | Half the worst retained RTT and offset fit |
| PL capture to first packet emit, median / p99 | 10.41 / 14.80 ms | PL capture and Arm software emit stamps on the PL time base |
| PL capture to complete frame, median / p99 | **32.79 / 48.14 ms** | PL capture and desktop receive, adjusted by the offset fit |

The main run replayed the 20 recorded DROID source frames at 30 fps for
10 minutes using the commands above. Capture timestamps increased on every
frame, and offset samples covered the full replay.
A separate 60-frame run saved the received images and compared their
channel bytes with the existing OpenCV `INTER_LINEAR` reference. The
maximum absolute error was 1 LSB, with zero bytes over tolerance.

These are measurements for the shared campus switch. The isolated-link
latency run remains open.

## Desktop control over UDP

`replay_server.py` runs on the board and is the only process that touches DMA
and MMIO. It loads the controlled overlay, serves the
[control protocol](../../../docs/design.md#control-protocol-version-1) and
polls `ReplayDriver.step()` on one thread. Run one instance per board. The
protocol has no authentication, so bind it only to a trusted lab network.

Copy `replay_controlled.bit`, `replay_controlled.hwh`, the OpenCV `reference`
directory, and `check_replay.py`, `replay_driver.py`, `replay_protocol.py`,
`replay_server.py`, `frame_sender.py` and `host/fe_packet.py` to a board work
directory. From that directory:

```sh
sudo -n env XILINX_XRT=/usr /usr/local/share/pynq-venv/bin/python3 \
  replay_server.py replay_controlled.bit reference/input.rgb --bind "$BOARD_IP"
```

On the desktop, from the repository root (Python 3.8 or later, no packages):

```sh
python3 tools/replay_ctl.py --host "$BOARD_IP" version
python3 tools/replay_ctl.py --host "$BOARD_IP" start --frames 100 --rate 30 --loop
python3 tools/replay_ctl.py --host "$BOARD_IP" start --frames 20 --bypass
python3 tools/replay_ctl.py --host "$BOARD_IP" status
python3 tools/replay_ctl.py --host "$BOARD_IP" stop
```

A second `start` is rejected until the active run ends or is stopped. Without
`--loop` a run also ends at the last source frame. Stop the server with Ctrl-C
or SIGTERM. To send replay frames to the desktop, pass `--stream-to`.

### Verify from the desktop

Start the server with a frame log, which records each completed frame and its
difference from the reference. This adds work per frame, so leave it off
otherwise.

```sh
sudo -n env XILINX_XRT=/usr /usr/local/share/pynq-venv/bin/python3 \
  replay_server.py replay_controlled.bit reference/input.rgb --bind "$BOARD_IP" \
  --expected reference/expected.rgb --frame-log frames.jsonl
```

Then run on the desktop, with the source frame count of the reference (20 here)
and the absolute board path of `frames.jsonl`:

```sh
python3 tools/check_replay_udp.py --host "$BOARD_IP" --ssh zcu216 \
  --frame-log "$BOARD_WORK/frames.jsonl" --source-frames 20
```
