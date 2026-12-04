#include "resize.hpp"

#include <common/xf_common.hpp>
#include <imgproc/xf_resize.hpp>

namespace {

// Eight RGB8 pixels occupy exactly three 64-bit AXI beats.
constexpr int kGroupPixels = kBeatBytes;
constexpr int kGroupBeats = kPixelBytes;
constexpr int kPixelBits = kPixelBytes * 8;
constexpr int kBeatBits = kBeatBytes * 8;
constexpr int kMatDepth = 2;
constexpr int kMaxDownScale = 3;
using PixelGroup = ap_uint<kGroupPixels * kPixelBits>;
using InputMat = xf::cv::Mat<XF_8UC3, kInputHeight, kInputWidth, XF_NPPC1, kMatDepth>;
using OutputMat = xf::cv::Mat<XF_8UC3, kOutputHeight, kOutputWidth, XF_NPPC1, kMatDepth>;

void unpack_frame(hls::stream<ResizeBeat>& input, InputMat& pixels) {
    // One pixel per clock. A beat is read only when less than a whole pixel is
    // left, so at most two bytes are buffered when the next beat arrives.
    ap_uint<kBeatBits + kPixelBits> buffer = 0;
    ap_uint<7> bits = 0;
    for (int pixel = 0; pixel < kInputWidth * kInputHeight; ++pixel) {
#pragma HLS PIPELINE II=1
        if (bits < kPixelBits) {
            ap_uint<kBeatBits + kPixelBits> beat = input.read().data;
            buffer |= beat << bits;
            bits += kBeatBits;
        }
        pixels.write(pixel, buffer.range(kPixelBits - 1, 0));
        buffer >>= kPixelBits;
        bits -= kPixelBits;
    }
}

void pack_frame(OutputMat& pixels, hls::stream<ResizeBeat>& output) {
    constexpr int kGroups = kOutputWidth * kOutputHeight / kGroupPixels;
    for (int group = 0; group < kGroups; ++group) {
        PixelGroup packed = 0;
        for (int pixel = 0; pixel < kGroupPixels; ++pixel) {
#pragma HLS PIPELINE II=1
            packed >>= kPixelBits;
            packed.range(kGroupPixels * kPixelBits - 1, (kGroupPixels - 1) * kPixelBits) =
                pixels.read(group * kGroupPixels + pixel);
        }
        for (int beat = 0; beat < kGroupBeats; ++beat) {
#pragma HLS PIPELINE II=1
            ResizeBeat word;
            word.data = packed.range(kBeatBits - 1, 0);
            word.keep = -1;
            word.strb = -1;
            word.last = group == kGroups - 1 && beat == kGroupBeats - 1;
            output.write(word);
            packed >>= kBeatBits;
        }
    }
}

}  // namespace

void resize_top(hls::stream<ResizeBeat>& input, hls::stream<ResizeBeat>& output) {
#pragma HLS INTERFACE axis port=input
#pragma HLS INTERFACE axis port=output
#pragma HLS INTERFACE s_axilite port=return bundle=control
#pragma HLS DATAFLOW
    InputMat input_pixels(kInputHeight, kInputWidth);
    OutputMat output_pixels(kOutputHeight, kOutputWidth);

    unpack_frame(input, input_pixels);
    xf::cv::resize<XF_INTERPOLATION_BILINEAR, XF_8UC3, kInputHeight, kInputWidth,
                   kOutputHeight, kOutputWidth, XF_NPPC1, false, kMaxDownScale,
                   kMatDepth, kMatDepth>(input_pixels, output_pixels);
    pack_frame(output_pixels, output);
}
