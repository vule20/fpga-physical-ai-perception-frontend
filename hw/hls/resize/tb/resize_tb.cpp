#include "../src/resize.hpp"

#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "usage: resize_tb INPUT EXPECTED FRAME_COUNT\n";
        return 1;
    }
    const int frames = std::stoi(argv[3]);
    if (frames < 1) {
        std::cerr << "frame count must be positive\n";
        return 1;
    }
    std::ifstream input_file(argv[1], std::ios::binary);
    std::ifstream expected_file(argv[2], std::ios::binary);
    constexpr int kInputBytes = kInputWidth * kInputHeight * kPixelBytes;
    constexpr int kOutputBytes = kOutputWidth * kOutputHeight * kPixelBytes;
    constexpr int kTolerance = 1;
    std::vector<char> input_bytes(kInputBytes);
    std::vector<char> expected_bytes(kOutputBytes);
    hls::stream<ResizeBeat> input;
    hls::stream<ResizeBeat> output;
    int max_error = 0;
    std::uint64_t total_error = 0;
    std::uint64_t above_tolerance = 0;

    for (int frame = 0; frame < frames; ++frame) {
        if (!input_file.read(input_bytes.data(), kInputBytes) ||
            !expected_file.read(expected_bytes.data(), kOutputBytes)) {
            std::cerr << "short fixture or reference at frame " << frame << '\n';
            return 1;
        }
        for (int offset = 0; offset < kInputBytes; offset += kBeatBytes) {
            ResizeBeat beat;
            for (int lane = 0; lane < kBeatBytes; ++lane) {
                beat.data.range(8 * lane + 7, 8 * lane) =
                    static_cast<unsigned char>(input_bytes[offset + lane]);
            }
            beat.keep = -1;
            beat.strb = -1;
            beat.last = offset + kBeatBytes == kInputBytes;
            input.write(beat);
        }
        resize_top(input, output);
        for (int offset = 0; offset < kOutputBytes; offset += kBeatBytes) {
            ResizeBeat beat;
            if (!output.read_nb(beat) || beat.keep != 0xff || beat.strb != 0xff ||
                beat.last != (offset + kBeatBytes == kOutputBytes)) {
                std::cerr << "invalid output frame " << frame << " at byte " << offset << '\n';
                return 1;
            }
            for (int lane = 0; lane < kBeatBytes; ++lane) {
                const int actual = beat.data.range(8 * lane + 7, 8 * lane).to_int();
                const int expected = static_cast<unsigned char>(expected_bytes[offset + lane]);
                const int error = std::abs(actual - expected);
                max_error = std::max(max_error, error);
                total_error += error;
                above_tolerance += error > kTolerance;
            }
        }
        if (!input.empty() || !output.empty()) {
            std::cerr << "unexpected residual stream data after frame " << frame << '\n';
            return 1;
        }
    }

    std::cout << "Frames: " << frames << '\n'
              << "Max absolute error: " << max_error << " LSB\n"
              << "Mean absolute error: "
              << static_cast<double>(total_error) / (static_cast<double>(frames) * kOutputBytes)
              << " LSB\n"
              << "Channel samples above " << kTolerance << " LSB: " << above_tolerance << '\n';
    return max_error > kTolerance;
}
