# ZCU216 RF-DAC tone

This standalone PYNQ overlay sends one fixed 200 MHz tone to DAC230 channel 0
(RFDC tile index 2, block index 0). It requires a direct 4 GHz clock routed to
the DAC tile. A 250 MHz AXI4-Stream source sends four signed samples per beat. The
RFDC interpolates by four, giving 1 GS/s at the stream input and 4 GS/s at the
DAC. A five-sample sine period repeats at 200 MHz. The sample source uses a
nominal peak of 4096 on the signed 16-bit scale and sends zeros while muted.

```text
Arm/PYNQ ── AXI-Lite ──┬─ RFDC DAC230 control
                       └─ AXI GPIO ── enable / active
                                             │
                                      sine sample source
                                             │ AXI4-Stream
CLK104 ── 4 GHz reference ── RFDC DAC230 channel 0 ── JHC3
```

DAC230 is the output channel used by all variants. The RF bench variant below
uses the board’s LMK reference and locks the on-tile PLL. The stream-active bit is synchronized back to the control
clock after the source applies the requested state at a stream handshake. It
reports digital playback state. An instrument measures the analog output.

## Build and simulate

Use Vivado 2025.2 and the ZCU216 2.0 board files. From the repository root:

```sh
repo=$PWD
build=$(mktemp -d)
(cd "$build" && vivado -mode batch -source "$repo/hw/bd/zcu216_rfdc_tone/build.tcl")
```

The build writes `rfdc_tone.bit`, `rfdc_tone.hwh`, `timing.rpt` and
`utilization.rpt`. In a fresh build directory, append `-tclargs --validate-only`
to validate the block design and generate IP outputs without implementing it.

The RTL test compares each transferred sample against a rounded sine reference
and checks mute, AXI backpressure and repeatable restart phase.

```sh
block=hw/bd/zcu216_rfdc_tone
iverilog -g2012 -s tone_source_tb -o "$build/tone_tb" \
  "$block/tone_source.v" "$block/tone_source_tb.sv"
vvp "$build/tone_tb"
```

## Board and RF measurement

Copy `tone_ctl.py`, `rfdc_tone.bit` and `rfdc_tone.hwh` to one directory
on the ZCU216. Use a PYNQ image with the `xrfdc` and `xrfclk` packages
and the ZCU216 CLK104 profiles `LMK04828_500.0.txt` and
`LMX2594_4000.0.txt`. The `load` command replaces the running PL overlay,
programs CLK104 and starts the DAC tile with the stream muted.

```sh
tone() {
  sudo -n env XILINX_XRT=/usr /usr/local/share/pynq-venv/bin/python3 \
    tone_ctl.py rfdc_tone.bit "$1"
}
tone load
tone status
tone start
tone status
tone stop
tone status
```

