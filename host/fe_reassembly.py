"""Rebuild messages from fragments and count what went wrong, per stream."""

from dataclasses import dataclass
from typing import NamedTuple

import fe_packet


# A message may complete until this many newer sequence numbers have been seen.
WINDOW = 4
# A larger jump in either direction is treated as a restarted sender.
RESTART_JUMP = 1000
MAX_MESSAGE_BYTES = 16 * 1024 * 1024


class Message(NamedTuple):
    stream_id: int
    msg_type: int
    seq: int
    t_capture: int
    t_emit: int  # of the first fragment sent
    data: bytes


@dataclass
class StreamStats:
    packets: int = 0
    messages_complete: int = 0
    messages_incomplete: int = 0  # some fragments never arrived in time
    messages_missing: int = 0     # no fragment arrived at all
    packets_lost: int = 0         # missing fragments of incomplete messages
    duplicates: int = 0
    reordered: int = 0
    late: int = 0                 # arrived after its message was given up
    inconsistent: int = 0
    restarts: int = 0


class _Pending:
    def __init__(self, packet):
        self.msg_type = packet.msg_type
        self.t_capture = packet.t_capture
        self.count = packet.frag_count
        self.parts = {}
        self.size = 0
        self.t_emit = packet.t_emit


class _Stream:
    def __init__(self, seq):
        self.stats = StreamStats()
        self.reset(seq)

    def reset(self, seq):
        self.first = self.highest = seq  # unwrapped sequence numbers
        self.next_final = None           # oldest sequence number still open
        self.pending = {}
        self.done = {}                   # seq -> True if completed
        self.newest = (seq, -1)

    def unwrap(self, seq):
        delta = (seq - self.highest) & 0xFFFFFFFF
        if delta >= 1 << 31:
            delta -= 1 << 32
        return self.highest + delta

    def finalize_to(self, limit):
        """Give up on, or forget, every sequence number below limit."""
        if self.next_final is None:
            if limit <= self.first:
                return
            self.next_final = self.first
        while self.next_final < limit:
            seq = self.next_final
            pending = self.pending.pop(seq, None)
            if pending is not None:
                self.stats.messages_incomplete += 1
                self.stats.packets_lost += pending.count - len(pending.parts)
                self.done[seq] = False
            elif seq not in self.done:
                self.stats.messages_missing += 1
            self.done.pop(seq - RESTART_JUMP, None)
            self.next_final += 1


class Reassembler:
    def __init__(self):
        self._streams = {}
        self.invalid = 0

    def add(self, datagram):
        """Take one datagram; return the Message it completes, or None."""
        packet = fe_packet.parse(datagram)
        if packet is None:
            self.invalid += 1
            return None
        stream = self._streams.get(packet.stream_id)
        if stream is None:
            stream = self._streams[packet.stream_id] = _Stream(packet.seq)
        stats = stream.stats
        stats.packets += 1
        seq = stream.unwrap(packet.seq)
        if abs(seq - stream.highest) > RESTART_JUMP:
            stream.finalize_to(stream.highest + 1)
            stats.restarts += 1
            seq = packet.seq
            stream.reset(seq)

        if seq in stream.done:
            if stream.done[seq]:
                stats.duplicates += 1
            else:
                stats.late += 1
            return None
        if stream.next_final is not None and seq < stream.next_final:
            stats.late += 1
            return None
        pending = stream.pending.get(seq)
        if pending is not None and packet.frag_idx in pending.parts:
            stats.duplicates += 1
            return None
        if pending is not None and (pending.count, pending.msg_type, pending.t_capture) != (
                packet.frag_count, packet.msg_type, packet.t_capture):
            stats.inconsistent += 1
            return None
        if (pending.size if pending else 0) + len(packet.payload) > MAX_MESSAGE_BYTES:
            stats.inconsistent += 1
            return None

        if (seq, packet.frag_idx) < stream.newest:
            stats.reordered += 1
        else:
            stream.newest = (seq, packet.frag_idx)
        stream.first = min(stream.first, seq)
        stream.highest = max(stream.highest, seq)
        if pending is None:
            pending = stream.pending[seq] = _Pending(packet)
        pending.parts[packet.frag_idx] = packet.payload
        pending.size += len(packet.payload)
        pending.t_emit = min(pending.t_emit, packet.t_emit)

        message = None
        if len(pending.parts) == pending.count:
            del stream.pending[seq]
            stream.done[seq] = True
            stats.messages_complete += 1
            message = Message(packet.stream_id, pending.msg_type, packet.seq, pending.t_capture,
                              pending.t_emit,
                              b"".join(pending.parts[i] for i in range(pending.count)))
        stream.finalize_to(stream.highest - WINDOW + 1)
        return message

    def flush(self):
        """Give up on everything still open. Call once, when reception ends."""
        for stream in self._streams.values():
            stream.finalize_to(stream.highest + 1)

    def stats(self):
        return {stream_id: stream.stats for stream_id, stream in self._streams.items()}
