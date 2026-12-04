# Host receiver

Receives frame streams in the [data-plane format](../docs/design.md#61-wire-format-data-plane-udp).
Python 3.8 or later. `--show` also needs numpy and OpenCV.

| File | Contents |
| --- | --- |
| `fe_packet.py` | Header pack and parse, fragmentation |
| `fe_reassembly.py` | Reassembly and per-stream loss counters |
| `fe_receive.py` | Receiver CLI |

## Loopback test

From the repository root, with `FRAMES` a file of raw 512x512 RGB8 frames
(for example `expected.rgb` from `hw/hls/resize/ref/prepare_reference.py`):

```sh
python3 host/fe_receive.py --compare "$FRAMES" --expect 900 --idle-timeout 3 --log receive.csv
python3 tools/packet_generator.py "$FRAMES" --count 900    # in a second terminal
```

The receiver prints a JSON summary and exits nonzero on a mismatch, an
incomplete or missing message, or fewer messages than `--expect`. Pass
`--bind ADDRESS` to receive from another machine; the stream has no
authentication.

## Pacing

A sender has to spread each frame's packets over the frame period. The
generator does so over 80% of it by default; `--spread 0` sends one burst.

Host measurement on loopback (2026-12-03; Intel Core i7-14700, Linux
6.8.0-151, Python 3.11.10, `net.core.rmem_max` 212992), 1,800 frames of
512x512 RGB8 at 30 fps (about 189 Mb/s of payload), with `--compare`:

| Sender | Frames complete | Packets lost of 984,600 | Mismatched |
| --- | ---: | ---: | ---: |
| Paced, three runs | 1,800 in each | 0 in each | 0 |
| Burst, two runs | 944 and 1,376 | 50,479 and 24,102 | 0 |

Loopback says nothing about loss on a real link.

## Counters

A message stays open until four newer ones have been seen. After that its
missing fragments count as `packets_lost` and it as `messages_incomplete`.
`messages_missing` counts sequence numbers with no fragment at all, so their
packet count is unknown. Loss before the first or after the last received
message is visible only through `--expect`. A sequence jump of more than 1000
counts as a restarted sender.

Saving, comparing and displaying run on the receive thread and can cause loss.
The kernel limits the socket buffer to `net.core.rmem_max`; the summary reports
the size actually granted.
