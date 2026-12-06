# Mode table (UT61E+, 22000 count)

Lookup key is `(frame[3] << 8) | frame[4]` — function code in the high
byte, range code (an ASCII digit) in the low byte.

Extracted automatically from the entry constructor at `CustomDmm.dll:0x100094d0`,
and regenerated from `tools/ut61e_proto.py` so the two cannot drift apart.

`full_scale` is only used to give an over-range (`OL`) reading a magnitude.

## Function codes

| Code | Mode |
|---|---|
| `0x00` | ACV |
| `0x01` | ACmV |
| `0x02` | DCV |
| `0x03` | DCmV |
| `0x04` | FREQ |
| `0x05` | Duty Cycle |
| `0x06` | RES |
| `0x07` | Short-Circuit |
| `0x08` | Diode |
| `0x09` | CAP |
| `0x0A` | Celsius |
| `0x0B` | Fahrenheit |
| `0x0C` | DCuA |
| `0x0D` | ACuA |
| `0x0E` | DCmA |
| `0x0F` | ACmA |
| `0x10` | DCA |
| `0x11` | ACA |
| `0x12` | hFE |
| `0x13` | Live |
| `0x14` | NCV |
| `0x15` | LozV |
| `0x16` | FREQ |
| `0x17` | Duty Cycle |
| `0x18` | LPF |
| `0x19` | AC+DC |

## Full table — 71 entries

