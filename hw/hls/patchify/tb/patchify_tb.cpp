#include "../src/patchify.hpp"

#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>

namespace {

constexpr int kBeatBytes = 8;
constexpr int kFrameBeats = 512 * 512 * 3 / kBeatBytes;

}  // namespace

int main(int argc, char** argv) {
    if (argc != 4 || std::atoi(argv[3]) < 1) {
        std::cerr << "Usage: patchify_tb input.rgb expected.rgb frame_count\n";
        return 1;
    }
    const int frames = std::atoi(argv[3]);
    std::ifstream raster(argv[1], std::ios::binary);
    std::ifstream expected(argv[2], std::ios::binary);
    if (!raster || !expected) {
        std::cerr << "Could not open the input or reference file\n";
        return 1;
    }

    hls::stream<PatchifyBeat> input;
    hls::stream<PatchifyBeat> output;
    int max_error = 0;
    std::uint64_t total_error = 0;
    for (int frame = 0; frame < frames; ++frame) {
        for (int beat = 0; beat < kFrameBeats; ++beat) {
            unsigned char bytes[kBeatBytes];
            if (!raster.read(reinterpret_cast<char*>(bytes), kBeatBytes)) {
                std::cerr << "Truncated input at frame " << frame << ", beat " << beat << '\n';
                return 1;
            }
            PatchifyBeat word;
            for (int byte = 0; byte < kBeatBytes; ++byte) {
                word.data.range(byte * 8 + 7, byte * 8) = bytes[byte];
            }
            word.keep = -1;
            word.strb = -1;
            word.last = beat == kFrameBeats - 1;
            input.write(word);
        }

        patchify_top(input, output);

        for (int beat = 0; beat < kFrameBeats; ++beat) {
            unsigned char bytes[kBeatBytes];
            PatchifyBeat word;
            if (!expected.read(reinterpret_cast<char*>(bytes), kBeatBytes) ||
                !output.read_nb(word)) {
                std::cerr << "Truncated reference or output at frame " << frame
                          << ", beat " << beat << '\n';
                return 1;
            }
            if (word.keep != 0xff || word.strb != 0xff ||
                bool(word.last) != (beat == kFrameBeats - 1)) {
                std::cerr << "Invalid AXI sideband at frame " << frame
                          << ", beat " << beat << '\n';
                return 1;
            }
            for (int byte = 0; byte < kBeatBytes; ++byte) {
                const int actual = word.data.range(byte * 8 + 7, byte * 8);
                const int error = std::abs(actual - bytes[byte]);
                if (error > max_error) {
                    max_error = error;
                }
                total_error += error;
            }
        }
        if (!input.empty() || !output.empty()) {
            std::cerr << "Unexpected stream length at frame " << frame << '\n';
            return 1;
        }
    }

    const double samples = double(frames) * kFrameBeats * kBeatBytes;
    std::cout << "Compared " << frames << " frames: max absolute error " << max_error
              << " LSB, mean " << total_error / samples << " LSB\n";
    return max_error != 0;
}
