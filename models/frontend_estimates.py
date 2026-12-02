"""Back-of-envelope estimates for the sensor-to-tensor front-end.

Every input is tagged:
  V = verified spec (datasheet / vendor page)
  D = dataset parameter (RADIal, as used in radar_cpu_bench.py)
  A = design assumption (change it and rerun)
  M = measured earlier (radar_cpu_bench.py on 2 vCPUs)
"""
import json, math, os

# ---------------- platform (V) ----------------
ZU49DR = dict(dsp=4272, bram_mb=38.0, uram_mb=22.5)          # V
ZU49DR["onchip_MB"] = (ZU49DR["bram_mb"] + ZU49DR["uram_mb"]) / 8
K26 = dict(dsp=1248, bram_blocks=144, uram_blocks=64)        # V
K26["onchip_MB"] = (K26["bram_blocks"] * 36 / 1024 + K26["uram_blocks"] * 288 / 1024) / 8
PL_DDR4_GBps = 64 / 8 * 2666e6 / 1e9                          # V: 64-bit, 2666 MT/s (theoretical)

F_CLK = 300e6          # A: PL design clock
DDR_EFF = 0.5          # A: effective fraction of DDR4 peak for corner-turn traffic
LINK_EFF = 0.9         # A: payload efficiency of UDP with jumbo frames

# ---------------- radar (D) ----------------
NS, NC, NRX = 512, 256, 16      # samples/chirp, chirps/frame, Rx channels  (D)
FPS_RADAR = 5                    # D
BYTES_CINT16 = 4
cube_B = NS * NC * NRX * BYTES_CINT16

def fft_cmults(n):  # radix-2 complex multiplies
    return n // 2 * int(math.log2(n))

range_cm = NC * NRX * fft_cmults(NS)
dopp_cm = NS * NRX * fft_cmults(NC)
nci_ops = NS * NC * NRX              # |x|^2 accumulate over Rx
cfar_ops = NS * NC * 10              # A: ~10 ops/cell with running sums
ANG_N = 64                           # A: zero-padded angle FFT, run on detections only
MAX_DET = 1024                       # A
ang_cm = MAX_DET * fft_cmults(ANG_N)
total_cm = range_cm + dopp_cm + ang_cm

# Streaming FFT engine count (A) and time after the last chirp lands
P_DOPP = 8
dopp_ms = (NS * NRX) * NC / P_DOPP / F_CLK * 1e3
cfar_ms = NS * NC / F_CLK * 1e3                      # 1 cell / cycle
corner_ms = 2 * cube_B / (PL_DDR4_GBps * 1e9 * DDR_EFF) * 1e3   # write + read
# Doppler reads from DDR as it computes, so corner turn and Doppler overlap; take max
post_chirp_ms = max(dopp_ms, corner_ms) + cfar_ms + 0.1       # +0.1 ms angle/pack (A)

DSP_PER_FFT = 20     # A: streaming 16-bit radix-2^2 engine, to replace with Vivado report
P_RANGE = 4
radar_dsp = (P_RANGE + P_DOPP) * DSP_PER_FFT + 32   # +32 for NCI/CFAR/angle (A)

