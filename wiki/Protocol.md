# Protocol

## Request / response, never streaming

The UT61E+ sends **exactly one frame per request frame it receives**, and
nothing otherwise. A passive listener will sit silent forever at any baud rate.
This is the single fact that makes or breaks a client.

The official software is built around this: `CustomDmm.dll` contains
`CommandPool`, `CommandPoolThread` and a `nextCommand(Command*)` signal, and the
exe's slot for it pulls a `QByteArray` out of the command and hands it to
`DeviceSelector::write()`.

## Framing

Built at `CustomDmm.dll:0x10002480`, verified on receive at `0x10002540`.
Both directions use the same shape.

```
  AB   CD   len   payload …   cksum_hi   cksum_lo
  └────┬───┘  │                └────┬───┘
   preamble   │                 16-bit sum
              └── len(payload) + 2
```

* **`len` counts the payload plus the two checksum bytes.** The whole frame is
  therefore `len + 3` bytes. The receiver reads `frame[2]`, adds 3, and knows
  exactly how much to expect — frames are self-delimiting, so **do not** try to
  split them on inter-byte silence.
* **Checksum** is the 16-bit sum of every byte from `AB` up to and including the
  last payload byte, transmitted big-endian, no carry folding, no complement.

```python
body   = bytes([0xAB, 0xCD, len(payload) + 2]) + payload
cksum  = sum(body) & 0xFFFF
frame  = body + bytes([cksum >> 8, cksum & 0xFF])
```

## Commands

**A UT61E+ implements exactly one command.**

| Payload | Full frame | Reply |
|---|---|---|
| `0x5E` read measurement | `AB CD 03 5E 01 D9` | 19-byte measurement frame |
| anything else | — | `AB CD 04 FF 00 02 7B` |

`FF 00` is the meter's "I don't know that command" payload. Note it is a
*well-formed, correctly checksummed* frame, so treat it as a reply, not noise.

### Control commands — handle with care

The official UI has a command toolbar — Select, Manual, Auto, Rel, Hz %, Hold,
Light, PEAK Max/Min, Exit PEAK Max/Min, Max/Min, Exit Max/Min. It is one
`QActionGroup` handled by `slotActionGroupTriggered(QAction*)`, and each action
carries its command byte as `QAction::setData(int)`
(`UT61xP.exe:0x00405633` onward, labels from `retranslateUi` at `0x00407447`):

| Byte | Action | Byte | Action |
|---|---|---|---|
| `0x41` | Max/Min | `0x4A` | Hold |
| `0x42` | Exit Max/Min | `0x4B` | Light |
| `0x46` | Manual | `0x4C` | Select |
| `0x47` | Auto | `0x4D` | PEAK Max/Min |
| `0x48` | Rel | `0x4E` | Exit PEAK Max/Min |
| `0x49` | Hz % | | |

> ### These work, and they can lock the meter up
>
> All eleven were sent to a real UT61E+. All eleven replied
> `AB CD 04 FF 00 02 7B` and the measurement frame never changed — which is
> **not** the same as having had no effect.
>
> Watching the instrument rather than the data, its owner saw it **beep**,
> **change what it displayed**, and sometimes **lock up completely until
> power-cycled**.
>
> `FF 00` is a generic acknowledgement. The side effect is invisible over the
> wire: the frames cannot distinguish "ignored" from "acted on" from "hung".
>
> **Which byte hangs it is unknown** — they were sent as a batch, and finding
> out means hanging the meter again. Treat all eleven as capable of it.

Send them only deliberately, one at a time, with the meter in sight, expecting
that you may need to power-cycle it.

`dmm_probe.py --scan` lists them and sends nothing. `--scan-control` sends them
only after you type `yes` at a prompt.

`UT61xP.exe` drives the whole UT61x+ family from one binary, so behaviour likely
differs by model.

## The measurement reply

Always 19 bytes. Decoder at `CustomDmm.dll:0x10007d50`.

```
index   0  1  2 | 3     4    | 5  6  7  8  9 10 11 | 12 13 | 14 15 16 | 17 18
        AB CD ln| func  rng  |  7 ASCII chars      | unused| flags    | cksum
```

Real capture, meter on DC current, 22 A range, leads open:

```
ab cd 10 10 31 20 20 30 2e 30 30 30 00 00 30 34 30 03 8b
         │  │  │  └──────────┬─────────┘  │  │  └┬┘  └─┬─┘
         │  │  │       "  0.000"          │  │   │     └── checksum 0x038B
         │  │  │                          │  │   └──────── flags "040"
         │  │  └── range '1'              │  └──────────── [13] unused
         │  └───── func 0x10 = DCA        └─────────────── [12] unused
         └──────── len 0x10 -> 16 + 3 = 19 bytes total
```

### Fields

| Bytes | Meaning |
|---|---|
| `[3]` | Function code — see [Mode-Table](Mode-Table.md) |
| `[4]` | Range code, ASCII `'0'`…`'7'` |
| `[5..11]` | **The reading: 7 ASCII characters with the decimal point already placed.** Read verbatim as `fromLatin1(frame.data() + 5, 7)`. Space-padded on the left. |
| `[12]`, `[13]` | Never read by the official decoder. `[13]` does vary between readings; its purpose is unknown and unused. |
| `[14]`, `[15]`, `[16]` | Flag nibbles — see [Flags](Flags.md) |
| `[17]`, `[18]` | Checksum, big-endian |

The only pointer arithmetic performed on the frame body anywhere in the DLL is
`data() + 5`, which is how we know `[12]` and `[13]` are genuinely unused rather
than merely undocumented.

### Over-range

Not a flag bit — it is in the text. The classifier at `CustomDmm.dll:0x100026a0`
takes the same 7 characters and searches for `"O"`, then `"L"`. A leading `-`
makes it negative over-range.

The official UI then shows ± that range's full scale. That is a **limit, not a
measurement**, so `dmm_probe.py` reports it with `valid=0`, `overload=1` and the
magnitude filled in, rather than passing it off as a reading.

### Getting a number out of it

```python
value_si = float(frame[5:12].decode('latin1').strip()) * PREFIX[prefix]
```

where `prefix` comes from the mode table, not from the frame. `0x1031` is
`DCA` with no prefix and unit `A`; `0x0130` is `ACmV` with prefix `m` and unit
`V`, so a display of `8.19` becomes `0.00819 V`.
