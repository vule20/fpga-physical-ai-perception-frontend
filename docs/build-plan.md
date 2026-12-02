# Build plan

Five phases over about 15 part-time weeks (estimates, for a side project with
coding agents doing most of the HLS and host code). The camera path goes first:
it builds the whole route from sensor to host, and every later block reuses it.

Workshop deadlines for ISCA 2027 have not been checked yet. Set the end date
from them and work backward.

| Phase | Weeks | Deliverables | Gate to pass before the next phase |
| --- | --- | --- | --- |
| 1. Camera path | 1 to 4 | DDR replay, resize, PL timestamps, UDP packets; host receiver checks frames against OpenCV | Within 1 LSB of OpenCV; 30 fps for 10 min with no loss; latency measured |
| 2. Patches, host library | 5 to 6 | Patchify, patch-change filter, mask packer; host library API; runtime control registers | Patch-change statistics on DROID; data reduction measured |
| 3. Radar chain | 7 to 10 | DDR replay, range and Doppler FFT, CFAR, angle; detections on the same packet path | Detections match the host baseline; latency measured |
| 4. PTP, fusion, control | 11 to 12 | PTP sync, early fusion of radar onto patches; per-frame control of regions and thresholds | Fused path runs end to end on replay |
| 5. Study and paper | 13 to 15 | Offload map, sensors per host, contention; one closed-loop experiment; workshop draft; KR260 port if time allows | Draft ready for submission |

## Before starting

- [ ] Vivado license covers the ZU49DR (from 2026.1, RFSoC parts need a paid
      tier; the kit voucher covers one year; the University Program is the fallback).
- [ ] Find out which NIC the Ryzen machine can take (PCIe slot or USB4 only).
      If no 10G, debug on the ZCU216's 1GbE port first.
- [ ] Check which PL DDR4 configuration this ZCU216 carries.

## Phase 1: camera path (weeks 1 to 4)

The goal is one trusted route from sensor to host before any deeper processing.

1. **Frame source.** Replay recorded frames (RADIal or DROID) from PL DDR4 into
   an AXI-Stream video stream, 1280x720 at 30 fps. The ZCU216 has no camera
   connector; a live camera comes later through an FMC+ camera card or on the
   KR260 (SLVS-EC, USB 3.0).
2. **Processing.** Resize to 512x512 and normalize (Vitis Vision). Demosaic
   only if the data is raw Bayer.
3. **Time.** A 64-bit PL counter stamps every frame and packet. The host
   estimates the clock offset with a ping exchange. Full PTP sync comes in
   phase 4 with no change to the packet header.
4. **Packets.** UDP with the 32-byte header from
   [design.md, Section 6.1](design.md#61-wire-format-data-plane-udp), message
   type `frame`. 10G on SFP28 if the host takes a 10G NIC; otherwise 1GbE first.
5. **Host receiver.** Reassembles frames, compares them with OpenCV, and logs
   latency and loss.

Patch-change detection waits for phase 2: it is small once the path works, and
easier to debug on a path already trusted.

### Done when

- [ ] Resized frames match OpenCV `cv2.resize` (`INTER_LINEAR`) within 1 LSB
      per pixel, or the difference is explained.
- [ ] 30 fps sustained for 10 minutes with zero packet loss.
- [ ] Latency from capture to host measured, median and p99.
- [ ] Vivado resource and timing reports at the target clock.

### Suggested order of work

1. HLS resize kernel in C simulation against OpenCV (no hardware needed).
2. C synthesis reports for that kernel.
3. Host receiver and a packet generator on the host (loopback), so the host
   side is tested before the board sends anything.
4. Block design: DDR replay -> resize -> timestamp -> packetizer -> MAC.
5. On-board run, then the 10-minute soak test.

### First coding-agent task

> Build an HLS resize kernel for the ZCU216 (XCZU49DR) using the AMD Vitis
> Vision library: input 1280x720 RGB8 over AXI-Stream, output 512x512 RGB8 over
> AXI-Stream, bilinear interpolation, target clock 300 MHz.
>
> Write a C simulation testbench that runs 20 real frames (use RADIal camera
> frames or DROID frames; find an accessible sample yourself) and compares each
> output against OpenCV's cv2.resize with INTER_LINEAR. Report the max and mean
> absolute pixel error. Then run C synthesis and report latency per frame,
> initiation interval, and LUT/FF/DSP/BRAM/URAM use.
>
> If the Vitis Vision version, include paths or a tool step fails, find a
> workaround yourself (another library version, adjusting the build flow) and
> note what you changed and why. Put everything in a clean folder with a
> README, and write detailed commit messages for each step, including any
> workaround.

## Phases 2 to 5 in brief

- **Phase 2.** Add patchify and the patch-change filter after resize, with the
  "reference = last value sent" rule and a periodic full refresh. Ship the host
  library (C, Python bindings) and the control-plane protocol on the Arm cores.
  Measure the changed-patch fraction against threshold on DROID.
- **Phase 3.** Radar chain from DDR replay of RADIal cubes. Compare detections
  against the host baseline in [`models/radar_cpu_bench.py`](../models/radar_cpu_bench.py)
  (plus a C++ and ROCm version written for this phase). Replace the
  Section 7 radar estimates with Vivado reports.
- **Phase 4.** PTP lock of the PL counter; early fusion of detections onto
  patches; per-frame control writes (regions, thresholds, radar windows) so the
  closed-loop experiment is possible.
- **Phase 5.** The study: offload map, sensor suites per host, contention on
  the Ryzen, one closed-loop experiment. Write the workshop paper. Port to the
  KR260 if time allows.
