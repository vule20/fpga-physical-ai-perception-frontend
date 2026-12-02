"""Analytical sensor-to-perception model for near-sensor FPGA offload.

Every parameter carries a tag:
  M = measured in this workspace (cpu_bench.json)
  V = vendor-reported, L = literature, A = assumption (sensitivity-swept)
All latencies are measured from the END of the observation window
(last chirp / last exposure line), so acquisition time is common to all
configurations and reported separately.
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))

GB = 1e9
MiB = 2**20

# ---------------- workloads ----------------
WORKLOADS = {
    # RADIal-like HD radar: 512 samples x 256 chirps x 16 Rx, cint16 (A: shape inferred from 512x256 RD over 16 Rx), 5 fps (L)
    "radar_radial": dict(raw_B=512 * 256 * 16 * 4, fps=5, samples=512 * 256 * 16, chirps=256, t_chirp_us=40),
    # 4D imaging radar, 12Tx x 16Rx TDM cascade, 256 samples x 64 loops x 192 virt ch, 20 fps (A, illustrative)
    "radar_cascade": dict(raw_B=256 * 64 * 192 * 4, fps=20, samples=256 * 64 * 192, chirps=64 * 12, t_chirp_us=30),
}
for w in WORKLOADS.values():
    w["raw_Gbps"] = w["raw_B"] * 8 * w["fps"] / GB
    w["window_ms"] = w["chirps"] * w["t_chirp_us"] / 1e3  # A

# processing-boundary outputs for radar_radial (bytes/frame)
BOUNDARIES = {
    "raw ADC (cint16)": 512 * 256 * 16 * 4,
    "range-FFT cube (cint16)": 512 * 256 * 16 * 4,
    "RD cube, all Rx (cfloat32, FFT-RadNet input)": 512 * 256 * 16 * 8,
    "RD cube, all Rx (cfp16)": 512 * 256 * 16 * 4,
    "RD power map, Rx-summed (fp16)": 512 * 256 * 2,
    "RA map 512x896 (fp32)": 512 * 896 * 4,
    "CFAR+AoA point list (<=2k pts x 16 B)": 2000 * 16,
}

# ---------------- links ----------------
def link_eff(mtu):
    payload = mtu - 28  # IPv4 + UDP headers
    wire = mtu + 38     # Ethernet hdr+FCS+preamble+IFG
    return payload / wire

LINKS = {"1GbE": 1, "10GbE": 10, "25GbE": 25}

def t_link_ms(nbytes, gbps, mtu=9000):
    return nbytes * 8 / (gbps * GB * link_eff(mtu)) * 1e3

# ---------------- compute ----------------
CPU_MEAS_MS = json.load(open(os.path.join(HERE, "results", "cpu_bench.json")))["workers=-1"]["total"]["median_ms"]  # M (2 vCPU, numpy)
P = dict(
    cpu_opt_ms=4.0,          # A: tuned FFTW/MKL, 8+ cores, fused passes (~10x numpy on 2 vCPU)
    gpu_opt_ms=1.0,          # A: cuFFT, bandwidth-bound estimate on Orin-class (2D FFT + CFAR)
    gpu_lit_ms=9.2,          # L: 18.42 ms for 2048x2048 Doppler pipeline on AGX Orin, scaled by points (Sehzade+ 2026)
    gpu_overhead_ms=0.1,     # A: launch + sync
    arm_ms=100.0,            # A: 4x Cortex-A53 NEON, memory-bound
    host_rx_ms=0.05,         # A: socket wake-up + last-packet handling
    gpudirect_rx_ms=0.01,    # V: HSB 10 us avg sensor-to-GPU (Lattice->IGX)
    fpga_clk_mhz=250,        # A: KR260-class timing target
    fpga_ssr=2,              # A: samples/cycle in Doppler stage
    fpga_fixed_ms=0.2,       # A: pipeline fill, CFAR window, DMA descriptors
    soc_handoff_ms=0.05,     # A: PL->AIE/NPU handoff in an integrated SoC
)

def fpga_tail_ms(w, ssr=None, clk=None):
    ssr = ssr or P["fpga_ssr"]; clk = clk or P["fpga_clk_mhz"]
    # range FFT overlaps acquisition (per chirp); Doppler pass must wait for last chirp
    return w["samples"] / (ssr * clk * 1e6) * 1e3 + P["fpga_fixed_ms"]

def scale(w):  # compute scales with cube size relative to radar_radial
    return w["samples"] / WORKLOADS["radar_radial"]["samples"]

def configs(w, link_gbps, out_B, k_contention=1.0, gpu_ms=None):
    s = scale(w)
    gpu_ms = P["gpu_opt_ms"] if gpu_ms is None else gpu_ms
    last_chirp_B = w["raw_B"] / w["chirps"]
    raw_fits = w["raw_Gbps"] < link_gbps * link_eff(9000)
    # burst-aware: during the window the sensor emits raw_B in window_ms; if the link is slower than the
    # burst rate, data queues at the sensor/bridge and drains after the window ends
    drain = max(0.0, t_link_ms(w["raw_B"], link_gbps) - w["window_ms"])
    tail_raw = (drain + t_link_ms(last_chirp_B, link_gbps)) if raw_fits else math.inf
    return {
        "1 Host CPU (raw)": tail_raw + P["host_rx_ms"] + P["cpu_opt_ms"] * s * k_contention,
        "2 Host GPU (raw, GPUDirect)": tail_raw + P["gpudirect_rx_ms"] + (gpu_ms * s) * k_contention + P["gpu_overhead_ms"],
        "3 ARM hub (sw FFT)": P["arm_ms"] * s + t_link_ms(out_B, link_gbps) + P["host_rx_ms"],
        "4 Remote FPGA (streaming)": fpga_tail_ms(w) + t_link_ms(out_B, link_gbps) + P["host_rx_ms"],
        "5 FPGA+AIE SoC": fpga_tail_ms(w) + P["soc_handoff_ms"],
    }

def host_core_load(w, link_gbps, mtu=1500, us_per_pkt=1.0):
    # A: ~1 us of CPU per received packet with kernel sockets (no GRO/zero-copy)
    pkts = w["raw_B"] * w["fps"] / (mtu - 28)
    return pkts * us_per_pkt / 1e6

if __name__ == "__main__":
    rep = {"params": P, "cpu_measured_numpy_2vcpu_ms": CPU_MEAS_MS, "workloads": {}}
    for name, w in WORKLOADS.items():
        rep["workloads"][name] = dict(raw_MiB=round(w["raw_B"] / MiB, 2), raw_Gbps=round(w["raw_Gbps"], 3),
                                      burst_Gbps=round(w["raw_B"] * 8 / (w["window_ms"] / 1e3) / GB, 2),
                                      window_ms=w["window_ms"], fpga_tail_ms=round(fpga_tail_ms(w), 2),
                                      host_cores_for_rx_1500MTU=round(host_core_load(w, 10), 2))
    rep["boundaries"] = {k: dict(KiB=round(v / 1024, 1), reduction=round(BOUNDARIES["raw ADC (cint16)"] / v, 1),
                                 Gbps_at_5fps=round(v * 8 * 5 / GB, 4)) for k, v in BOUNDARIES.items()}
    out_B = BOUNDARIES["RD power map, Rx-summed (fp16)"]
    tab = {}
    for wn, w in WORKLOADS.items():
        for ln, g in LINKS.items():
            for kc in (1.0, 3.0):
                c = configs(w, g, out_B, k_contention=kc)
                tab[f"{wn}|{ln}|k={kc}"] = {k: (round(v, 2) if v != math.inf else "link saturated") for k, v in c.items()}
    rep["latency_after_window_ms"] = tab
    # break-even: GPU compute time (per radial-size cube) above which remote FPGA wins on 10GbE, k=1
    w = WORKLOADS["radar_radial"]
    fpga = configs(w, 10, out_B)["4 Remote FPGA (streaming)"]
    tail = max(0.0, t_link_ms(w["raw_B"], 10) - w["window_ms"]) + t_link_ms(w["raw_B"] / w["chirps"], 10)
    rep["breakeven_gpu_ms_radial_10GbE"] = round(fpga - tail - P["gpudirect_rx_ms"] - P["gpu_overhead_ms"], 2)
    # sweep FPGA parallelism
    rep["fpga_tail_vs_ssr_radial_ms"] = {f"ssr={s}@{c}MHz": round(fpga_tail_ms(w, s, c), 2)
                                         for s in (1, 2, 4, 8) for c in (250, 400)}
    json.dump(rep, open(os.path.join(HERE, "results", "model_out.json"), "w"), indent=1)
    print(json.dumps(rep, indent=1))