# ---------------- camera (A) ----------------
CAM_W, CAM_H, CAM_FPS, N_CAM = 1280, 720, 30, 2
IN_SIDE = 512                     # A: model input side (SmolVLA uses 512x512, from earlier)
PATCH = 16                        # A: patch side, to confirm from the encoder config
n_patch = (IN_SIDE // PATCH) ** 2
patch_B = PATCH * PATCH * 3
resized_B = IN_SIDE * IN_SIDE * 3
ref_B = resized_B                 # reference frame per camera kept on chip
pix_rate = CAM_W * CAM_H * CAM_FPS
pipe_util = pix_rate / F_CLK      # one pixel per clock per camera pipe
resize_mac = IN_SIDE * IN_SIDE * 3 * 4
diff_ops = resized_B
cam_dsp = 24                      # A: resize + normalize per camera
HDR_B = 4                         # A: patch index per patch

def changed_B(frac):
    return int(n_patch * frac) * (patch_B + HDR_B) + n_patch // 8

# ---------------- links ----------------
LINKS = {"1GbE": 1e9, "10GbE": 10e9, "25GbE": 25e9}
def t_ms(B, bps):
    return B * 8 / (bps * LINK_EFF) * 1e3

radar_out = {
    "raw cube": cube_B,
    "range-Doppler map (uint16 mag)": NS * NC * 2,
    "detections (1024 x 16 B)": MAX_DET * 16,
}
cam_out = {
    "raw RGB frame": CAM_W * CAM_H * 3,
    "resized 512x512": resized_B,
    "changed patches, 30%": changed_B(0.3),
    "changed patches, 10%": changed_B(0.1),
}

out = {
    "platform": {
        "ZU49DR_onchip_MB": round(ZU49DR["onchip_MB"], 2),
        "K26_onchip_MB": round(K26["onchip_MB"], 2),
        "PL_DDR4_peak_GBps": round(PL_DDR4_GBps, 1),
    },
    "radar": {
        "cube_MB": round(cube_B / 1e6, 2),
        "cube_fits_ZU49DR_onchip": cube_B / 1e6 < ZU49DR["onchip_MB"] * 1.048576,
        "half_cube_MB": round(cube_B / 2e6, 2),
        "Mcmult_per_frame": round(total_cm / 1e6, 1),
        "Mcmult_per_s": round(total_cm * FPS_RADAR / 1e6, 1),
        "doppler_ms": round(dopp_ms, 2),
        "corner_turn_ms": round(corner_ms, 2),
        "cfar_ms": round(cfar_ms, 2),
        "post_last_chirp_ms": round(post_chirp_ms, 2),
        "dsp_est": radar_dsp,
        "dsp_pct_ZU49DR": round(100 * radar_dsp / ZU49DR["dsp"], 1),
        "dsp_pct_K26": round(100 * radar_dsp / K26["dsp"], 1),
        "ddr_MBps": round(2 * cube_B * FPS_RADAR / 1e6, 1),
    },
    "camera": {
        "n_patch": n_patch,
        "pipe_util_per_cam": round(pipe_util, 3),
        "resize_Mmac_per_frame": round(resize_mac / 1e6, 2),
        "diff_Mops_per_frame": round(diff_ops / 1e6, 2),
        "ref_frame_KB": round(ref_B / 1024),
        "cams_ref_onchip_ZU49DR": int(ZU49DR["uram_mb"] / 8 * 1.048576e6 // ref_B),
        "cams_ref_onchip_K26": int(K26["uram_blocks"] * 288 / 1024 / 8 * 1.048576e6 // ref_B),
        "dsp_est_all_cams": cam_dsp * N_CAM,
    },
    "link_ms": {},
}
for name, B in {**radar_out, **cam_out}.items():
    out["link_ms"][name] = {"bytes": B, **{k: round(t_ms(B, v), 3) for k, v in LINKS.items()}}

# per-second load per sensor suite on each link
radar_raw_bps = cube_B * 8 * FPS_RADAR
cam_raw_bps = CAM_W * CAM_H * 3 * 8 * CAM_FPS * N_CAM
cam_patch_bps = changed_B(0.3) * 8 * CAM_FPS * N_CAM
det_bps = MAX_DET * 16 * 8 * FPS_RADAR
suite_raw = radar_raw_bps + cam_raw_bps
suite_red = det_bps + cam_patch_bps
out["suite"] = {
    "raw_Mbps": round(suite_raw / 1e6),
    "reduced_Mbps": round(suite_red / 1e6, 1),
    "reduction_x": round(suite_raw / suite_red, 1),
    **{f"suites_per_{k}_raw": round(v * LINK_EFF / suite_raw, 1) for k, v in LINKS.items()},
    **{f"suites_per_{k}_reduced": round(v * LINK_EFF / suite_red, 1) for k, v in LINKS.items()},
}
print(json.dumps(out, indent=1))
HERE = os.path.dirname(os.path.abspath(__file__))
os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
json.dump(out, open(os.path.join(HERE, "results", "frontend_estimates.json"), "w"), indent=1)
