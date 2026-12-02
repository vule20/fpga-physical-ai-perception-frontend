"""CPU baseline for a RADIal-sized FMCW radar cube.

Cube shape (assumed from RADIal's 512x256 RD spectrum over 16 Rx):
  512 fast-time samples x 256 chirps x 16 Rx, complex int16 at the ADC.

Measures, on whatever machine runs it:
  - int16 -> complex64 conversion
  - windowed range FFT (axis 0)
  - corner turn (make chirp axis contiguous)
  - windowed Doppler FFT
  - non-coherent integration over Rx + 2D CA-CFAR on the RD power map
Reports median and p99 over N trials, single- and multi-threaded scipy.fft.
"""
import json
import sys
import time

import numpy as np
import scipy.fft as sfft
from scipy.ndimage import uniform_filter

NS, NC, NRX = 512, 256, 16
TRIALS = int(sys.argv[1]) if len(sys.argv) > 1 else 40
WORKERS = [1, -1]

rng = np.random.default_rng(0)
adc_i16 = rng.integers(-2048, 2047, size=(NRX, NC, NS, 2), dtype=np.int16)  # Rx, chirp, sample, IQ
win_r = np.hanning(NS).astype(np.float32)
win_d = np.hanning(NC).astype(np.float32)


def cfar_ca(power, guard=2, train=8, scale_db=12.0):
    k = 2 * (guard + train) + 1
    g = 2 * guard + 1
    tot = uniform_filter(power, size=k, mode="wrap") * k * k
    inner = uniform_filter(power, size=g, mode="wrap") * g * g
    noise = (tot - inner) / (k * k - g * g)
    return power > noise * (10 ** (scale_db / 10))


def run(workers):
    t = {}
    t0 = time.perf_counter()
    x = adc_i16[..., 0].astype(np.float32) + 1j * adc_i16[..., 1].astype(np.float32)
    x = x.astype(np.complex64)
    t1 = time.perf_counter()
    r = sfft.fft(x * win_r, axis=2, workers=workers)  # range FFT along samples
    t2 = time.perf_counter()
    rt = np.ascontiguousarray(np.transpose(r, (0, 2, 1)))  # Rx, range, chirp
    t3 = time.perf_counter()
    rd = sfft.fftshift(sfft.fft(rt * win_d, axis=2, workers=workers), axes=2)
    t4 = time.perf_counter()
    p = (np.abs(rd) ** 2).sum(axis=0)
    det = cfar_ca(p)
    t5 = time.perf_counter()
    t = dict(convert=t1 - t0, range_fft=t2 - t1, corner_turn=t3 - t2,
             doppler_fft=t4 - t3, cfar=t5 - t4, total=t5 - t0, ndet=int(det.sum()))
    return t


out = {"machine": "cloud VM, 2 vCPU Intel Xeon @2.3GHz", "shape": [NS, NC, NRX], "trials": TRIALS}
for w in WORKERS:
    run(w)  # warm-up
    rows = [run(w) for _ in range(TRIALS)]
    stats = {}
    for k in ["convert", "range_fft", "corner_turn", "doppler_fft", "cfar", "total"]:
        v = np.array([r[k] for r in rows]) * 1e3
        stats[k] = {"median_ms": round(float(np.median(v)), 2), "p99_ms": round(float(np.percentile(v, 99)), 2)}
    out[f"workers={w}"] = stats

# memory-copy bandwidth (proxy for host ingest copies)
buf = np.empty(64 * 2**20, dtype=np.uint8)
dst = np.empty_like(buf)
ts = []
for _ in range(20):
    a = time.perf_counter(); np.copyto(dst, buf); ts.append(time.perf_counter() - a)
out["memcpy_GBps"] = round(64 * 2**20 / np.median(ts) / 1e9, 2)
print(json.dumps(out, indent=1))
