#include "patch_change.hpp"

namespace {

constexpr int kPatchCount = 1024;
constexpr int kPatchBytes = 16 * 16 * 3;
constexpr int kBeatBytes = 8;
constexpr int kPatchBeats = kPatchBytes / kBeatBytes;

ap_uint<11> beat_difference(ap_uint<64> current, ap_uint<64> reference) {
#pragma HLS INLINE
    ap_uint<8> difference[kBeatBytes];
#pragma HLS ARRAY_PARTITION variable=difference complete
byte_lanes:
    for (int lane = 0; lane < kBeatBytes; ++lane) {
#pragma HLS UNROLL
        const ap_uint<8> a = current.range(lane * 8 + 7, lane * 8);
        const ap_uint<8> b = reference.range(lane * 8 + 7, lane * 8);
        difference[lane] = a >= b ? a - b : b - a;
    }

    const ap_uint<9> pair0 = difference[0] + difference[1];
    const ap_uint<9> pair1 = difference[2] + difference[3];
    const ap_uint<9> pair2 = difference[4] + difference[5];
    const ap_uint<9> pair3 = difference[6] + difference[7];
    const ap_uint<10> half0 = pair0 + pair1;
    const ap_uint<10> half1 = pair2 + pair3;
    return half0 + half1;
}

}  // namespace

void patch_change_top(hls::stream<PatchChangeBeat>& input,
                      hls::stream<PatchDecision>& decisions,
                      hls::stream<PatchChangeBeat>& selected,
                      ap_uint<8> change_threshold,
                      ap_uint<32> full_refresh_period) {
#pragma HLS INTERFACE axis port=input
#pragma HLS INTERFACE axis port=decisions
#pragma HLS INTERFACE axis port=selected
#pragma HLS INTERFACE s_axilite port=change_threshold bundle=control offset=0x10
#pragma HLS INTERFACE s_axilite port=full_refresh_period bundle=control offset=0x18
#pragma HLS INTERFACE s_axilite port=return bundle=control

    static ap_uint<32> frames_since_refresh = 0;
#pragma HLS RESET variable=frames_since_refresh
    static ap_uint<64> reference[kPatchCount * kPatchBeats];
#pragma HLS BIND_STORAGE variable=reference type=ram_1p impl=uram
#pragma HLS RESET variable=reference off
    ap_uint<64> current[kPatchBeats];
#pragma HLS BIND_STORAGE variable=current type=ram_1p impl=bram

    const bool refresh = frames_since_refresh == 0 ||
                         (full_refresh_period != 0 && frames_since_refresh >= full_refresh_period);
    const ap_uint<18> threshold_sum = ap_uint<18>(change_threshold) * kPatchBytes;

patches:
    for (int patch = 0; patch < kPatchCount; ++patch) {
        const int base = patch * kPatchBeats;
        ap_uint<18> sum = 0;
    read_patch:
        for (int beat = 0; beat < kPatchBeats; ++beat) {
#pragma HLS PIPELINE II=1
            const ap_uint<64> data = input.read().data;
            current[beat] = data;
            if (!refresh) {
                sum += beat_difference(data, reference[base + beat]);
            }
        }

        const bool changed = refresh || sum > threshold_sum;
        PatchDecision decision;
        decision.data = changed;
        decision.keep = 1;
        decision.strb = 1;
        decision.last = patch == kPatchCount - 1;
        decisions.write(decision);

        if (changed) {
        send_patch:
            for (int beat = 0; beat < kPatchBeats; ++beat) {
#pragma HLS PIPELINE II=1
                PatchChangeBeat word;
                word.data = current[beat];
                word.keep = -1;
                word.strb = -1;
                word.last = beat == kPatchBeats - 1;
                reference[base + beat] = word.data;
                selected.write(word);
            }
        }
    }

    if (refresh) {
        frames_since_refresh = 1;
    } else if (frames_since_refresh != 0xffffffffU) {
        ++frames_since_refresh;
    }
}
