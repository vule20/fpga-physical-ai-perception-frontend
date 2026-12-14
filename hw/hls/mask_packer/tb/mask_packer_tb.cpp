#include "../src/mask_packer.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <vector>

namespace {

constexpr int kPatchCount = 1024;
constexpr int kPatchBytes = 768;
constexpr int kBeatBytes = 8;
constexpr int kMaskBytes = kPatchCount / 8;
constexpr int kMaxPayload = kMaskBytes + kPatchCount * (kPatchBytes + 2);

bool queue_patch(std::ifstream& rgb, hls::stream<MaskPayloadBeat>& selected) {
    std::array<unsigned char, kPatchBytes> bytes;
    if (!rgb.read(reinterpret_cast<char*>(bytes.data()), bytes.size())) {
        return false;
    }
    for (int offset = 0; offset < kPatchBytes; offset += kBeatBytes) {
        MaskPayloadBeat word;
        for (int lane = 0; lane < kBeatBytes; ++lane) {
            word.data.range(8 * lane + 7, 8 * lane) = bytes[offset + lane];
        }
        word.keep = -1;
        word.strb = -1;
        word.last = offset + kBeatBytes == kPatchBytes;
        selected.write(word);
    }
    return true;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 6 || std::atoi(argv[5]) < 1) {
        std::cerr << "Usage: mask_packer_tb DECISIONS RGB EXPECTED SIZES FRAMES\n";
        return 1;
    }
    const int frames = std::atoi(argv[5]);
    std::ifstream flags(argv[1], std::ios::binary);
    std::ifstream rgb(argv[2], std::ios::binary);
    std::ifstream expected(argv[3], std::ios::binary);
    std::ifstream sizes(argv[4]);
    hls::stream<MaskDecision> decisions;
    hls::stream<MaskPayloadBeat> selected;
    hls::stream<MaskPayloadBeat> payload;
    int max_error = 0;
    std::uint64_t total_error = 0, total_bytes = 0;

    for (int frame = 0; frame < frames; ++frame) {
        int length;
        if (!(sizes >> length) || length < kMaskBytes || length > kMaxPayload) {
            std::cerr << "Invalid expected payload length for frame " << frame << '\n';
            return 1;
        }
        std::vector<unsigned char> bytes(length);
        if (!expected.read(reinterpret_cast<char*>(bytes.data()), length)) {
            std::cerr << "Truncated expected payload for frame " << frame << '\n';
            return 1;
        }

        for (int patch = 0; patch < kPatchCount; ++patch) {
            const int value = flags.get();
            if ((value != 0 && value != 1) || (value == 1 && !queue_patch(rgb, selected))) {
                std::cerr << "Invalid input at frame " << frame << ", patch " << patch << '\n';
                return 1;
            }
            MaskDecision decision;
            decision.data = value;
            decision.keep = 1;
            decision.strb = 1;
            decision.last = patch == kPatchCount - 1;
            decisions.write(decision);
        }

        mask_packer_top(decisions, selected, payload);

        for (int offset = 0; offset < length; offset += kBeatBytes) {
            const int valid = std::min(kBeatBytes, length - offset);
            const unsigned keep = (1U << valid) - 1;
            MaskPayloadBeat word;
            if (!payload.read_nb(word) || word.keep != keep || word.strb != keep ||
                word.last != (offset + valid == length)) {
                std::cerr << "Bad output framing at frame " << frame
                          << ", byte " << offset << '\n';
                return 1;
            }
            for (int lane = 0; lane < valid; ++lane) {
                const int actual = word.data.range(8 * lane + 7, 8 * lane).to_int();
                const int error = std::abs(actual - bytes[offset + lane]);
                max_error = std::max(max_error, error);
                total_error += error;
            }
        }
        if (!decisions.empty() || !selected.empty() || !payload.empty()) {
            std::cerr << "Unexpected stream length at frame " << frame << '\n';
            return 1;
        }
        total_bytes += length;
    }

    std::cout << "Compared " << frames << " payloads and " << total_bytes
              << " bytes: max absolute error " << max_error << " LSB, mean "
              << double(total_error) / total_bytes << " LSB\n";
    return max_error != 0;
}
