# ut61e-Python-Interface

Reading a **UNI-T UT61E+** multimeter from your own code, over a UT-D07A
(Silicon Labs CP2110) cable — protocol, working tool, and how it was recovered.

## Why the meter looked dead

**It does not stream.** The UT61E+ answers one frame per request frame and says
nothing otherwise, so a passive listener sits silent forever at any baud rate.
It also runs at **9600**, not the 115200 the cable is often assumed to default
to.

Poll it with six bytes and it replies immediately:

```
-> ab cd 03 5e 01 d9
<- ab cd 10 01 30 20 20 20 38 2e 32 30 00 01 30 34 30 03 76     ACmV  8.20 mV
```

## Quickstart

```
python -m pip install hidapi
python tools/dmm_probe.py
python tools/dmm_probe.py --csv run.csv
```

```
CP2110 open at 9600 8N1
Polling every 0.500 s.  Ctrl-C to stop.

05:05:35  ACmV                 8.19 mV
05:05:35  ACmV                 8.20 mV
05:05:36  ACmV                 8.19 mV
```

## Contents

| Path | What |
|---|---|
| [`FINDINGS.md`](FINDINGS.md) | Full reverse-engineering write-up, every claim cited to a binary address |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Safety rules, design principles, house rules for changes |
| [`wiki/`](wiki/Home.md) | Reference pages — protocol, transport, mode table, flags, usage, troubleshooting |
| [`tools/ut61e_proto.py`](tools/ut61e_proto.py) | Protocol only: framing, checksum, 71-entry mode table, decoder. No I/O. |
| [`tools/dmm_probe.py`](tools/dmm_probe.py) | CP2110 HID transport, poller, CSV logger |

Start at [`wiki/Home.md`](wiki/Home.md).

## The protocol in one screen

```
frame:   AB CD <len> <payload …> <cksum_hi> <cksum_lo>
         len   = len(payload) + 2      (whole frame = len + 3)
         cksum = 16-bit sum of AB..last payload byte, big-endian

command: 0x5E  read measurement       AB CD 03 5E 01 D9

reply:   19 bytes
         [3]      function code        0x10 = DCA
         [4]      range code           ASCII '0'..'7'
         [5..11]  reading, 7 ASCII chars, decimal point already placed
                  "OL" anywhere = over-range
         [12,13]  unused
         [14..16] flag nibbles         HOLD REL MAX MIN P-MAX P-MIN AUTO
         [17,18]  checksum

transport: CP2110 is USB HID, not a COM port. pyserial cannot see it.
           HID report ID = byte count. 9600, framing left as the cable holds it.

control:   the official UI's 11 toolbar commands (Hold, Auto, Manual, Light)
           are recovered and named. THEY WORK, their effect is INVISIBLE in
           the reply, and some can LOCK THE METER UP until power-cycled.
           Read wiki/Protocol.md before sending any.
```

## Status

Verified against real hardware: **483 consecutive frames at ~20 Hz, 483 valid,
zero checksum failures**, decoding correctly across four meter modes (`DCA`,
`ACA`, `ACmV`, `ACV`) as the dial was turned.

Three flag bits in `frame[15]` could not be identified from the binary and are
exposed raw rather than guessed at — [`wiki/Flags.md`](wiki/Flags.md) has a
one-minute procedure to pin them down with the meter in hand.

## Safety

The reading path is harmless — it only ever sends `0x5E`.

The **eleven control commands are not.** They correspond to front-panel buttons,
their effect is invisible in the reply, and some can **lock the meter up until
you power-cycle it**. `--scan` lists them and sends nothing; `--scan-control`
sends them only after you type `yes`. See [`wiki/Protocol.md`](wiki/Protocol.md).

## Requirements

* Python 3, `hidapi` (`python -m pip install hidapi`)
* Windows hands HID devices to one process at a time — **close `UT61xP.exe`**
  before running this, or the cable will not even enumerate.

## Contributing

Read [`CONTRIBUTING.md`](CONTRIBUTING.md) first: some meter commands can lock the
instrument up, and the decoder follows a few strict rules about evidence and units.

## License

MIT. See [`LICENSE`](LICENSE).
