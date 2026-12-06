# UT61E+ wiki

Everything needed to read a UNI-T UT61E+ from your own code, over a UT-D07A
(Silicon Labs CP2110) cable.

## The one-line version

**The meter does not stream.** It answers `AB CD 03 5E 01 D9` at 9600 8N1 and
says nothing otherwise.

Eleven further control commands (Hold, Auto, Light, …) are documented — they
work, their effect is **invisible in the reply**, and some can **lock the meter
up until power-cycled**. Read [Protocol](Protocol.md) before sending any.

## Pages

| Page | What's in it |
|---|---|
| [Protocol](Protocol.md) | Framing, checksum, commands (incl. the hazardous control set), the 19-byte reply |
| [Transport-CP2110](Transport-CP2110.md) | Why it isn't a COM port, HID report layout, feature reports |
| [Mode-Table](Mode-Table.md) | All 71 function/range combinations with units and full scale |
| [Flags](Flags.md) | The flag nibbles, what each bit means, how to identify the last three |
| [Usage](Usage.md) | Running the tool, CSV schema, using it as a library |
| [Troubleshooting](Troubleshooting.md) | Every failure mode seen, and what it means |
| [Reversing-Notes](Reversing-Notes.md) | How the above was recovered, with addresses |

Full write-up: [`../FINDINGS.md`](../FINDINGS.md)

## Quickstart

```
python -m pip install hidapi
python tools/dmm_probe.py
```

```
CP2110 open at 9600 8N1
Polling every 0.500 s.  Ctrl-C to stop.

05:05:35  ACmV                 8.19 mV
05:05:35  ACmV                 8.20 mV
```

## Confidence

Everything documented here is cited to an address in a shipped UNI-T binary and
was then confirmed against real hardware: 483 consecutive frames at ~20 Hz, zero
checksum failures, decoding correctly across four meter modes. Three flag bits
could not be identified and are labelled as such rather than guessed at — see
[Flags](Flags.md).
