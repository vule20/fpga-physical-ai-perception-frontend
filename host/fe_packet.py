"""Data-plane packet format (docs/design.md section 6.1). Standard library only."""

import struct
import time
from typing import NamedTuple


MAGIC = b"FD"
VERSION = 1
# magic, version, msg_type, stream_id, seq, t_capture, t_emit,
# frag_idx, frag_count, payload_len
HEADER = struct.Struct("<2sBBHIQQHHH")
PORT = 50010

DETECTIONS, PATCH_SET, FRAME, RD_MAP, RAW, EVENT, HEARTBEAT = range(1, 8)

# UDP payload of a 1500-byte MTU (1472) less the header.
DEFAULT_PAYLOAD = 1440
MAX_PAYLOAD = 65507 - HEADER.size
MAX_FRAGMENTS = 0xFFFF


class Packet(NamedTuple):
    msg_type: int
    stream_id: int
    seq: int
    t_capture: int
    t_emit: int
    frag_idx: int
    frag_count: int
    payload: bytes


def fragment(message, *, msg_type, stream_id, seq, t_capture, clock, payload_size=DEFAULT_PAYLOAD):
    """Yield the datagrams of one message. clock() gives each packet's t_emit."""
    if not 1 <= payload_size <= MAX_PAYLOAD:
        raise ValueError(f"payload size must be 1 to {MAX_PAYLOAD}")
    count = (len(message) + payload_size - 1) // payload_size
    if not 1 <= count <= MAX_FRAGMENTS:
        raise ValueError("message is empty or needs too many fragments")
    view = memoryview(message)
    for index in range(count):
        part = view[index * payload_size:(index + 1) * payload_size]
        header = HEADER.pack(MAGIC, VERSION, msg_type, stream_id, seq & 0xFFFFFFFF,
                             t_capture, clock(), index, count, len(part))
        yield header + part


def parse(datagram):
    """Return a Packet, or None if the datagram is not a valid version 1 packet."""
    if len(datagram) < HEADER.size:
        return None
    (magic, version, msg_type, stream_id, seq, t_capture, t_emit,
     index, count, length) = HEADER.unpack_from(datagram)
    if (magic != MAGIC or version != VERSION or not DETECTIONS <= msg_type <= HEARTBEAT
            or index >= count or not length or length != len(datagram) - HEADER.size):
        return None
    return Packet(msg_type, stream_id, seq, t_capture, t_emit, index, count,
                  bytes(datagram[HEADER.size:]))


# Packets sent back to back between pacing sleeps.
BATCH = 8


def sleep_until(deadline):
    delay = deadline - time.monotonic()
    if delay > 0:
        time.sleep(delay)


def send_paced(sock, address, message, *, duration, payload_size=DEFAULT_PAYLOAD, **header):
    """Send one message, spreading its packets over duration seconds (0: one burst).

    header takes the fields of fragment(). Returns the number of packets sent.
    """
    start = time.monotonic()
    count = (len(message) + payload_size - 1) // payload_size
    sent = 0
    for index, datagram in enumerate(fragment(message, payload_size=payload_size, **header)):
        if duration and index and not index % BATCH:
            sleep_until(start + duration * index / count)
        sock.sendto(datagram, address)
        sent += 1
    return sent
