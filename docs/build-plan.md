# Build plan

Five phases over about 15 part-time weeks (estimates, for a side project with
coding agents doing most of the HLS and host code). The camera path goes first:
it builds the whole route from sensor to host, and every later block reuses it.

Workshop deadlines for ISCA 2027 have not been checked yet. Set the end date
from them and work backward.

| Phase | Weeks | Deliverables | Gate to pass before the next phase |
| --- | --- | --- | --- |
| 1. Camera path | 1 to 4 | Steps 0 and 1 below: DDR replay, resize, UDP packets over 1GbE, PL timestamps and 10G after; host receiver displays and checks frames against OpenCV | Within 1 LSB of OpenCV; 30 fps for 10 min with no loss; latency measured |
| 2. Patches, host library | 5 to 6 | Patchify, patch-change filter, mask packer; host library API; runtime control registers | Patch-change statistics on DROID; data reduction measured |
| 3. Radar chain | 7 to 10 | DDR replay, range and Doppler FFT, CFAR, angle; detections on the same packet path | Detections match the host baseline; latency measured |
| 4. PTP, fusion, control | 11 to 12 | PTP sync, early fusion of radar onto patches; per-frame control of regions and thresholds | Fused path runs end to end on replay |
| 5. Study and paper | 13 to 15 | Host moves to the EVO-X2 (Ryzen AI Max+ 395); offload map, sensors per host, contention; one closed-loop experiment; workshop draft; KR260 port if time allows | Draft ready for submission |

## Before starting

- [ ] Vivado license covers the ZU49DR (from 2026.1, RFSoC parts need a paid
      tier; the kit voucher covers one year; the University Program is the fallback).
- [ ] Board check on the ZCU216 (PYNQ image): Linux and PYNQ versions,
      `ethtool eth0` link speed, `iperf3` in both directions to the dev host,
      and that `import pynq` and `pynq.allocate` work.
- [ ] Pick the dev host for phases 1 to 3 (an existing desktop). Prefer a
      direct cable or a private subnet; the shared school switch is fine for
      throughput but not for latency numbers.
- [ ] Check which PL DDR4 configuration this ZCU216 carries.

## Phase 1: camera path (weeks 1 to 4)

The goal is one trusted route from sensor to host before any deeper processing.

**Hosts by phase.** Phases 1 to 3 use a plain desktop as the dev host: it only
has to run the receiver, display frames and hold the reference code. The Ryzen
AI Max+ 395 machine (GMKtec EVO-X2: 2.5GbE port, USB4, no PCIe slot) joins in
the final phase, where it runs the model and the offload study.

**Link by step.** Phase 1a sends from the ZCU216's Arm side over its 1GbE RJ45
(about 940 Mb/s usable at best). Phase 1b moves the data plane into the PL over
SFP28 (10G) once 1a is trusted. A 512x512 RGB stream at 30 fps is about 190 Mb/s;
raw 720p RGB at 30 fps is about 660 Mb/s. Both fit on 1GbE for a single camera.

**Software base.** The board runs the public PYNQ image. The step 0 sender is
Python on the Arm cores (numpy and sockets, buffers from `pynq.allocate`); move
it to C if measurement shows Python cannot keep the rate. The host receiver is
Python (numpy, OpenCV).

### Milestones

| Step | Path | Host shows | Pass criterion |
| --- | --- | --- | --- |
| 0. Link only | Recorded frames in DDR -> Arm sender -> UDP, no PL processing | Frames reassembled, displayed and saved; seq, loss, reorder counted | Zero lost or reordered packets over N frames at the target rate; frame bytes identical to the source |
| 1. Resize | DDR -> HLS reader -> resize -> DDR -> Arm sender -> UDP | 512x512 frames displayed | Within 1 LSB of OpenCV `INTER_LINEAR` on the same input, or the difference is explained |
| 2. Patches | Step 1 plus patchify and patch-change filter in the PL | Mask and changed patches pasted onto the last frame | Reconstructed frame matches the software filter's output; data reduction measured on DROID |

Step 0 comes first on purpose. It proves the link, the packet format and the
receiver before any HLS exists, so a failure in step 1 points at the kernel.

1. **Frame source.** Replay recorded frames (RADIal or DROID) from DDR,
   1280x720 at 30 fps. The ZCU216 has no camera connector; a live camera comes
   later (USB webcam on the Arm side for a demo, an FMC+ MIPI card, or the KR260).
2. **Processing.** Resize to 512x512 and normalize (Vitis Vision). Demosaic
   only if the data is raw Bayer.
3. **Time.** A 64-bit PL counter stamps every frame and packet. The host
   estimates the clock offset with a ping exchange. Full PTP sync comes in
   phase 4 with no change to the packet header. Packets sent from the Arm side
   (steps 0 and 1) carry a software timestamp, labelled as such in any result.
4. **Packets.** UDP with the 32-byte header from
   [design.md, Section 6.1](design.md#61-wire-format-data-plane-udp), message
   type `frame`.
5. **Host receiver.** Reassembles frames, displays them, compares with OpenCV,
   and logs latency and loss.

Patch-change detection waits for step 2: it is small once the path works, and
easier to debug on a path already trusted.

### Done when

- [ ] Resized frames match OpenCV `cv2.resize` (`INTER_LINEAR`) within 1 LSB
      per pixel, or the difference is explained.
- [ ] 30 fps sustained for 10 minutes with zero packet loss.
- [ ] Latency from capture to host measured, median and p99.
- [ ] Vivado resource and timing reports at the target clock.

### Suggested order of work

1. Host receiver and a packet generator on the host (loopback), plus the
   software resize and patch filter as the reference.
2. Step 0 on the board: Arm sender, recorded clip, receiver displays frames.
3. HLS resize kernel in C simulation against OpenCV (no hardware needed),
   then C synthesis reports.
4. Step 1 on the board: block design DDR replay -> resize -> DDR -> Arm sender.
5. Move the data plane into the PL (timestamp, packetizer, MAC) and run the
   10-minute soak test.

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
