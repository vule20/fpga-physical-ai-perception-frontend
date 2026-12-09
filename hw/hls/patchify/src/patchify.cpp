#include "patchify.hpp"

namespace {

constexpr int kFrameSide = 512;
constexpr int kPatchSide = 16;
constexpr int kPixelBytes = 3;
constexpr int kBeatBytes = 8;
constexpr int kPatchColumns = kFrameSide / kPatchSide;
constexpr int kRowBeats = kFrameSide * kPixelBytes / kBeatBytes;
constexpr int kPatchRowBeats = kPatchSide * kPixelBytes / kBeatBytes;
constexpr int kStripeBeats = kPatchSide * kRowBeats;

}  // namespace

void patchify_top(hls::stream<PatchifyBeat>& input, hls::stream<PatchifyBeat>& output) {
#pragma HLS INTERFACE axis port=input
#pragma HLS INTERFACE axis port=output
#pragma HLS INTERFACE s_axilite port=return bundle=control
    ap_uint<64> stripe[kStripeBeats];
#pragma HLS BIND_STORAGE variable=stripe type=ram_1p impl=bram

patch_rows:
    for (int patch_y = 0; patch_y < kFrameSide / kPatchSide; ++patch_y) {
    fill_stripe:
        for (int beat = 0; beat < kStripeBeats; ++beat) {
#pragma HLS PIPELINE II=1
            stripe[beat] = input.read().data;
        }

    patch_columns:
        for (int patch_x = 0; patch_x < kPatchColumns; ++patch_x) {
        patch_pixel_rows:
            for (int row = 0; row < kPatchSide; ++row) {
            patch_row_beats:
                for (int beat = 0; beat < kPatchRowBeats; ++beat) {
#pragma HLS PIPELINE II=1
                    PatchifyBeat word;
                    word.data = stripe[row * kRowBeats + patch_x * kPatchRowBeats + beat];
                    word.keep = -1;
                    word.strb = -1;
                    word.last = patch_y == kFrameSide / kPatchSide - 1 &&
                                patch_x == kPatchColumns - 1 &&
                                row == kPatchSide - 1 && beat == kPatchRowBeats - 1;
                    output.write(word);
                }
            }
        }
    }
}
