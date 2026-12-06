# Flag bits

Bytes `[14]`, `[15]` and `[16]` of the measurement reply carry the annunciators.
They arrive as **ASCII digits**, so the flags live in the low nibble:

```python
f14, f15, f16 = frame[14] & 0x0F, frame[15] & 0x0F, frame[16] & 0x0F
```

In the sample `… 00 00 30 34 30 03 8b`, the three flag bytes are `'0' '4' '0'`
→ nibbles `0`, `4`, `0` → only `frame[15]` bit 2 is set.

## How the names were recovered

Each bit is followed through three hops:

```
frame bit  ->  CustomDmm.dll decoder  ->  DmmData member  ->  the QLabel the exe sets
```

`DmmData` has no vtable, so both binaries address its members by raw offset,
which makes the second and third hops mechanical to trace.

## The table

| Byte | Bit | `DmmData` | Rendered as | Meaning | Confidence |
|---|---|---|---|---|---|
| `[14]` | 3 | `+0x34` string | `"MAX"` | MAX hold | **certain** |
| `[14]` | 2 | `+0x34` string | `"MIN"` | MIN hold | **certain** |
| `[14]` | 1 | `+0x38` | `"H"` @ `0x004033a3` | **HOLD** | **certain** |
| `[14]` | 0 | `+0x39` | `"Rel"` @ `0x00403482` | **REL** (relative/delta) | **certain** |
| `[15]` | 3 | `+0x3a` | *nothing* | unknown | stored, never displayed |
| `[15]` | 2 | `+0x3b` | `"AUTO"` @ `0x0040363b` | **manual range** (see below) | corroborated 3 ways |
| `[15]` | 1 | `+0x3c` | `QWidget::setVisible` @ `0x004036ad` | toggles one widget | unidentified |
| `[15]` | 0 | `+0x3d` | *nothing* | unknown | stored, never displayed |
| `[16]` | 3 | — | `"AC"` / `"DC"` | AC vs DC — **only for function `0x19` (AC+DC)** | **certain** |
| `[16]` | 2 | `+0x40` string | `"P-MAX"` | peak max | **certain** |
| `[16]` | 1 | `+0x40` string | `"P-MIN"` | peak min | **certain** |

## The AUTO bit, and why its polarity is stated carefully

The UI prints `AUTO` when the bit is **clear**, so the bit itself means *manual
ranging*:

```asm
0040363b  call 0x40ce40      ; al = frame[15] bit2
00403640  test al, al
00403642  jne  0x403658      ; bit SET   -> label = ""      (no AUTO shown)
00403644  cmp  bl, 7         ; continuity
00403647  je   0x403658
00403649  cmp  bl, 8         ; diode
0040364c  je   0x403658
0040364e  mov  edx, "AUTO"   ; bit CLEAR -> label = "AUTO"
00403653  cmp  bl, 0x14      ; NCV
00403656  jne  0x40365d
00403658  mov  edx, ""
```

Continuity (`0x07`), diode (`0x08`) and NCV (`0x14`) never show the indicator at
all, regardless of the bit.

`ut61e_proto.py` reports `flags['AUTO'] = not (f15 & 0x04)` — i.e. the way the
meter shows it, not the raw bit.

### Three things agree that the bit means *manual*

1. The branch structure above.
2. A screenshot of the official UI shows **no `AUTO` annunciator** while this
   meter had the bit set.
3. The meter sat on the **22 A** range with a 0.000 A input. An auto-ranging
   meter would have dropped to the 2 A range. The same screenshot's Record table
   independently shows `Range 22` — which also confirms the mode table's
   full-scale column decodes correctly.

Sending `0x47` (Auto) looked like it would settle this, and it was tried — the
flag did not move. That is **not** conclusive: control commands have effects the
frames do not show, and they can hang the meter, so this is not a safe test. See
[Protocol](Protocol.md).

One press of **RANGE** on the meter by hand settles it, with no risk.

## The two bits nobody displays

`DmmData +0x3a` and `+0x3d` (`frame[15]` bits 3 and 0) have setters in the exe:

```
0040ced4  mov byte ptr [ecx + 0x3a], al
0040cf34  mov byte ptr [ecx + 0x3d], al
```

…and **no getter anywhere in the binary**. The official software parses those
two bits and then never looks at them. They are exposed as part of `raw15`
rather than being given invented names.

## Identifying the last three — a one-minute job

You have the meter; the binary doesn't have the answers. Watch the raw nibbles
while pressing buttons:

```
python tools/dmm_probe.py --interval 0.2 --csv flags.csv
```

then in another shell, or afterwards:

```python
import csv, collections
rows = list(csv.DictReader(open('flags.csv')))
print(collections.Counter(r['flags'] for r in rows))
```

Or watch the nibbles directly:

```python
import sys; sys.path.insert(0, 'tools')
import ut61e_proto as p, dmm_probe as d, time
dev, _ = d.open_meter(9600)
last = None
try:
    while True:
        f = d.poll_once(dev)
        if f:
            r = p.decode_measurement(f)
            key = (r['flags']['raw14'], r['flags']['raw15'], r['flags']['raw16'])
            if key != last:
                last = key
                print('14=%X 15=%X 16=%X  %s' % (key + (p.format_reading(r),)))
        time.sleep(0.2)
except KeyboardInterrupt:
    dev.close()
```

Press these one at a time and note which nibble changes:

| Button | Expected to move |
|---|---|
| **RANGE** | `raw15` bit 2 — settles the AUTO polarity outright |
| **HOLD** | `raw14` bit 1 — confirms `H` |
| **REL** | `raw14` bit 0 — confirms `Rel` |
| **Hz / %** | a candidate for `raw15` bit 1 |
| **LPF / low-pass** | another candidate for `raw15` bit 1 |
| let the battery run low, or nothing | `raw15` bits 3 / 0 — the two never displayed |

If you identify any of them, the only edit needed is the `flags` dict in
`ut61e_proto.decode_measurement()`.
