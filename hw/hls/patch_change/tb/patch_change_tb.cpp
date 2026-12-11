#include "../src/patch_change.hpp"

#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

namespace {

constexpr int kPatchCount = 1024;
constexpr int kPatchBytes = 16 * 16 * 3;
constexpr int kBeatBytes = 8;
constexpr int kFrameBytes = kPatchCount * kPatchBytes;

bool check_payload(hls::stream<PatchChangeBeat>& selected, std::ifstream& expected,
                   int& max_error, std::uint64_t& total_error) {
    unsigned char bytes[kPatchBytes];
    if (!expected.read(reinterpret_cast<char*>(bytes), kPatchBytes)) {
        return false;
    }
    for (int offset = 0; offset < kPatchBytes; offset += kBeatBytes) {
        PatchChangeBeat word;
        if (!selected.read_nb(word) || word.keep != 0xff || word.strb != 0xff ||
            word.last != (offset + kBeatBytes == kPatchBytes)) {
            return false;
        }
        for (int lane = 0; lane < kBeatBytes; ++lane) {
            const int actual = word.data.range(8 * lane + 7, 8 * lane).to_int();
            const int error = std::abs(actual - bytes[offset + lane]);
            max_error = std::max(max_error, error);
            total_error += error;
        }
    }
    return true;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 7) {
        std::cerr << "Usage: patch_change_tb INPUT DECISIONS SELECTED FRAMES THRESHOLD REFRESH\n";
        return 1;
    }
    std::ifstream source(argv[1], std::ios::binary);
    std::ifstream mask(argv[2], std::ios::binary);
    std::ifstream reference(argv[3], std::ios::binary);
    const int frames = std::stoi(argv[4]);
    const auto threshold = std::stoul(argv[5]);
    const auto refresh = std::stoul(argv[6]);
    if (!source || !mask || !reference || frames < 1 ||
        threshold > 255 || refresh > UINT32_MAX) {
        std::cerr << "Invalid fixture or filter settings\n";
        return 1;
    }

    hls::stream<PatchChangeBeat> input;
    hls::stream<PatchDecision> decisions;
    hls::stream<PatchChangeBeat> selected;
    std::vector<unsigned char> raw(kFrameBytes);
    int max_error = 0;
    std::uint64_t total_error = 0, sent = 0;
    for (int frame = 0; frame < frames; ++frame) {
        if (!source.read(reinterpret_cast<char*>(raw.data()), kFrameBytes)) {
            std::cerr << "Truncated input frame " << frame << '\n';
            return 1;
        }
        for (int offset = 0; offset < kFrameBytes; offset += kBeatBytes) {
            PatchChangeBeat word;
            for (int lane = 0; lane < kBeatBytes; ++lane) {
                word.data.range(8 * lane + 7, 8 * lane) = raw[offset + lane];
            }
            word.keep = -1;
            word.strb = -1;
            word.last = offset + kBeatBytes == kFrameBytes;
            input.write(word);
        }

        patch_change_top(input, decisions, selected, threshold, refresh);

        for (int patch = 0; patch < kPatchCount; ++patch) {
            const int expected = mask.get();
            PatchDecision decision;
            if ((expected != 0 && expected != 1) || !decisions.read_nb(decision) ||
                decision.data != expected || decision.keep != 1 || decision.strb != 1 ||
                decision.last != (patch == kPatchCount - 1)) {
                std::cerr << "Decision or framing mismatch at frame " << frame
                          << ", patch " << patch << '\n';
                return 1;
            }
            if (expected == 1) {
                if (!check_payload(selected, reference, max_error, total_error)) {
                    std::cerr << "Payload framing mismatch at frame " << frame
                              << ", patch " << patch << '\n';
                    return 1;
                }
                ++sent;
            }
        }
        if (!input.empty() || !decisions.empty() || !selected.empty()) {
            std::cerr << "Unexpected stream length at frame " << frame << '\n';
            return 1;
        }
    }

    std::cout << "Compared " << frames << " frames and " << sent
              << " selected patches: 0 decision mismatches, max absolute error "
              << max_error << " LSB, mean " << double(total_error) / (sent * kPatchBytes)
              << " LSB\n";
    return max_error != 0;
}
