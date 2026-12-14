#include "mask_packer.hpp"

namespace {

constexpr int kPatchCount = 1024;
constexpr int kPatchBeats = 16 * 16 * 3 / 8;
constexpr int kMaskWords = kPatchCount / 64;

void write_beat(hls::stream<MaskPayloadBeat>& payload, ap_uint<64> data,
                bool last, ap_uint<8> keep = 0xff) {
#pragma HLS INLINE
    MaskPayloadBeat word;
    word.data = data;
    word.keep = keep;
    word.strb = keep;
    word.last = last;
    payload.write(word);
}

}  // namespace

void mask_packer_top(hls::stream<MaskDecision>& decisions,
                     hls::stream<MaskPayloadBeat>& selected,
                     hls::stream<MaskPayloadBeat>& payload) {
#pragma HLS INTERFACE axis port=decisions
#pragma HLS INTERFACE axis port=selected
#pragma HLS INTERFACE axis port=payload
#pragma HLS INTERFACE s_axilite port=return bundle=control

    ap_uint<64> patches[kPatchCount * kPatchBeats];
#pragma HLS BIND_STORAGE variable=patches type=ram_1p impl=bram
    ap_uint<16> indices[kPatchCount];
    ap_uint<64> mask[kMaskWords];

    int count = 0;
mask_groups:
    for (int group = 0; group < kMaskWords; ++group) {
        ap_uint<64> bits = 0;
    collect_decisions:
        for (int bit = 0; bit < 64; ++bit) {
            const bool changed = decisions.read().data[0];
            bits >>= 1;
            bits[63] = changed;
            if (changed) {
                indices[count] = group * 64 + bit;
            collect_patch:
                for (int beat = 0; beat < kPatchBeats; ++beat) {
#pragma HLS PIPELINE II=1
                    patches[count * kPatchBeats + beat] = selected.read().data;
                }
                ++count;
            }
        }
        mask[group] = bits;
    }

emit_mask:
    for (int group = 0; group < kMaskWords; ++group) {
#pragma HLS PIPELINE II=1
        write_beat(payload, mask[group], count == 0 && group == kMaskWords - 1);
    }

    // RGB payloads are beat-aligned. Only the two-byte indices change the
    // alignment, leaving zero, two, four or six bytes between records.
    ap_uint<2> pending_pairs = 0;
    ap_uint<64> pending = 0;
emit_records:
    for (int patch = 0; patch < count; ++patch) {
#pragma HLS LOOP_TRIPCOUNT min=0 max=1024
        pending |= ap_uint<64>(indices[patch]) << (16 * pending_pairs.to_uint());
        if (pending_pairs == 3) {
            write_beat(payload, pending, false);
            pending = 0;
        }
        ++pending_pairs;
        const unsigned shift = 16 * pending_pairs.to_uint();
        const bool aligned_end = patch == count - 1 && pending_pairs == 0;
    emit_patch:
        for (int beat = 0; beat < kPatchBeats; ++beat) {
#pragma HLS PIPELINE II=1
            const ap_uint<64> data = patches[patch * kPatchBeats + beat];
            const ap_uint<128> shifted = ap_uint<128>(data) << shift;
            const ap_uint<64> output = shifted.range(63, 0);
            write_beat(payload, output | pending, aligned_end && beat == kPatchBeats - 1);
            pending = shifted.range(127, 64);
        }
    }
    if (pending_pairs != 0) {
        const ap_uint<8> keep = (1U << (2 * pending_pairs.to_uint())) - 1;
        write_beat(payload, pending, true, keep);
    }
}
