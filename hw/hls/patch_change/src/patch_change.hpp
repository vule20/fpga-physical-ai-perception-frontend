#ifndef FPGA_FRONTEND_PATCH_CHANGE_HPP
#define FPGA_FRONTEND_PATCH_CHANGE_HPP

#include <ap_axi_sdata.h>
#include <hls_stream.h>

using PatchChangeBeat = ap_axiu<64, 0, 0, 0>;
using PatchDecision = ap_axiu<8, 0, 0, 0>;

void patch_change_top(hls::stream<PatchChangeBeat>& input,
                      hls::stream<PatchDecision>& decisions,
                      hls::stream<PatchChangeBeat>& selected,
                      ap_uint<8> change_threshold,
                      ap_uint<32> full_refresh_period);

#endif
