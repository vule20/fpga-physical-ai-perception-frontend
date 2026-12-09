# Build plan

Five phases over about 15 part-time weeks (estimates, for a side project with
coding agents doing most of the HLS and host code). The camera path goes first:
it builds the whole route from sensor to host, and every later block reuses it.

Workshop deadlines for ISCA 2027 have not been checked yet. Set the end date
from them and work backward.

## Current progress

- **On the board:** DDR replay, resize, desktop UDP control and the PL
  capture counter have been verified on the ZCU216. The board README records
  the replay soak, OpenCV readback, timing reports and capture intervals.
  [Board results](../hw/bd/zcu216_dma_loopback/README.md)
- **Over wired 1GbE:** The Arm sender delivered 600 link-only frames
  byte-identical to the source, resized frames within 1 LSB of OpenCV, and
  18,000 of 18,000 resized frames in a 10-minute run at 30 fps with no loss.
  From the sender's software timestamp to the complete frame on the desktop
  took 22.47 ms median and 34.85 ms p99. This does not start at PL capture.
  Maximum sustained rate and live display under load are not measured.
  [Wired results](https://github.com/vule20/fpga-physical-ai-perception-frontend/pull/26) ·
  [Ethernet milestone](https://github.com/vule20/fpga-physical-ai-perception-frontend/issues/10)
- **Timestamp integration:** On shared wired 1GbE, the 30 fps DROID replay
  measured 32.79 ms median and 48.14 ms p99 from PL capture to complete
  frame on the desktop. The isolated-link run is open.
  [Board results](../hw/bd/zcu216_dma_loopback/README.md#wired-pl-capture-timestamps-on-the-campus-lan) ·
  [Timestamp milestone](https://github.com/vule20/fpga-physical-ai-perception-frontend/issues/32)
- **Phase 2 reference work:** The software patch filter and DROID reduction
  study have landed. The encoder sensitivity study keeps the mean rule at
  threshold 4 with a refresh every 30 frames; it is a proxy and does not show task accuracy. [DROID study](../models/results/patch_change.md) ·
  [Encoder study](../models/results/encoder_sensitivity.md)

## Phases

| Phase | Weeks | Deliverables | Gate to pass before the next phase |
| --- | --- | --- | --- |
| 1. Camera path | 1 to 4 | Steps 0 and 1 below: DDR replay, resize, UDP packets over 1GbE, PL timestamps and 10G after; host receiver displays and checks frames against OpenCV | Within 1 LSB of OpenCV; 30 fps for 10 min with no loss; latency measured |
| 2. Patches, host library | 5 to 6 | Patchify, patch-change filter, mask packer; host library API; runtime control registers | Patch-change statistics on DROID; data reduction measured |
| 3. Radar chain | 7 to 10 | DDR replay, range and Doppler FFT, CFAR, angle; detections on the same packet path | Detections match the host baseline; latency measured |
| 4. PTP, fusion, control | 11 to 12 | PTP sync, early fusion of radar onto patches; per-frame control of regions and thresholds | Fused path runs end to end on replay |
| 5. Study and paper | 13 to 15 | Host moves to the EVO-X2 (Ryzen AI Max+ 395); offload map, sensors per host, contention; one closed-loop experiment; workshop draft; KR260 port if time allows | Draft ready for submission |

## Board and link prerequisites

- [x] Build the replay and resize overlays for the ZU49DR with Vivado 2025.2.
- [ ] Record the wired board and desktop link baseline: Linux and PYNQ versions,
      `ethtool eth0` link speed, `iperf3` in both directions to the dev host,
      and the connection used. Use a direct cable or private subnet for latency.
      Versions, link speed and `iperf3` are recorded in
      [PR #26](https://github.com/vule20/fpga-physical-ai-perception-frontend/pull/26).
      The connection was wired through a switch, so it does not yet meet the
      direct cable or private subnet condition for latency.
- [ ] Confirm the PL DDR4 configuration before the radar work. Camera replay
      uses PS DDR4 through PYNQ.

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

Use step 0 to validate the wired link and receiver independently of the resize
overlay, then repeat the link checks with resize in the path.

1. **Frame source.** Replay recorded frames (RADIal or DROID) from DDR,
   1280x720 at 30 fps. The ZCU216 has no camera connector; a live camera comes
   later (USB webcam on the Arm side for a demo, an FMC+ MIPI card, or the KR260).
2. **Processing.** The HLS kernel resizes RGB8 to 512x512.
   [Resize kernel and OpenCV checks](../hw/hls/resize/README.md)
3. **Time.** The 64-bit PL counter records each replayed frame's capture time.
   The Arm sender carries it in the packet header, with the emit time on the
   same time base, and the host estimates the offset by ping exchange.
   Full PTP sync comes in Phase 4 with the same packet header.
4. **Packets.** UDP with the 32-byte header from
   [design.md, Section 6.1](design.md#61-wire-format-data-plane-udp), message
   type `frame`.
5. **Host receiver.** Reassembles frames, displays them, compares with OpenCV,
   and logs latency and loss.

Patch-change detection waits for step 2: it is small once the path works, and
easier to debug on a path already trusted.

### Done when

- [x] Board DDR readback matches OpenCV `cv2.resize` (`INTER_LINEAR`) within
      1 LSB per channel sample.
- [x] Resized frames received over wired 1GbE match the same OpenCV tolerance,
      or the difference is explained.
- [x] 30 fps sustained over wired 1GbE for 10 minutes with zero packet loss.
- [ ] Latency from capture to host measured, median and p99.
- [x] Vivado resource and timing reports for the controlled replay overlay at
      the target clocks.

### Remaining bring-up

1. Connect board and desktop by direct cable or private subnet for latency.
2. Record the maximum sustained rate and its limit, and check the live display
   under load.
3. On the board, measure host clock offset and drift and report
   capture-to-host latency.
4. After the 1GbE path is validated, move the packetizer and MAC into the PL
   for the 10GbE path.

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