For a spectrum analyzer, connect the JHC3 **DAC230_T2_CH0** differential
pair through the XM655 low-band balun with a passband that includes 200 MHz.
Use the balun's single-ended 50 Ω output for the analyzer. Follow AMD's
[connector mapping](https://docs.amd.com/r/en-US/ug1390-zcu216-eval-bd/XM650/655-Connector-Pinout)
and [bench setup](https://xilinx-wiki.atlassian.net/wiki/spaces/A/pages/246153525/RF+DC+Evaluation+Tool+for+ZCU216+board-+Quick+start).
With the same analyzer settings, record frequency and marker power with
playback on and off. Confirm a peak at 200 MHz within the analyzer's
frequency accuracy and resolution, and report how much it drops after `stop`.

## Verification

Vivado 2025.2 post-route timing on `xczu49dr-ffvf1760-2-e` at 100 MHz
control and 250 MHz stream clocks reported +0.583 ns worst setup slack and
+0.020 ns worst hold slack. The full overlay used 5,730 LUTs, 5,805 registers,
and zero fabric block RAM tiles or DSPs. The first six-job run hit a Vivado
subprocess bus error during synthesis. A clean two-job run built the bitstream.

Icarus Verilog 13.0 development build (s20250103-20-g14375567c) matched
the rounded sine reference exactly and passed mute, backpressure and restart.

On ZCU216 Rev A with PYNQ 3.0.0, the RFDC driver reported DAC startup state
15, datapath clocks ready, and the configured 4 GS/s rate. The GPIO readback
was muted after load, active after start, and muted after stop. Separate
`status` invocations confirmed each state. The 200 MHz spectrum measurement
is pending a cabled instrument.

## Python waveform playback over DMA

Build the same design in a fresh directory with `-tclargs --dma` to
produce `rfdc_dma.bit` and `rfdc_dma.hwh`. This variant uses AXI Central DMA
to copy a waveform from PS DDR into a dual-port PL block RAM and verify it
by copying it back to a second DDR buffer. The DAC-side port reads at
250 MHz and repeats the waveform without another DDR transfer. The output
still goes to DAC230 channel 0. The
[AXI CDMA guide](https://docs.amd.com/r/en-US/pg034-axi-cdma/Programming-Sequence)
documents the copy registers.

Copy the new bitstream and handoff, `dma_play.py` and `tone_ctl.py` to the
board. Generate a tone on the Arm CPU and play it for as long as needed for
the bench measurement.

```sh
sudo -n env XILINX_XRT=/usr /usr/local/share/pynq-venv/bin/python3 \
  dma_play.py rfdc_dma.bit --frequency-hz 200000000 --seconds 5
```

The waveform contains 2,000 signed little-endian 16-bit samples at 1 GS/s.
For a continuous sine, pick a frequency on the resulting 500 kHz grid.
For other waveforms, generate the same number of samples in Python and pass
the raw file with `--samples` instead of `--frequency-hz`. The shape repeats
at the buffer boundary. The script verifies all transferred bytes before
enabling playback, then checks that the RFDC stream accepted a full period.
Playback starts muted and mutes again when the command finishes.

To test the player against a synchronous memory model:

```sh
iverilog -g2012 -s waveform_player_tb -o "$build/player_tb" \
  "$block/waveform_player.v" "$block/waveform_player_tb.sv"
vvp "$build/player_tb"
```

Vivado 2025.2 post-route timing on `xczu49dr-ffvf1760-2-e` reported
+0.490 ns worst setup slack and +0.010 ns worst hold slack at 100 MHz
control and 250 MHz stream clocks. The full overlay used 10,194 LUTs,
12,775 registers, two block RAM tiles and zero fabric DSPs.

On ZCU216 Rev A with PYNQ 3.0.0, the 200 MHz NumPy sine and a raw signed
sample ramp each matched all 4,000 bytes after the DDR → BRAM → DDR DMA
round trip. For both waveforms, the DAC stream accepted a complete period
and the player returned to mute. The analog spectrum check remains open.

## 500 MHz and 1 GHz RF bench test

Build from a fresh directory with `-tclargs --rf-test` to produce
`rfdc_rf_test.bit` and `rfdc_rf_test.hwh`. CLK104 supplies the LMK
500 MHz reference to the on-tile PLLs. DAC230 runs at 4 GS/s, interpolates
the constant complex waveform by eight and uses its fine mixer to set
the RF frequency. ADC226 runs at 2 GS/s with decimation bypassed. Its
250 MHz AXI4-Stream captures eight samples per beat into RAM, then CDMA
copies the finished burst into a Python-accessible DDR buffer.

Copy both build artifacts and `rf_test.py`, `dma_play.py` and
`tone_ctl.py` to the board.

```sh
rf_test() {
  sudo -n env XILINX_XRT=/usr /usr/local/share/pynq-venv/bin/python3 \
    rf_test.py rfdc_rf_test.bit "$@"
}
rf_test --mhz 500 --capture adc-500.i16
rf_test --mhz 1000 --capture adc-1000.i16
```

The command checks both PLLs, reads back the DAC mixer frequency, and
writes 2,048 captured ADC samples if a file is requested. The capture
contains whatever is present at ADC226 channel 0 (JHC7).
It verifies a known fill pattern in capture RAM before arming, then checks
that every sample position was overwritten. The first build used a 4 KiB
window at an offset of 4 KiB within the RAM and left the fill pattern intact.
The corrected window is aligned to the controller's full 8 KiB RAM.

To measure 500 MHz by loopback, cable DAC230 channel 0 (JHC3) to
ADC226 channel 0 (JHC7) using the 500 MHz-capable balun path in the
[ZCU216 bench setup](https://xilinx-wiki.atlassian.net/wiki/spaces/A/pages/246153525/RF+DC+Evaluation+Tool+for+ZCU216+board-+Quick+start).
Add `--verify-loopback` to the 500 MHz command. It checks for the strongest
non-DC FFT peak within one bin of 500 MHz, at least 20 dB above the median
non-DC bin power. For the 1 GHz test, connect a spectrum analyzer through a
balun covering 1 GHz and use `--seconds` to hold the signal for measurement.
1 GHz is at Nyquist for this ADC configuration.

```sh
iverilog -g2012 -s adc_capture_tb -o "$build/capture_tb" \
  "$block/adc_capture.v" "$block/adc_capture_tb.sv"
vvp "$build/capture_tb"
```

Vivado 2025.2 post-route timing on `xczu49dr-ffvf1760-2-e` reported
+0.382 ns worst setup slack and +0.010 ns worst hold slack at 100 MHz
control and 250 MHz DAC and ADC stream clocks. The overlay used 12,766 LUTs,
15,379 registers, six block RAM tiles and zero fabric DSPs.

On ZCU216 Rev A with PYNQ 3.0.0, both tile PLLs locked. The DAC mixer
register read back 500 MHz and 1,000 MHz on successive runs. The ADC
driver reported 2 GS/s with decimation bypassed. Each run overwrote the
verified fill pattern at all 2,048 sample positions and transferred
4,096 bytes from capture RAM to DDR. A cabled spectrum measurement
remains pending.

With the bench hookup unverified, an exploratory FFT averaged 32 ADC
snapshots per DAC state and frequency. The requested bin changed by
+0.23 dB at 500 MHz and −1.65 dB at 1 GHz between muted and active states.
The ADC spectrum did not establish that either RF tone reached its input.
