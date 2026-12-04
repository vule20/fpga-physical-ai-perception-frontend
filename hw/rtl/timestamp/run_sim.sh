#!/bin/sh
# Simulate the testbench with Vivado XSim. Run from a scratch directory.
set -e
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
xvlog "$here/src/frame_timestamp.v"
xvlog -sv "$here/tb/frame_timestamp_tb.sv"
xelab -timescale 1ns/1ps -debug typical frame_timestamp_tb -s tb
xsim tb -R | tee sim.log
grep -q '^TEST PASSED' sim.log
