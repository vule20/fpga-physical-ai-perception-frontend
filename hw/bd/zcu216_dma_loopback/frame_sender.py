"""Send completed replay frames to the host without blocking DMA scheduling."""

import logging
import queue
import socket
import sys
import threading
import time
from pathlib import Path

try:
    import fe_packet  # copied next to this file on the board
except ImportError:
    sys.path.append(str(Path(__file__).resolve().parents[3] / "host"))
    import fe_packet


QUEUED_FRAMES = 4
MIN_SPREAD = 0.5
MAX_SPREAD = 0.8
PACED_PAYLOAD_BPS = 500_000_000

log = logging.getLogger("frame_sender")


class FrameSender:
    """Packetize and send frames on a thread. Frames that cannot keep up are dropped.

    Every submitted frame takes a sequence number, so the receiver counts a
    dropped one as missing.
    """

    def __init__(self, address, stream_id=1):
        self._address = address
        self._stream_id = stream_id
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._queue = queue.Queue(QUEUED_FRAMES)
        self._seq = 0
        self.sent = self.dropped = self.failed = 0
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def submit(self, data, period, t_capture, clock_offset):
        """Queue one frame captured at t_capture on the PL counter.

        clock_offset is the PL counter minus time.monotonic_ns(), so that each
        packet's t_emit is on the same time base as t_capture.
        """
        try:
            self._queue.put_nowait((self._seq, t_capture, clock_offset, data, period))
        except queue.Full:
            self.dropped += 1
        self._seq += 1

    def _run(self):
        while (item := self._queue.get()) is not None:
            seq, t_capture, clock_offset, data, period = item
            # Leave time for DMA and scheduler delays at the end of each period.
            # Keep spreading larger frames over the original window as needed.
            payload_duration = len(data) * 8 / PACED_PAYLOAD_BPS
            duration = min(MAX_SPREAD * period, max(MIN_SPREAD * period, payload_duration))
            try:
                fe_packet.send_paced(
                    self._socket, self._address, data, duration=duration,
                    msg_type=fe_packet.FRAME, stream_id=self._stream_id, seq=seq,
                    t_capture=t_capture,
                    clock=lambda: time.monotonic_ns() + clock_offset)
                self.sent += 1
            except OSError:
                if not self.failed:
                    log.exception("could not send to %s", self._address)
                self.failed += 1

    def close(self):
        """Send what is queued, then stop."""
        self._queue.put(None)
        self._thread.join()
        self._socket.close()
