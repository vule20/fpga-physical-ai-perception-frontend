"""PYNQ MMIO driver for the ZCU216 replay register page."""

import time
from dataclasses import dataclass
from operator import index as integer_index
from threading import Lock

from check_replay import reset_dma, wait_for_transfer


VERSION = 0x00
RUN = 0x04
MODE = 0x08
FRAME_COUNT = 0x0C
RATE_FPS = 0x10
STATUS = 0x14
FRAMES_IN = 0x18
FRAMES_OUT = 0x1C
ERRORS = 0x20
REGISTER_VERSION = 1
MODE_LOOP = 1 << 0
MODE_BYPASS = 1 << 1
IDLE = 0
ACTIVE = 1
FAULT = 2

SWITCH_CONTROL = 0x00
SWITCH_UPDATE = 1 << 1
SWITCH_TO_DMA = 0x40
SWITCH_TO_RESIZE = 0x44
SWITCH_DISABLED = 1 << 31

INPUT_BYTES = 1280 * 720 * 3
RESIZED_BYTES = 512 * 512 * 3


@dataclass(frozen=True)
class ReplayStatus:
    state: int
    frames_in: int
    frames_out: int
    errors: int


class ReplayDriver:
    """Schedule one DMA frame at a time. Call step periodically while active."""

    def __init__(self, overlay, frames, send_buffer, receive_buffer):
        if not len(frames) or len(send_buffer) != INPUT_BYTES or len(receive_buffer) < INPUT_BYTES:
            raise ValueError("replay needs a source and full 720p send and receive buffers")
        self.regs = overlay.replay_regs
        self._switch = overlay.replay_route
        self._dma = overlay.dma
        self._resize = overlay.resize
        self._frames = frames
        self._send = send_buffer
        self._receive = receive_buffer
        self._lock = Lock()
        for offset in (RUN, MODE, FRAME_COUNT, STATUS, FRAMES_IN, FRAMES_OUT, ERRORS):
            self.regs.write(offset, 0)
        self.regs.write(RATE_FPS, 30)
        self.regs.write(VERSION, REGISTER_VERSION)

    def _set_route(self, bypass):
        self._switch.write(SWITCH_TO_DMA, 0 if bypass else 1)
        self._switch.write(SWITCH_TO_RESIZE, SWITCH_DISABLED if bypass else 0)
        self._switch.write(SWITCH_CONTROL, SWITCH_UPDATE)
        deadline = time.monotonic() + 1
        while self._switch.read(SWITCH_CONTROL) & SWITCH_UPDATE:
            if time.monotonic() >= deadline:
                raise TimeoutError("AXI-Stream switch did not commit the replay route")

    def start(self, frame_count, rate_fps=30, *, loop=False, bypass=False):
        """Configure a new run. Counters reset when a start is accepted."""
        frame_count = integer_index(frame_count)
        rate_fps = integer_index(rate_fps)
        if not 1 <= frame_count <= 0xFFFFFFFF or not 1 <= rate_fps <= 0xFFFFFFFF:
            raise ValueError("frame count and rate must be positive 32-bit integers")
        with self._lock:
            state = self.regs.read(STATUS)
            if state == ACTIVE:
                raise RuntimeError("stop the current run before starting another")
            if state == FAULT:
                raise RuntimeError("reload the overlay before restarting after a replay fault")
            limit = frame_count if loop else min(frame_count, len(self._frames))
            mode = (MODE_LOOP if loop else 0) | (MODE_BYPASS if bypass else 0)
            self.regs.write(MODE, mode)
            self.regs.write(FRAME_COUNT, frame_count)
            self.regs.write(RATE_FPS, rate_fps)
            for offset in (FRAMES_IN, FRAMES_OUT, ERRORS):
                self.regs.write(offset, 0)
            try:
                self._set_route(bypass)
            except Exception:
                self._mark_fault()
                raise
            self._limit = limit
            self._period = 1 / rate_fps
            self._bypass = bypass
            self._next_submission = 0
            self.regs.write(RUN, 1)
            self.regs.write(STATUS, ACTIVE)

    def _stop(self):
        self.regs.write(RUN, 0)
        self.regs.write(STATUS, IDLE)

    def _mark_fault(self):
        self.regs.write(ERRORS, self.regs.read(ERRORS) + 1)
        self.regs.write(RUN, 0)
        self.regs.write(STATUS, FAULT)

    def stop(self):
        """Finish any in-flight frame and prevent further DMA submissions."""
        with self._lock:
            if self.regs.read(STATUS) == ACTIVE:
                self._stop()

    def configure(self, frame_count, rate_fps, mode):
        """Store settings for the next start. Allowed only while idle."""
        with self._lock:
            if self.regs.read(STATUS) != IDLE:
                raise RuntimeError("replay settings can change only while idle")
            self.regs.write(MODE, mode)
            self.regs.write(FRAME_COUNT, frame_count)
            self.regs.write(RATE_FPS, rate_fps)

    def read_registers(self):
        """Return the whole register page as an offset to value mapping."""
        with self._lock:
            return {offset: self.regs.read(offset) for offset in range(VERSION, ERRORS + 4, 4)}

    def snapshot(self):
        with self._lock:
            return ReplayStatus(*(self.regs.read(offset) for offset in (STATUS, FRAMES_IN, FRAMES_OUT, ERRORS)))

    def step(self, *, read_output=True):
        """Return (source index, output bytes) for a completed frame, or None.

        Pass read_output=False to skip copying the output; its place holds None.
        """
        with self._lock:
            if self.regs.read(STATUS) != ACTIVE:
                return None
            if not self.regs.read(RUN):
                self._stop()
                return None
            now = time.monotonic()
            if now < self._next_submission:
                return None

            # Advance from the deadline, not from now, so that lateness does not
            # accumulate. After a stall of a period or more, restart the schedule.
            if now - self._next_submission >= self._period:
                self._next_submission = now
            self._next_submission += self._period

            frames_out = self.regs.read(FRAMES_OUT)
            index = frames_out % len(self._frames)
            output_bytes = INPUT_BYTES if self._bypass else RESIZED_BYTES
            try:
                self._send[:] = self._frames[index]
                self._dma.recvchannel.transfer(self._receive, nbytes=output_bytes)
                if not self._bypass:
                    self._resize.write(0x00, 1)
                self._dma.sendchannel.transfer(self._send)
                self.regs.write(FRAMES_IN, frames_out + 1)
                wait_for_transfer(self._dma)
                if self._dma.recvchannel.transferred != output_bytes:
                    raise RuntimeError("DMA returned an incomplete replay frame")
            except (Exception, KeyboardInterrupt):
                self._mark_fault()
                reset_dma(self._dma)
                raise

            self.regs.write(FRAMES_OUT, frames_out + 1)
            if frames_out + 1 == self._limit:
                self._stop()
            if not read_output:
                return index, None
            return index, memoryview(self._receive)[:output_bytes].tobytes()