| Key | Func | Range | Mode | Prefix | Unit | Full scale |
|---|---|---|---|---|---|---|
| `0x0030` | `0x00` | `0` | ACV | — | `V` | 2 |
| `0x0031` | `0x00` | `1` | ACV | — | `V` | 22 |
| `0x0032` | `0x00` | `2` | ACV | — | `V` | 220 |
| `0x0033` | `0x00` | `3` | ACV | — | `V` | 1000 |
| `0x0130` | `0x01` | `0` | ACmV | `m` | `V` | 220 |
| `0x0230` | `0x02` | `0` | DCV | — | `V` | 2 |
| `0x0231` | `0x02` | `1` | DCV | — | `V` | 22 |
| `0x0232` | `0x02` | `2` | DCV | — | `V` | 220 |
| `0x0233` | `0x02` | `3` | DCV | — | `V` | 1000 |
| `0x0330` | `0x03` | `0` | DCmV | `m` | `V` | 220 |
| `0x0430` | `0x04` | `0` | FREQ | — | `Hz` | 22 |
| `0x0431` | `0x04` | `1` | FREQ | — | `Hz` | 220 |
| `0x0432` | `0x04` | `2` | FREQ | `K` | `Hz` | 2 |
| `0x0433` | `0x04` | `3` | FREQ | `K` | `Hz` | 22 |
| `0x0434` | `0x04` | `4` | FREQ | `K` | `Hz` | 220 |
| `0x0435` | `0x04` | `5` | FREQ | `M` | `Hz` | 2 |
| `0x0436` | `0x04` | `6` | FREQ | `M` | `Hz` | 22 |
| `0x0437` | `0x04` | `7` | FREQ | `M` | `Hz` | 220 |
| `0x0530` | `0x05` | `0` | Duty Cycle | — | `%` | 999 |
| `0x0630` | `0x06` | `0` | RES | — | `Ohm` | 220 |
| `0x0631` | `0x06` | `1` | RES | `K` | `Ohm` | 2 |
| `0x0632` | `0x06` | `2` | RES | `K` | `Ohm` | 22 |
| `0x0633` | `0x06` | `3` | RES | `K` | `Ohm` | 220 |
| `0x0634` | `0x06` | `4` | RES | `M` | `Ohm` | 2 |
| `0x0635` | `0x06` | `5` | RES | `M` | `Ohm` | 22 |
| `0x0636` | `0x06` | `6` | RES | `M` | `Ohm` | 220 |
| `0x0730` | `0x07` | `0` | Short-Circuit | — | `Ohm` | 200 |
| `0x0830` | `0x08` | `0` | Diode | — | `V` | 2 |
| `0x0930` | `0x09` | `0` | CAP | `n` | `F` | 22 |
| `0x0931` | `0x09` | `1` | CAP | `n` | `F` | 220 |
| `0x0932` | `0x09` | `2` | CAP | `u` | `F` | 2 |
| `0x0933` | `0x09` | `3` | CAP | `u` | `F` | 22 |
| `0x0934` | `0x09` | `4` | CAP | `u` | `F` | 220 |
| `0x0935` | `0x09` | `5` | CAP | `m` | `F` | 2 |
| `0x0936` | `0x09` | `6` | CAP | `m` | `F` | 22 |
| `0x0937` | `0x09` | `7` | CAP | `m` | `F` | 220 |
| `0x0A31` | `0x0A` | `1` | Celsius | — | `degC` | 300 |
| `0x0B31` | `0x0B` | `1` | Fahrenheit | — | `degF` | 572 |
| `0x0C30` | `0x0C` | `0` | DCuA | `u` | `A` | 220 |
| `0x0C31` | `0x0C` | `1` | DCuA | `u` | `A` | 2200 |
| `0x0D30` | `0x0D` | `0` | ACuA | `u` | `A` | 220 |
| `0x0D31` | `0x0D` | `1` | ACuA | `u` | `A` | 2200 |
| `0x0E30` | `0x0E` | `0` | DCmA | `m` | `A` | 22 |
| `0x0E31` | `0x0E` | `1` | DCmA | `m` | `A` | 220 |
| `0x0F30` | `0x0F` | `0` | ACmA | `m` | `A` | 22 |
| `0x0F31` | `0x0F` | `1` | ACmA | `m` | `A` | 220 |
| `0x1030` | `0x10` | `0` | DCA | — | `A` | 2 |
| `0x1031` | `0x10` | `1` | DCA | — | `A` | 22 |
| `0x1130` | `0x11` | `0` | ACA | — | `A` | 2 |
| `0x1131` | `0x11` | `1` | ACA | — | `A` | 22 |
| `0x1230` | `0x12` | `0` | hFE | — | — | 6000 |
| `0x1330` | `0x13` | `0` | Live | — | — | 6000 |
| `0x1430` | `0x14` | `0` | NCV | — | — | 6000 |
| `0x1431` | `0x14` | `1` | NCV | — | — | 6000 |
| `0x1530` | `0x15` | `0` | LozV | — | `V` | 600 |
| `0x1531` | `0x15` | `1` | LozV | — | `V` | 1000 |
| `0x1630` | `0x16` | `0` | FREQ | — | `Hz` | 99 |
| `0x1631` | `0x16` | `1` | FREQ | — | `Hz` | 999 |
| `0x1632` | `0x16` | `2` | FREQ | `K` | `Hz` | 9 |
| `0x1633` | `0x16` | `3` | FREQ | `K` | `Hz` | 99 |
| `0x1634` | `0x16` | `4` | FREQ | `K` | `Hz` | 999 |
| `0x1635` | `0x16` | `5` | FREQ | `M` | `Hz` | 9 |
| `0x1730` | `0x17` | `0` | Duty Cycle | — | `%` | 999 |
| `0x1830` | `0x18` | `0` | LPF | — | `V` | 2 |
| `0x1831` | `0x18` | `1` | LPF | — | `V` | 22 |
| `0x1832` | `0x18` | `2` | LPF | — | `V` | 220 |
| `0x1833` | `0x18` | `3` | LPF | — | `V` | 1000 |
| `0x1930` | `0x19` | `0` | AC+DC | — | `V` | 2 |
| `0x1931` | `0x19` | `1` | AC+DC | — | `V` | 22 |
| `0x1932` | `0x19` | `2` | AC+DC | — | `V` | 220 |
| `0x1933` | `0x19` | `3` | AC+DC | — | `V` | 1000 |

## SI prefix multipliers

Read out of the `QMap` built at `CustomDmm.dll:0x100011f0`
(doubles at `0x1000e8d8` onward).

| Prefix | Multiplier |
|---|---|
| `p` | 1e-12 |
| `n` | 1e-09 |
| `u` | 1e-06 |
| `m` | 0.001 |
| *(none)* | 1 |
| `k` | 1000 |
| `K` | 1000 |
| `M` | 1e+06 |
| `G` | 1e+09 |
| `T` | 1e+12 |
