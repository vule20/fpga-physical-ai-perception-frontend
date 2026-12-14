#ifndef FPGA_FRONTEND_MASK_PACKER_HPP
#define FPGA_FRONTEND_MASK_PACKER_HPP

#include <ap_axi_sdata.h>
#include <hls_stream.h>

using MaskDecision = ap_axiu<8, 0, 0, 0>;
using MaskPayloadBeat = ap_axiu<64, 0, 0, 0>;

void mask_packer_top(hls::stream<MaskDecision>& decisions,
                     hls::stream<MaskPayloadBeat>& selected,
                     hls::stream<MaskPayloadBeat>& payload);

#endif
