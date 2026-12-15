# Sensor-to-Tensor Front-End: Architecture and Design Spec

This spec describes the target architecture and the interfaces in use. The
[build plan](build-plan.md#current-progress) tracks implementation and validation.

All estimates come from datasheet resources plus the assumptions stated in
[`models/frontend_estimates.py`](../models/frontend_estimates.py). Vivado
reports replace them as each phase is built.

## 1. Summary

The FPGA owns everything before sensor data becomes a tensor. The whole model
runs on the host's NPU or GPU. A radar chain, a camera chain with
patch-change detection, a PTP time base and early fusion run in the ZCU216's
programmable logic (PL). Fused, time-stamped tokens go out over Ethernet to any
host. Early bring-up uses a desktop, and the Ryzen AI Max+ 395 is the target
for the model and offload study.

Headline estimates (Section 7):

- **Reduction:** one radar (RADIal-size) plus two 720p cameras drop from
  ~1,663 Mb/s raw to ~115 Mb/s, about 14.5x.
- **Sensor suites per link:** a 10GbE link carries ~5 suites raw, or ~79 reduced.
- **Radar latency:** ~2.1 ms from the last chirp to detections in the PL. The
  CPU baseline measured 42.6 ms median on 2 vCPUs.
- **Fabric use:** about 320 DSP slices for radar plus two cameras, ~7.5% of the
  ZU49DR. It still fits a K26 (~26%).

The research contribution is an offload map: when an FPGA front-end over
Ethernet pays off for a heterogeneous host, measured on real recorded data. The
product seed is an open, vendor-neutral front-end with a software control plane.

## 2. The case

The FPGA should not compete with the NPU on model compute. As a rough peak,
4,272 DSP slices x 2 int8 MACs x ~400 MHz is ~3.4 TMAC/s, against ~25 TMAC/s
for the 50 TOPS NPU. The FPGA wins where data starts at the sensor, raw rates
far exceed useful rates, and timing must be fixed.

What it saves depends on the link:

- **Links in real systems are limited or shared.** Cars carry sensors over
  automotive Ethernet into one central computer. Factories share networks.
  Spacecraft have tight power and downlink budgets.
- **On a slow link, the front-end wins outright.** On 1GbE, a raw RADIal cube
  takes ~75 ms to send; detections take ~0.15 ms.
- **On a fast dedicated link, raw latency alone does not justify it.** The
  earlier model ([`models/breakeven_model.py`](../models/breakeven_model.py))
  put the host GPU at ~1.1 ms on 10GbE versus ~4.7 ms for the FPGA path. There
  the case rests on sensors per host, host CPU freed from ingest, and shared
  timestamps across sensors.

Where the business fits (judgment, not market research; validate with 5 to 10
customer interviews before any business decision):

| Market | Who does the job today | Fit for an FPGA front-end |
| --- | --- | --- |
| Test and measurement, sensor HIL | Sensor simulators, replay rigs | Strong: the RFSoC is the product, run in reverse to inject recorded radar and camera data |
| Industrial and robotics | Industrial PCs, GPUs | Multi-sensor time sync and fusion boxes |
| Space | FPGAs already common on board | Real fit; export controls and long qualification cycles |
| Defense and RF | FPGA and RFSoC heavy | Strong fit; slow sales, restricted access |
| Cars | Dedicated radar chips in production | Prototyping, low-volume sensors and test equipment, not mass production |

What is not new: FPGA radar DSP chains and sensor-to-Ethernet bridges
([NVIDIA Holoscan Sensor Bridge](https://docs.nvidia.com/holoscan/sensor-bridge/latest/introduction.html))
exist. What is new: a vendor-neutral front-end feeding NPU hosts, fused radar
and camera tokens, and a measured offload map.

**Longer-term direction: closed-loop sensing.** Today data flows up only. The
larger version lets the host model steer the front-end every frame: camera
regions to keep at full resolution, per-region change thresholds, radar
range/Doppler windows, and on the RFSoC even the transmitted waveform. The
control plane (Section 6) is designed for per-frame updates from the start so
this needs no redesign. Cognitive radar is an existing field; the new part is a
learned model on an NPU host closing the loop over Ethernet.

## 3. Hardware platforms

The ZCU216 is the development board. The KR260 is the low-cost port target.
Development and early phases use a plain desktop as the host. The Ryzen AI
Max+ 395 (GMKtec EVO-X2) is the target host in the final phase.

| Spec | ZCU216 (XCZU49DR) | KR260 (XCK26) | Ryzen AI Max+ 395 host |
| --- | --- | --- | --- |
| Logic | ~930K system logic cells | 256K system logic cells | 16 Zen 5 cores, 32 threads |
| DSP / compute | 4,272 DSP slices | 1,248 DSP slices | 50 TOPS XDNA 2 NPU; Radeon 8060S, 40 CUs |
| On-chip memory | 38.0 Mb BRAM + 22.5 Mb URAM (~7.6 MB) | 144 BRAM + 64 URAM blocks (~2.9 MB) | 80 MB cache |
| External memory | PL DDR4, 64-bit (~21.3 GB/s peak at 2,666 MT/s); PS DDR4 4 GB | 4 GB 64-bit DDR4 | 256-bit LPDDR5X-8000, ~256 GB/s, shared by CPU, GPU and NPU |
| Sensor I/O | 16 RF-ADCs (14-bit, 2.5 GSPS), 16 RF-DACs (14-bit, 9.85 GSPS) | SLVS-EC camera input, 4x USB 3.0, Pmod | - |
| Network | 4x SFP28 (2x2 cages) | 4x 1GbE RJ45 (2 TSN), 1x SFP+ 10G | 16 PCIe 4.0 lanes, USB4; NIC depends on the machine |
| Price | $16,995 list | $349 launch MSRP | - |

Notes:

- PL DDR4 size differs between sources (4 GB at 2,666 MT/s vs 8 GB). Check the
  board in hand; bandwidth, not size, matters here.
- The EVO-X2 has one 2.5GbE port and USB4 (2x 40 Gbps) but no PCIe slot, so
  10GbE would come from a USB4 adapter (compatibility unchecked) and 25GbE is
  out of reach on that machine. The ZCU216's RJ45 is 1GbE on the Arm side; its
  10G and 25G ports are the PL SFP28 cages.

## 4. System architecture

```mermaid
flowchart LR
  subgraph IN[Sensors]
    RADC[Radar ADC<br/>RF-ADC or DDR replay]
    CAM[Camera<br/>frames or DDR replay]
  end
  subgraph PL[ZCU216 programmable logic]
    RC[Radar chain<br/>range + Doppler FFT,<br/>CFAR, angle FFT]
    CC[Camera chain<br/>resize, patchify,<br/>patch-change filter]
    FU[Early fusion<br/>radar points onto patches]
    SH[Shaper + 10/25G MAC<br/>UDP, priority, rate limit]
    TB[PTP time base<br/>64-bit timestamps]
  end
  ARM[Arm cores<br/>control plane over UDP]
  subgraph HOST[Ryzen AI host]
    LIB[Host library<br/>UDP ring buffers]
    MOD[NPU / GPU model]
  end
  RADC --> RC --> FU
  CAM --> CC --> FU
  FU --> SH --> LIB --> MOD
  TB -.-> RC
  TB -.-> CC
  TB -.-> SH
  ARM -.-> PL
  LIB <-.-> ARM
```

Sensor data never reaches the host raw. The data plane is all PL, so its
latency does not depend on Linux. The control plane is slow and rare (a
register write per setting change), so it lives on the Arm cores. Replay from
PL DDR4 stands in for live sensors at every step.

## 5. Block design

Six blocks, each an AXI-Stream IP with AXI-Lite control registers, so any block
can be dropped into another SoC design.

Implementation approach: Vitis HLS by default, reusing AMD libraries and IP
where they fit; small RTL only where cycle-exact behavior matters.

| Block | Implementation |
| --- | --- |
| Resize, demosaic | HLS, Vitis Vision library |
| Patch change, packer, CFAR, fusion | HLS (project code) |
| Range / Doppler / angle FFT | Vivado FFT IP or Vitis DSP SSR FFT (check maintenance status of the installed version first) |
| Ethernet MAC / UDP | AMD 10G/25G Ethernet IP or verilog-ethernet (MIT); check AMD IP licensing |
| Timestamp counter, PTP hooks | Small RTL |
| Integration | Vivado block design, rebuilt from Tcl |

### 5.1 Radar chain

Dataset parameters follow RADIal: 512 samples per chirp, 256 chirps per frame,
16 Rx channels, 5 frames/s.

1. **Range FFT** (512-point, per chirp and Rx), streaming as samples arrive.
   Vitis DSP Library SSR FFT, 4 engines.
2. **Corner turn** to PL DDR4. The full cube is 8.4 MB in cint16, more than the
   ZU49DR's ~7.6 MB on chip. Half the range bins (4.2 MB) would fit if
   RADIal's samples are real-valued or the range is cropped (open question).
3. **Doppler FFT** (256-point, per range bin and Rx), 8 engines, reading from DDR.
4. **Non-coherent integration:** sum of |x|^2 across the 16 Rx channels.
5. **2D CA-CFAR** with running window sums, one cell per clock.
6. **Angle FFT** (64-point, zero-padded), only on CFAR detections, capped at
   1,024 per frame.
7. **Output:** a detection list (16 B each), plus the range-Doppler map as an
   optional debug stream.

### 5.2 Camera chain

1. **Demosaic** if the input is Bayer (Vitis Vision).
2. **Resize** to the model input, 512x512 (Vitis Vision, bilinear).
3. **Patchify** into 16x16 tiles (1,024 patches), in the layout the host kernel
   expects. 16 matches SmolVLA's encoder config.
4. **Patch-change filter:** per patch p with P x P pixels and C channels,

   D_p = (1 / (P^2 C)) * sum over pixels in p of |I_t - I_ref|,
   m_p = [D_p > theta]

5. **Packer:** changed patches, their indices and a 1,024-bit mask.

The reference is the last value *sent* for each patch, not the previous frame.
Otherwise slow drift never crosses the threshold and the host's copy goes
stale. A periodic full-frame refresh bounds the error.

Between the patch-change filter and packer, the filter emits one AXI4-Stream
decision byte per patch, with TLAST on the final decision in the frame. A
separate 64-bit AXI4-Stream carries the RGB8 bytes for selected patches, with
TLAST on the final beat of each patch. The two streams follow the same patch
order and can be consumed one decision and any payload at a time.

### 5.3 Time base

Every sample, chirp, frame and packet carries a 64-bit timestamp from one PL
counter. Phase 1 uses a free-running counter with the host estimating the
offset by ping exchange. Phase 4 locks the counter to a PTP grandmaster through
the MAC's IEEE 1588 support (hardware timestamp support in the chosen MAC IP
still to be confirmed). The packet header does not change between the two.

### 5.4 Fusion

Each radar detection is projected into the camera image with a fixed 3x4
calibration matrix (12 MACs and one divide per point) and attached to the patch
it lands in. Patches then carry range and radial velocity; patches with no
detection carry none. A timestamp-matching window pairs the latest radar frame
with each camera frame and records the age gap.

### 5.5 Shaper and packetizer

UDP over 10/25G (1GbE for debug). Per-stream priority and a token-bucket rate
limit turn bursts into a smooth flow. Messages over 1,500 B use jumbo frames
when the host allows it.

### 5.6 Control plane

Linux on the Arm Cortex-A53 cores exposes each block's registers through a small
UDP control protocol. The host library changes thresholds, rates, crop windows
and which outputs are on at runtime, without rebuilding the bitstream. Updates
must be cheap enough to issue every frame (closed-loop sensing).

## 6. Interfaces and specs

A host needs no vendor driver: plain UDP sockets work; AF_XDP comes later.

### 6.1 Wire format (data plane, UDP)

Packet format version 1. Every datagram is a 32-byte little-endian header
followed by one fragment of a message. The default port is 50010.

| Offset | Bytes | Field | Meaning |
| --- | --- | --- | --- |
| 0 | 2 | `magic` | ASCII `FD` |
| 2 | 1 | `version` | `1` |
| 3 | 1 | `msg_type` | 1 detections, 2 patch_set, 3 frame, 4 rd_map, 5 raw, 6 event, 7 heartbeat |
| 4 | 2 | `stream_id` | Sensor and output; `1` is the first camera frame stream |
| 6 | 4 | `seq` | Per-stream message number, wraps at 2^32 |
| 10 | 8 | `t_capture` | Time of the first sample or pixel, ns on the sender's clock |
| 18 | 8 | `t_emit` | Time this packet left the sender, ns on the same clock |
| 26 | 2 | `frag_idx` | Fragment number, from 0 |
| 28 | 2 | `frag_count` | Fragments in the message, 1 to 65535 |
| 30 | 2 | `payload_len` | Bytes after the header, at least 1 |

All fragments of a message share `seq`, `msg_type`, `t_capture` and
`frag_count`; the message is their payloads in `frag_idx` order. The default
payload is 1440 bytes, which fits a 1500-byte MTU. A receiver detects lost
packets from missing `frag_idx` values and lost messages from gaps in `seq`.

The host packet generator stamps both times with its software clock. The ZCU216
replay server stamps both on the PL counter's time base
([frame timestamp registers](#frame-timestamp-registers)): `t_capture` is the
PL latch of the frame's first beat, and `t_emit` is the Arm's monotonic clock
shifted onto the counter by one register read per frame. The host relates the
counter to its own clock through the [time block](#time-block).

Payload types:

- **frame:** a full resized frame (phase 1), 512x512x3 uint8, row-major.
- **detections:** N x 16 B: range (u16), Doppler (i16), angle (i16), power
  (u16), patch index (u16), flags, reserved.
- **patch_set:** a 128-byte mask followed by a record for each selected patch
  in ascending row-major patch index order. Patch index `i` maps to bit
  `i % 8` of mask byte `i / 8`, with bit 0 least significant. Each record
  contains the little-endian index (u16) followed by 768 B of row-major RGB8
  (16x16x3). Records are packed without padding. A frame with no selected
  patches carries the 128-byte zero mask.
- **rd_map:** a 512x256 uint16 magnitude map (debug).
- **event:** a short typed record, such as a large scene change or a stream fault.

### 6.2 Control plane (UDP to the Arm cores)

Request/response register reads and writes, keyed by block and register. A
version register in each block lets the host library check compatibility.

| Block | Key registers |
| --- | --- |
| radar | enable, n_samples, n_chirps, cfar_guard, cfar_train, cfar_scale, max_detections, output_mask |
| camera | enable, in_w, in_h, out_side, patch_side, change_threshold, full_refresh_period |
| time | ptp_mode, time_hi, time_lo, offset_ns |
| fusion | calib_matrix[12], pairing_window_us, enable |
| shaper | per-stream priority, rate_limit_mbps, burst_bytes, dst_ip, dst_port |

#### Standalone camera patch-change filter registers

Offsets below are local to the filter's HLS AXI-Lite control bundle. Program
the configuration between frame invocations.

| Offset | Register | Description |
| --- | --- | --- |
| `0x00`–`0x0c` | HLS control and interrupts | Standard start, done, idle, ready, auto-restart, and interrupt registers |
| `0x10` | `change_threshold` | Bits 7:0, integer mean absolute difference in RGB8 LSB. Selection requires a strictly greater difference. |
| `0x18` | `full_refresh_period` | Bits 31:0, frame interval since the last full refresh. Zero disables periodic refresh. The first frame after reset is sent in full. |

#### Camera replay registers on ZCU216

The controlled replay overlay exposes `replay_regs`, a 32-bit little-endian
AXI-Lite page backed by PL BRAM. The Arm-side PYNQ driver initializes the page,
configures routing, schedules frame transfers, and publishes status. The page
needs the driver running to act on a command. Offsets are relative to the
`replay_regs` base address in the overlay handoff.

| Offset | Register | Access through driver | Meaning |
| --- | --- | --- | --- |
| `0x00` | `version` | Read | `1` for this register layout, initialized by the driver |
| `0x04` | `run` | Read/write | `1` requests start, `0` requests stop after any in-flight frame |
| `0x08` | `mode` | Read/write while idle | Bit 0 wraps the source. Bit 1 bypasses resize. Both settings take effect on start. |
| `0x0c` | `frame_count` | Read/write while idle | Maximum frames in the next run. With loop disabled, replay can end sooner at source exhaustion. |
| `0x10` | `rate_fps` | Read/write while idle | Requested whole frames per second, default `30`. The rate is latched on start. |
| `0x14` | `status` | Read | `0` idle, `1` active, `2` fault |
| `0x18` | `frames_in` | Read | Frames submitted to DMA in the current or most recent run |
| `0x1c` | `frames_out` | Read | Frames returned with the expected DMA byte count |
| `0x20` | `errors` | Read | Replay faults in the current or most recent run |

The driver applies configuration and starts a run together. It resets the
counters on start and commits the AXI-Stream route only when idle. The bypass
path returns 1280×720 RGB8 directly from DMA. The resize path returns 512×512
RGB8. A transfer fault stops the run and requires reloading the overlay before
restart. The access column describes the driver interface. Raw MMIO writes
that bypass the driver do not enforce the command or access semantics.

#### Frame timestamp registers

The [frame timestamp block](../hw/rtl/timestamp/README.md) is a read-only
AXI-Lite page, `frame_time` in the controlled replay overlay's handoff (4 KB).
It sits between the DMA read channel and the route switch, so resized and
bypassed frames are both stamped. Writes are accepted and ignored. Time is in
nanoseconds at the nominal 100 MHz PL clock.

| Offset | Register | Meaning |
| --- | --- | --- |
| `0x00` | `version` | `1` |
| `0x08` | `time_lo` | Counter now, low word; reading it stores `time_hi` |
| `0x0c` | `time_hi` | High word stored by the last `time_lo` read |
| `0x10` | `capture_lo` | Time of the latest frame's first beat; reading it stores `capture_hi` |
| `0x14` | `capture_hi` | High word stored by the last `capture_lo` read |
| `0x18` | `frame_count` | Frames whose first beat was accepted since reset, wraps |

Other offsets read 0.

#### Standalone ZCU216 RF-DAC tone controls

The [RF-DAC bench overlay](../hw/bd/zcu216_rfdc_tone/README.md) uses the
`tone_gpio` AXI GPIO instance in the PYNQ hardware handoff. Both registers
use bit 0. The DAC source starts muted and sends zeros when disabled.

| Offset | Access | Meaning |
| --- | --- | --- |
| `0x00` | Write | Request tone generation with `1` or mute with `0` |
| `0x08` | Read | Source has applied the request to its AXI4-Stream output |

The DMA variant also uses bit 1 at `0x08`. It latches after a full waveform
period is accepted by the DAC AXI4-Stream interface and clears on mute.
The AXI CDMA master sees a 4 KiB waveform BRAM window at `0xA1000000`. The
player repeats the first 4,000 bytes as 2,000 signed little-endian 16-bit
samples. Upload and verify that region while playback is muted.

The RF test variant uses `capture_gpio` for a single ADC226 capture. Write
bit 0 at `0x00` to arm, then poll bit 0 at `0x08` for completion. Clear arm
to rearm. The CDMA master sees the finished snapshot at `0xA1002000` as
2,048 signed little-endian 16-bit samples. It may read the buffer after
completion while arm remains asserted.

#### Control protocol, version 1

The board server listens on UDP port 50009. All fields are little-endian. A
datagram is a 12-byte header followed by `count` 8-byte records.

| Header offset | Bytes | Field | Meaning |
| --- | --- | --- | --- |
| 0 | 2 | `magic` | ASCII `FE` |
| 2 | 1 | `version` | Protocol version, `1` |
| 3 | 1 | `opcode` | `1` read, `2` write. A reply sets bit 7 (`0x81`, `0x82`). |
| 4 | 4 | `request_id` | Chosen by the host, echoed in the reply |
| 8 | 1 | `block` | `1` camera replay, `2` time |
| 9 | 1 | `status` | `0` in a request; result code in a reply |
| 10 | 2 | `count` | Number of records, 1 to 16 |

| Record offset | Bytes | Field | Meaning |
| --- | --- | --- | --- |
| 0 | 2 | `register` | Register offset from the table above |
| 2 | 2 | reserved | `0` |
| 4 | 4 | `value` | Value to write; `0` in a read request |

##### Time block

Block `2` is a read-only view of the frame timestamp page, with the same offsets
for `version` (`0x00`), `time_lo` (`0x08`) and `time_hi` (`0x0c`). The server
reads the requested registers as `version`, `time_lo`, `time_hi` in that order,
so one request for `time_lo` and `time_hi` returns a consistent 64-bit time.
Writes return the read-only error. A server without the timestamp page returns
the unknown-block error.

A successful reply has `status` 0 and one record per requested register, in
request order, with the value read after the operation. An error reply has
`count` 0 and applies nothing, except that codes 8 and 9 can follow a failed
start that left the replay in fault. The server ignores datagrams shorter than
a header, with a different magic, or with the reply bit set.

| Status | Meaning |
| --- | --- |
| 0 | OK |
| 1 | Bad request: length, `count`, opcode, reserved or `status` field, repeated register, or `run`=0 combined with other writes |
| 2 | Unsupported protocol version |
| 3 | Unknown block |
| 4 | Unknown register |
| 5 | Write to a read-only register |
| 6 | Value out of range, or start with `frame_count` 0 |
| 7 | Busy: settings and start are rejected while active |
| 8 | Fault: settings and start are rejected until the overlay is reloaded |
| 9 | Server error |

Writable registers are `run`, `mode` (0 to 3), `frame_count` and `rate_fps`
(both at least 1). The records of one write are applied together:

- `run`=1 starts a run, using the settings in the same datagram and the stored
  value of each setting that is absent. Send all of them to start a run in one
  step.
- `run`=0, alone, stops after any in-flight frame. It succeeds in any state.
- Settings without `run` are stored for the next start.

A host that gets no reply resends the identical datagram. The server keeps its
last 64 replies, keyed by source address, port and `request_id`, and answers a
repeat from that cache without applying it again. Counters are independent
reads of one moment between frames: the server does not answer while a frame is
in flight, so a reply can take as long as one transfer.

The protocol has no authentication or encryption. Run the server only on a
trusted lab network. It binds to loopback unless an address is given.

### 6.3 Host library API (C, with Python bindings)

```
fe = fe_open("192.168.10.2")
fe_set(fe, "camera.change_threshold", 8)
stream = fe_subscribe(fe, "cam0/patches", ring_bytes=64 << 20)
msg = fe_next(stream, timeout_ms=10)   # header + payload view in a ring buffer
age_us = fe_now(fe) - msg.t_capture
```

Ring buffers live in host memory the GPU and NPU can read. Whether that works
without a copy on the Ryzen's shared LPDDR5X is a measurement item, not an
assumption.

## 7. Resource, throughput and latency estimates

Assumptions: PL clock 300 MHz; ~20 DSP per streaming 16-bit FFT engine;
corner-turn traffic at 50% of DDR4 peak; UDP payload efficiency 90%.
Source: [`models/frontend_estimates.py`](../models/frontend_estimates.py),
output in [`models/results/frontend_estimates.json`](../models/results/frontend_estimates.json).

| Item | Estimate | Basis |
| --- | --- | --- |
| Radar compute | 18.0 M complex mults per frame, 90 M/s at 5 fps | Range + Doppler FFTs, angle FFT on 1,024 detections |
| Radar cube | 8.4 MB per frame, to PL DDR4 | 512 x 256 x 16 x cint16; on-chip is ~7.6 MB |
| Radar DDR traffic | ~84 MB/s | Write + read once per frame; ~0.4% of peak |
| Doppler stage | 0.87 ms | 8,192 FFTs of 256 points over 8 engines |
| Corner turn | 1.57 ms, overlapped with Doppler | 16.8 MB at ~10.7 GB/s effective |
| CFAR | 0.44 ms | 131K cells at one per clock |
| Radar, last chirp to detections | ~2.1 ms | max(Doppler, corner turn) + CFAR + 0.1 ms packing |
| Radar DSP | ~272 (6.4% of ZU49DR, 22% of K26) | 12 FFT engines + 32 for integration, CFAR, angle |
| Camera pipe load | 9.2% of one pixel-per-clock pipe | 1280x720 at 30 fps |
| Camera compute | 3.15 M MACs resize + 0.79 M ops change filter per frame | 512x512x3 output |
| Camera reference frames | 768 KB each; 3 fit in URAM on either board | More cameras keep references in DDR |
| Camera DSP | ~48 for two cameras | Resize + normalize, ~24 per camera |

Check first in synthesis:

- **DSP per FFT engine** (the 20-per-engine figure is a guess).
- **DDR efficiency on transposed reads.** If well below 50%, tile the cube in
  DDR so each read is a burst.
- **Timing at 300 MHz on the K26.** At 250 MHz the Doppler stage takes ~1.05 ms.

## 8. Link and offload analysis

Transfer time per frame at 90% UDP payload efficiency:

| Output | Bytes | 1GbE (ms) | 10GbE (ms) | 25GbE (ms) |
| --- | --- | --- | --- | --- |
| Raw radar cube | 8,388,608 | 74.6 | 7.46 | 2.98 |
| Raw 720p RGB frame | 2,764,800 | 24.6 | 2.46 | 0.98 |
| Resized 512x512 | 786,432 | 6.99 | 0.70 | 0.28 |
| Range-Doppler map | 262,144 | 2.33 | 0.23 | 0.09 |
| Changed patches, 30% | 237,132 | 2.11 | 0.21 | 0.08 |
| Changed patches, 10% | 78,872 | 0.70 | 0.07 | 0.03 |
| Radar detections | 16,384 | 0.15 | 0.015 | 0.006 |

The two "changed patches" rows are estimates with assumed fractions and a 4-byte
header per patch; section 6.1 specifies 2 bytes. A host model run on DROID video
([results](../models/results/patch_change.md), 16x16 patches, no refresh, about
15 Hz frames, not hardware) measured these mean sizes per frame:

| Threshold | External camera | Wrist camera |
| ---: | --- | --- |
| 2 | 169,856 B (21.3% of patches) | 417,536 B (52.8%) |
| 4 | 90,029 B (11.2% of patches) | 292,004 B (36.9%) |
| 8 | 51,311 B (6.2% of patches) | 171,130 B (21.5%) |

With one radar plus two cameras per suite, raw data allows ~0.5 suites per 1GbE
link and ~5 per 10GbE; reduced data allows ~8 and ~79.

A stage S belongs on the FPGA only if it passes the offload test. When S's
input starts at the FPGA:

    T_fpga(S) + t_link(out_S) < T_host(S) + t_link(in_S)

When the input already sits on the host (L_0 = fixed cost per message,
unmeasured, likely tens of microseconds with sockets):

    T_fpga(S) + t_link(in_S) + t_link(out_S) + 2 L_0 < T_host(S)

The latency test misses contention. The Ryzen's CPU, GPU and NPU share one
256 GB/s memory system, so this is measured, not assumed:

    G_contention = T_host(model | S on host) - T_host(model alone)

Every block in Section 5 passes the first test by construction: its input is at
the sensor and its output is smaller. Compute offload of model layers mostly
fails the second test; the NPU has about 7x the FPGA's peak MAC rate before
link costs.

## 9. Evaluation plan

Every result comes from recorded real data replayed through the ZCU216 and
compared against the same pipeline on the host.

Data: RADIal (raw radar ADC + camera, labeled), replayed from PL DDR4 or via a
DAC-to-ADC loopback; DROID episodes for patch-change statistics. Check each
dataset's license before redistributing any part of it.

| Baseline | Where it runs |
| --- | --- |
| Raw streams to host CPU (NumPy/SciPy, then C++) | Ryzen CPU |
| Raw streams to host GPU (ROCm FFTs) | Radeon 8060S |
| Front-end on the ZCU216's Arm cores only | Cortex-A53 |
| This design (PL) | ZCU216, later KR260 |

Metrics:

- Latency from capture to tensor on the host, median and p99.
- Link load and loss under 1, 2 and 4 simulated sensor suites.
- Host CPU time spent on ingest per suite.
- Contention: model latency on the NPU with and without host-side preprocessing.
- Zero-copy: can received buffers reach the GPU and NPU without a copy?
- Task quality: radar detection recall against RADIal labels.
- Power, from the board's power monitors.

Workshop paper figures:

1. Offload map: predicted and measured gain per stage across link speeds.
2. Sensor suites per host against reduction level, with the knee where the
   bottleneck moves from link to host compute.
3. Latency breakdown from capture to tensor, FPGA path vs host path, at 1GbE
   and 10GbE.
4. Patch-change fraction against threshold on DROID and RADIal camera data.
5. One closed-loop experiment: the model picks regions or radar windows;
   data reduction and detection quality against the fixed pipeline.

## 10. Build plan

See [build-plan.md](build-plan.md).

## 11. Risks and open questions

| Risk | Effect | Fallback |
| --- | --- | --- |
| Gain is small on 10/25GbE | Weak headline for fast links | Lead with sensors per host, host CPU freed, contention and limited links |
| Corner turn slow on strided DDR reads | Radar latency well above 2.1 ms | Tile the cube in DDR; or crop range and keep half the cube on chip |
| Vivado licensing for RFSoC | ZU49DR needs a paid tier from 2026.1; kit vouchers cover one year | University Program; develop on the KR260 (free tier) where possible |
| No 25GbE NIC on the host | Link capped at 10GbE or lower | Measure at 10GbE; the 1GbE case is the stronger argument anyway |
| No PTP hardware timestamps in the chosen MAC IP | Weaker time alignment | Free-running counter, aligned to the host once per second |
| Market assumptions are wrong | Product seed has no buyer | Customer interviews before any business decision |

Open questions:

- Are RADIal's ADC samples real or complex? Decides whether half the cube fits on chip.
- SmolVLA's encoder uses 16x16 patches at 512x512 and pads to keep the aspect
  ratio ([source](../models/results/patch_change.md#encoder-patch-size)). Should
  the resize pad instead of stretch?
- Which NIC can the Ryzen machine take: a PCIe slot, or USB4 only?
- Does the AMD 10G/25G Ethernet subsystem IP provide 1588 hardware timestamps
  in the configuration used here?
- Which PL DDR4 configuration does this ZCU216 carry?

## 12. Sources

- [AMD ZCU216 evaluation kit](https://www.amd.com/en/products/adaptive-socs-and-fpgas/evaluation-boards/zcu216.html)
- [ZCU216 kit features (reseller listing)](https://makerselectronics.com/product/zynq-ultrascale-rfsoc-zcu216-evaluation-kit)
- [XCZU49DR summary](https://pcbsync.com/?p=30833)
- [KR260 product page](https://www.amd.com/en/products/system-on-modules/kria/k26/kr260-robotics-starter-kit.html)
  and [product brief](https://www.avnet.com/opasdata/d120001/medias/docus/205/kr260-product-brief.pdf)
- [KR260 hands-on review ($349 MSRP)](https://amp.hothardware.com/reviews/amd-xilinx-kr260-robotics-starter-kit-hands-on?page=1)
- [Ryzen AI Max+ 395 product page](https://www.amd.com/en/products/processors/laptop/ryzen/ai-300-series/amd-ryzen-ai-max-plus-395.html)
- [Strix Halo overview (256 GB/s)](https://wccftech.com/amd-ryzen-ai-max-strix-halo-ultimate-ai-pc-apus-16-zen-5-40-rdna-3-5-cores-256-gbps-bandwidth-120w/)
- [NVIDIA Holoscan Sensor Bridge](https://docs.nvidia.com/holoscan/sensor-bridge/latest/introduction.html)
