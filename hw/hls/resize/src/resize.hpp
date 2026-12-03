#ifndef FPGA_FRONTEND_RESIZE_HPP
#define FPGA_FRONTEND_RESIZE_HPP

#include <ap_axi_sdata.h>
#include <hls_stream.h>

constexpr int kInputWidth = 1280;
constexpr int kInputHeight = 720;
constexpr int kOutputWidth = 512;
constexpr int kOutputHeight = 512;
constexpr int kPixelBytes = 3;
constexpr int kBeatBytes = 8;
using ResizeBeat = ap_axiu<64, 0, 0, 0>;

void resize_top(hls::stream<ResizeBeat>& input, hls::stream<ResizeBeat>& output);

#endif
