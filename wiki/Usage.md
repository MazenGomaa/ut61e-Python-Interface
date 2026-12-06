# Usage

## Install

```
python -m pip install hidapi
```

`hidapi` is the only dependency. `pyserial` is not used and would not work — see
[Transport-CP2110](Transport-CP2110.md).

## Files

| File | Role |
|---|---|
| `tools/ut61e_proto.py` | Protocol only: framing, checksum, mode table, decoder. No I/O, no dependencies. |
| `tools/dmm_probe.py` | CP2110 HID transport plus a poller / logger. |

They are split so the decoder can be unit-tested and reused without a meter
attached.

## Command line

```
python tools/dmm_probe.py                  live decoded readings
python tools/dmm_probe.py --csv run.csv    append to a CSV as well
python tools/dmm_probe.py --once           one reading, then exit
python tools/dmm_probe.py --raw            raw reply frames (debugging)
python tools/dmm_probe.py --scan           probe read cmd, list control cmds
python tools/dmm_probe.py --scan-control   also SEND them (can hang the meter)
python tools/dmm_probe.py --yes            skip the --scan-control prompt
python tools/dmm_probe.py --interval 0.1   poll faster (default 0.5 s)
python tools/dmm_probe.py --baud 9600      override the baud rate
python tools/dmm_probe.py --timeout 1.0    reply timeout (default 0.5 s)
```

### Live output

```
CP2110 open at 9600 8N1
Polling every 0.500 s.  Ctrl-C to stop.

05:05:35  ACmV                 8.19 mV
05:05:35  ACmV                 8.20 mV
05:05:36  ACmV                 8.19 mV

readings: 3 valid, 0 rejected, 0 unanswered
```

### `--scan`

```
Read command:

  0x5E read measurement   ->  ab cd 03 5e 01 d9
                          <-  ab cd 10 10 31 20 20 30 2e 30 30 30 00 00 30 34 30 03 8b   [ok]
                              DCA                  0.000 A

Control commands recovered from the official UI (11):
  0x41  Max/Min
  0x42  Exit Max/Min
  0x46  Manual
  ...
  0x4E  Exit PEAK Max/Min

Not sent.  These are front-panel actions (Hold, Light, range mode):
the meter acts on them, and some can lock it up until you power-cycle it.
Pass --scan-control if you really want to send them.
```

`--scan` sends only the read command. The control bytes are front-panel
actions, not queries, so a probe must not fire them as a side effect.

`--scan-control` sends them, after a typed `yes`. **They can lock the meter up
until it is power-cycled**, and you cannot tell that from the replies — see
[Protocol](Protocol.md). `--yes` skips the prompt; don't use it casually.

## CSV schema

| Column | Meaning |
|---|---|
| `iso_time` | Local time, `YYYY-MM-DDTHH:MM:SS` |
| `unix_time` | Epoch seconds, millisecond resolution |
| `mode` | e.g. `DCA`, `ACmV`, `RES` |
| `value_si` | **Base units** — V, A, F, Ohm, Hz, %, °C |
| `si_unit` | The base unit `value_si` is in |
| `display` | Exactly what the meter's screen shows |
| `display_unit` | Prefix + unit for `display`, e.g. `mV` |
| `valid` | `1` only if the reading can be vouched for |
| `overload` | `1` when the meter reported `OL` |
| `reason` | Why `valid` is `0`, blank otherwise |
| `func` | Raw function code, e.g. `0x01` |
| `range` | Raw range code |
| `flags` | Space-separated: `HOLD REL MAX MIN P-MAX P-MIN` |
| `raw_hex` | The complete 19-byte frame |

```csv
iso_time,unix_time,mode,value_si,si_unit,display,display_unit,valid,overload,...
2026-09-01T05:06:22,1788228382.926,ACmV,0.00818,V,8.18,mV,1,0,,0x01,0,,abcd1001...
```

**`value_si` and `display` are separate columns on purpose.** A single column
holding `0.00819` next to another column reading `mV` is wrong by 1000× to
anyone who trusts it. Use `value_si` for maths, `display`+`display_unit` for
showing a human what the meter said.

Rejected readings are still written, with `valid=0`, a `reason` and the raw
frame. Nothing is silently dropped, and nothing unverifiable is presented as a
measurement.

## As a library

```python
import sys; sys.path.insert(0, 'tools')
import ut61e_proto as p, dmm_probe as d

dev, cfg = d.open_meter(9600)
print('cable:', d.describe_config(cfg))
try:
    frame = d.poll_once(dev)             # -> bytes, or None if no reply
    r = p.decode_measurement(frame)      # None is fine: reason = 'no reply'
    if r['valid']:
        print(r['value'], r['unit'])     # 0.00818 V
    else:
        print('rejected:', r['reason'])
finally:
    dev.close()
```

`decode_measurement()` accepts `None` and reports `reason='no reply'` rather
than raising, so a dropped frame does not need a guard at every call site.

### `decode_measurement()` result

| Key | Type | Notes |
|---|---|---|
| `valid` | bool | `False` whenever the reading can't be vouched for |
| `reason` | str \| None | Why it isn't valid |
| `value` | float \| None | SI base units |
| `display` | str | The raw 7-character field, spaces intact |
| `mode`, `unit`, `prefix` | str | From the mode table |
| `func`, `range` | int, str | Raw codes |
| `overload` | bool | `OL` on the display |
| `flags` | dict | See [Flags](Flags.md) |
| `raw` | bytes | The whole frame |

Decoding is pure — no hardware needed, so you can replay a `raw_hex` column
straight out of a CSV:

```python
p.decode_measurement(bytes.fromhex(row['raw_hex']))
```

## Polling rate

Measured on this hardware: **~20 readings/second** sustained at
`--interval 0.05`, 483/483 frames valid over 25 s. The meter's own conversion
rate is far slower, so anything past a few Hz mostly returns repeats. The
default 0.5 s is a sensible logging cadence.
