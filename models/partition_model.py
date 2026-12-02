"""ZCU216 <-> Ryzen AI Max partition model for a SmolVLA-style pipeline.

Tags: V = vendor/paper spec, A = assumption to replace with your measurement.
Question answered: for each stage, how much faster must the FPGA be than the
Ryzen for moving that stage to the ZCU216 to shorten the critical path?
"""
GB = 1e9

# ---- links between the boxes ----
def eff(mtu):  # UDP payload / bytes on the wire
    return (mtu - 28) / (mtu + 38)

LINKS = {
    "USB 2.0 gadget (ZCU216 OTG is USB 2.0)": dict(gbps=0.28, delta_ms=0.25, eta=1.0),  # A: ~35 MB/s effective
    "1GbE, 1500 MTU (ZCU216 PS port)":        dict(gbps=1.0, delta_ms=0.05, eta=eff(1500)),  # A: 50 us stack per msg
    "1GbE, jumbo 9000":                       dict(gbps=1.0, delta_ms=0.05, eta=eff(9000)),
    "10GbE (PL MAC on SFP28 + Ryzen 10G port)": dict(gbps=10.0, delta_ms=0.03, eta=eff(9000)),
}

def t_link(nbytes, L):
    return nbytes * 8 / (L["gbps"] * GB * L["eta"]) * 1e3 + L["delta_ms"]

# ---- tensors crossing the boundary (per camera, per inference step) ----
# SmolVLA: images resized to 512x512, 64 visual tokens/frame after pixel shuffle (V).
# Encoder width 768 and LM width 960 are assumptions (A) - check your build.
TENSORS = {
    "raw 640x480 RGB frame":            640 * 480 * 3,
    "raw 1280x720 RGB frame":           1280 * 720 * 3,
    "512x512 RGB uint8 (resized)":      512 * 512 * 3,
    "512x512x3 bf16 (normalized)":      512 * 512 * 3 * 2,
    "1024 patch embeddings, 768 bf16":  1024 * 768 * 2,
    "64 visual tokens, 960 bf16":       64 * 960 * 2,
    "action chunk 50 x 7 fp32":         50 * 7 * 4,
}

# ---- compute estimates ----
enc_params = 86e6                 # A: SigLIP-B/16-class encoder
enc_flop = 2 * enc_params * 1024  # ~matmul FLOPs per 512x512 image (attention excluded)
NPU_TOPS_PEAK = 50                # V: XDNA 2
ZU49DR_DSP = 4272                 # V
fpga_tops = ZU49DR_DSP * 2 * 2 * 400e6 / 1e12  # A: 2 int8 MAC/DSP packed, 400 MHz -> optimistic peak

if __name__ == "__main__":
    print("== transfer time per tensor (ms) ==")
    hdr = list(LINKS)
    for name, b in TENSORS.items():
        row = ", ".join(f"{t_link(b, LINKS[l]):7.2f}" for l in hdr)
        print(f"{name:36s} {b/1e6:6.3f} MB | {row}")
    print("columns:", hdr)

    print("\n== vision encoder, per 512x512 image ==")
    print(f"matmul work ~{enc_flop/1e9:.0f} GOP")
    for util in (0.2, 0.4):
        print(f"  NPU @ {util:.0%} of 50 TOPS : {enc_flop/(NPU_TOPS_PEAK*1e12*util)*1e3:6.1f} ms")
        print(f"  ZU49DR PL @ {util:.0%} of {fpga_tops:.1f} TOPS: {enc_flop/(fpga_tops*1e12*util)*1e3:6.1f} ms")
    print(f"  weights int8 ~{enc_params/1e6:.0f} MB vs ~7.6 MB on-chip in ZU49DR -> streamed from PL DDR4 each image")

    print("\n== break-even: FPGA must beat Ryzen on a stage by at least this much (ms) ==")
    print("   (cameras on the Ryzen: offload adds a round trip; cameras on the ZCU216: input crossing is paid anyway)")
    cases = {
        "preprocess (640x480 in, 512^2 uint8 out)": (TENSORS["raw 640x480 RGB frame"], TENSORS["512x512 RGB uint8 (resized)"]),
        "vision encoder (512^2 in, 64 tokens out)": (TENSORS["512x512 RGB uint8 (resized)"], TENSORS["64 visual tokens, 960 bf16"]),
    }
    for cname, (bin_, bout) in cases.items():
        for l in ("1GbE, jumbo 9000", "10GbE (PL MAC on SFP28 + Ryzen 10G port)"):
            L = LINKS[l]
            rt = t_link(bin_, L) + t_link(bout, L)
            print(f"  {cname:42s} {l:40s} round trip {rt:6.2f}")

    print("\n== sensor on the ZCU216: what to send over 1GbE jumbo (ms per camera per step) ==")
    L = LINKS["1GbE, jumbo 9000"]
    for f in (1.0, 0.5, 0.3, 0.1):
        b = f * TENSORS["512x512 RGB uint8 (resized)"] + 1024 / 8  # changed patches + 1-bit mask
        print(f"  changed-patch fraction {f:.1f}: {t_link(b, L):5.2f}   (raw 640x480 would be {t_link(TENSORS['raw 640x480 RGB frame'], L):.2f})")
