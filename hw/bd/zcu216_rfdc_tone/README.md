# ZCU216 RF-DAC tone

This standalone PYNQ overlay sends one fixed 200 MHz tone to DAC230 channel 0
(RFDC tile index 2, block index 0). The CLK104 supplies a direct 4 GHz DAC
clock. A 250 MHz AXI4-Stream source sends four signed samples per beat. The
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

The overlay uses DAC230 because the ZCU216 CLK104 direct-clock configuration
feeds that tile. The stream-active bit is synchronized back to the control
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
