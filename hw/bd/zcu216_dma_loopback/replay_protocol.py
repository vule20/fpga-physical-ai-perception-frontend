"""Wire format of the replay control protocol (docs/design.md section 6.2).

Shared by the board server and the desktop CLI. Standard library only.
"""

import struct


PORT = 50009
MAGIC = b"FE"
PROTOCOL_VERSION = 1

# magic, version, opcode, request_id, block, status, record count
HEADER = struct.Struct("<2sBBIBBH")
# register offset, reserved, value
RECORD = struct.Struct("<HHI")
MAX_RECORDS = 16
MAX_DATAGRAM = HEADER.size + MAX_RECORDS * RECORD.size

READ = 1
WRITE = 2
REPLY = 0x80

BLOCK_CAMERA_REPLAY = 1
BLOCK_TIME = 2  # read only

OK = 0
BAD_REQUEST = 1
UNSUPPORTED_VERSION = 2
UNKNOWN_BLOCK = 3
UNKNOWN_REGISTER = 4
READ_ONLY = 5
BAD_VALUE = 6
BUSY = 7
FAULTED = 8
INTERNAL_ERROR = 9

STATUS_NAMES = {
    OK: "ok",
    BAD_REQUEST: "bad request",
    UNSUPPORTED_VERSION: "unsupported protocol version",
    UNKNOWN_BLOCK: "unknown block",
    UNKNOWN_REGISTER: "unknown register",
    READ_ONLY: "register is read-only",
    BAD_VALUE: "bad register value",
    BUSY: "replay is active; stop it first",
    FAULTED: "replay fault; restart the server to reload the overlay",
    INTERNAL_ERROR: "server error; see the server log",
}


def pack(opcode, request_id, block, records=(), status=OK, version=PROTOCOL_VERSION):
    """Build a datagram from (offset, value) records."""
    header = HEADER.pack(MAGIC, version, opcode, request_id, block, status, len(records))
    return header + b"".join(RECORD.pack(offset, 0, value) for offset, value in records)


def unpack_records(datagram, count):
    """Return (offset, value) records, or None if the length or padding is wrong."""
    if count > MAX_RECORDS or len(datagram) != HEADER.size + count * RECORD.size:
        return None
    records = list(RECORD.iter_unpack(datagram[HEADER.size:]))
    if any(reserved for _, reserved, _ in records):
        return None
    return [(offset, value) for offset, _, value in records]
