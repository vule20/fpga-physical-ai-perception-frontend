#ifndef FPGA_FRONTEND_PATCHIFY_HPP
#define FPGA_FRONTEND_PATCHIFY_HPP

#include <ap_axi_sdata.h>
#include <hls_stream.h>

using PatchifyBeat = ap_axiu<64, 0, 0, 0>;

void patchify_top(hls::stream<PatchifyBeat>& input, hls::stream<PatchifyBeat>& output);

#endif
