# UNI-T UT61E+ — protocol reverse-engineering findings

**Date:** 2026-09-01
**Target:** UNI-T UT61E+ digital multimeter + UT-D07A optical/USB cable
**Reference software:** `C:\Program Files (x86)\UT61E+` (UT61xP.exe v2.00, 2022-04-26)
**Status:** Solved and verified live — 483/483 valid readings at ~20 Hz over 25 s, zero checksum failures.

---

## 1. The problem, and the actual root cause

The bench script `dmm_probe.py` opened the cable, configured the UART, and waited.
The meter never sent a byte, at any baud rate.

**Root cause: the UT61E+ does not stream. It is a request/response device.**
It emits exactly one frame per request frame it receives, and nothing at all
otherwise. The original script had no transmit path, so no amount of baud-rate
or framing guessing could ever have worked.

Two secondary faults would have broken it even after that was fixed:

| # | Fault | Evidence |
|---|---|---|
| 1 | **Listen-only.** No request was ever sent. | `CustomDmm.dll` is built around `CommandPool` / `CommandPoolThread` / `nextCommand(Command*)`; `DeviceSelector.dll` exports `write()` which the UI calls every poll cycle. |
| 2 | **Baud 115200**, documented in the script as "the cable's factory default". It is not. | `UT61xP.exe:0x004052fd` → `DeviceSelector::setBaudrate(0x2580)` = **9600**. The cable's own stored CP2110 config (HID feature report `0x50`) also reads 9600 8N1. |
| 3 | **Forced framing.** The script overwrote data bits / parity / flow / stop from its CLI args. | The official software calls `HidUart_GetUartConfig` first, then `HidUart_SetUartConfig` replacing **only** the baud rate (`DeviceSelector.dll:0x1000484d`). |

---

## 2. How the official software talks to the meter

```
UT61xP.exe
  └── DeviceSelector.dll        picks CH9329 (VID 1A86 / PID E429) or CP2110 (10C4 / EA80)
        └── SLABHIDtoUART.dll   HidUart_Open / SetUartConfig / Read / Write
  └── Lib\CustomDmm.dll         framing, checksum, command pool, payload decode
  └── Lib\CP2110.dll            an unused-in-this-path Qt wrapper over the same SLAB API
```

Configuration written by the exe (`UT61xP.exe:0x00405250`):

| Setter | Value |
|---|---|
| `setCh9329VID` | `0x1A86` |
| `setCh9329PID` | `0xE429` |
| `setCp2110VID` | `0x10C4` |
| `setCp2110PID` | `0xEA80` |
| `setBaudrate` | `0x2580` = **9600** |
| `setReadTimeout` | 100 ms |
| `setWriteTimeout` | 100 ms |

---

## 3. Transport — CP2110 is HID, not a COM port

The CP2110 is a USB **HID** bridge. No `COMx` device is created, so `pyserial`
cannot see it. UART bytes travel in numbered HID reports where **the report ID
is the byte count** — report `0x05` carries five bytes of UART data.

Feature reports used (Silicon Labs AN434):

| ID | Bytes | Meaning |
|---|---|---|
| `0x41` | 1 | UART enable — `0` off, `1` on |
| `0x43` | 1 | Purge FIFOs — bitmask, `0x03` = both |
| `0x50` | 8 | UART config — baud BE32, parity, flow, data bits, stop bits |

This bench cable reports, unprompted:

```
0x50 -> 50 00 00 25 80 00 00 03 00
        baud 9600 | parity N | flow none | 8 data bits | 1 stop bit
```

Windows hands a HID device to **one process at a time**. If `UT61xP.exe` is
running, nothing else can open the cable.

---

## 4. Frame format

Built at `CustomDmm.dll:0x10002480`, verified at `0x10002540`.

```
AB CD <len> <payload …> <cksum_hi> <cksum_lo>
```

* `len` = `len(payload) + 2` — so the whole frame is `len + 3` bytes.
* `cksum` = 16-bit sum of **every byte from `AB` up to the last payload byte**, big-endian.

The receive path applies exactly the same rule, so frames are self-delimiting.
No timing-based packet splitting is needed or correct.

### Commands

`CustomDmm.dll` builds three payloads directly (`0x5E`, `0x4A`, `0x46`) and also
exposes a generic "send this payload" entry at `0x10008650`. The command
toolbar's bytes come through that generic path from the exe — see §5a.

| Payload | Frame | UT61E+ response |
|---|---|---|
| `0x5E` | `AB CD 03 5E 01 D9` | **14-byte measurement payload** |
| anything else tried | — | `AB CD 04 FF 00 02 7B` — unsupported |

---

## 5. Measurement payload

Decoder at `CustomDmm.dll:0x10007d50`. A reply is always 19 bytes.

```
offset  0  1  2 | 3     4     5  6  7  8  9 10 11 | 12 13 | 14 15 16 | 17 18
        AB CD ln| func  rng   <-- 7 ASCII chars -->| ?  ?  | flags    | cksum

example ab cd 10 10    31    20 20 30 2e 30 30 30    00 00   30 34 30   03 8b
                DCA   '1'          "  0.000"                            = 0.000 A
```

| Bytes | Meaning |
|---|---|
| `[3]` | Function code |
| `[4]` | Range code, ASCII `'0'`…`'7'` |
| `[5..11]` | The reading, **7 ASCII characters, decimal point already placed**. Read as `fromLatin1(frame.data() + 5, 7)`. |
| `[12]`, `[13]` | **Never read by the official decoder.** Confirmed: the only pointer arithmetic on the frame body anywhere in the DLL is `data() + 5`. `[13]` does change between readings; its meaning is unknown and unused. |
| `[14]`, `[15]`, `[16]` | Flag nibbles — see §7 |
| `[17]`, `[18]` | Checksum |

**Over-range** is signalled in the text itself: the classifier at `0x100026a0`
takes the same 7 characters and searches for `"O"` then `"L"`. A leading `-`
makes it negative over-range. The official UI then displays ± the range's full
scale, which is a limit, not a measurement.

`(frame[3] << 8) | frame[4]` is the lookup key into the mode table.

---

## 5a. Control commands — and why they don't work here

The official UI's command toolbar (Select, Manual, Auto, Rel, Hz %, Hold, Light,
PEAK Max/Min, Exit PEAK Max/Min, Max/Min, Exit Max/Min) is a single
`QActionGroup` wired to one slot, `slotActionGroupTriggered(QAction*)`. Each
action carries its command byte as `QAction::setData(int)`, assigned at
`UT61xP.exe:0x00405633` onward and matched to its label through `retranslateUi`
at `0x00407447`:

| Byte | Action | Byte | Action |
|---|---|---|---|
| `0x41` | Max/Min | `0x4A` | Hold |
| `0x42` | Exit Max/Min | `0x4B` | Light |
| `0x46` | Manual | `0x4C` | Select |
| `0x47` | Auto | `0x4D` | PEAK Max/Min |
| `0x48` | Rel | `0x4E` | Exit PEAK Max/Min |
| `0x49` | Hz % | | |

### These commands work, and they can hang the meter

All eleven were sent to a real UT61E+. Every one replied `AB CD 04 FF 00 02 7B`
and **the polled measurement frame never changed**, which led to a first
conclusion that they were refused and that the link was read-only.

**That conclusion was wrong.** The meter's owner, watching the instrument rather
than the data, reported that during those tests it **beeped**, **changed what it
displayed**, and on some occasions **locked up completely, needing a power cycle
to recover**.

So `FF 00` is a generic acknowledgement that says nothing about what the meter
then did. The effect is **invisible over the wire** — the frames give you no way
to tell "ignored" from "acted on" from "hung". The only instrument that can tell
you is the meter itself.

**Which byte causes the lock-up is not known.** They were sent as a batch, and
narrowing it down means deliberately hanging the instrument again. Treat all
eleven as capable of it.

Two lessons, both now enforced by the tool:

* **A reply is not evidence of no effect.** Reading "device answered X" as
  "device did nothing" is only valid if you can observe the device — and here
  you cannot.
* **A probe must not have side effects.** `--scan` originally fired every
  command byte found in the binary, `Hold` and `Manual` included, so something
  advertised as a read-only probe was pressing buttons on someone's instrument.
  `--scan` now lists them and sends nothing; `--scan-control` sends them only
  after a typed `yes`.

`UT61xP.exe` drives the whole UT61x+ family from one binary, so behaviour very
likely differs by model.

---

## 6. Mode table

`CustomDmm.dll` carries **two** tables, built by the entry constructor at
`0x100094d0`, 132 entries total. They agree on every name, SI prefix and unit,
and differ only in full scale:

* a 6000-count table (6 / 60 / 600 / 1000) — the UT61B+
* a **22000-count table (2 / 22 / 220 / 1000) — the UT61E+**, used here

Full table: [`wiki/Mode-Table.md`](wiki/Mode-Table.md).

Function codes:

| Code | Mode | Code | Mode |
|---|---|---|---|
| `0x00` | ACV | `0x0D` | ACuA |
| `0x01` | ACmV | `0x0E` | DCmA |
| `0x02` | DCV | `0x0F` | ACmA |
| `0x03` | DCmV | `0x10` | DCA |
| `0x04` | FREQ | `0x11` | ACA |
| `0x05` | Duty Cycle | `0x12` | hFE |
| `0x06` | RES | `0x13` | Live |
| `0x07` | Short-Circuit (continuity) | `0x14` | NCV |
| `0x08` | Diode | `0x15` | LozV |
| `0x09` | CAP | `0x16` | FREQ (second flavour) |
| `0x0A` | Celsius | `0x17` | Duty Cycle (second flavour) |
| `0x0B` | Fahrenheit \* | `0x18` | LPF |
| `0x0C` | DCuA | `0x19` | AC+DC |

\* The DLL reuses the literal `"Celsius"` for `0x0B`, but its full scale is 572,
which is 300 °C expressed in °F. Labelled `Fahrenheit` here on that basis.

### SI prefix multipliers

From the `QMap` built at `CustomDmm.dll:0x100011f0`; the doubles live at
`0x1000e8d8` onward and were read directly out of `.rdata`:

| Prefix | Multiplier | | Prefix | Multiplier |
|---|---|---|---|---|
| `p` | 1e-12 | | `k` / `K` | 1e3 |
| `n` | 1e-9 | | `M` | 1e6 |
| `u` | 1e-6 | | `G` | 1e9 |
| `m` | 1e-3 | | `T` | 1e12 |
| *(empty)* / space | 1 | | | |

---

## 7. Flag bits

Bytes `[14]`–`[16]` arrive as ASCII digits, so **the flags are the low nibble**
(`byte & 0x0F`).

Names were recovered by following each bit through the decoder into a `DmmData`
member, then into the label the exe renders it with:

| Byte | Bit | `DmmData` | UI | Meaning |
|---|---|---|---|---|
| `[14]` | 3 | `+0x34` (string) | `"MAX"` | MAX hold |
| `[14]` | 2 | `+0x34` (string) | `"MIN"` | MIN hold |
| `[14]` | 1 | `+0x38` | `"H"` @ `0x004033a3` | **HOLD** |
| `[14]` | 0 | `+0x39` | `"Rel"` @ `0x00403482` | **REL** |
| `[15]` | 3 | `+0x3a` | — | **stored, never displayed** |
| `[15]` | 2 | `+0x3b` | `"AUTO"` @ `0x0040363b` | **manual range** — the UI prints `AUTO` when this bit is **clear** |
| `[15]` | 1 | `+0x3c` | `QWidget::setVisible` @ `0x004036ad` | toggles one widget; which one is not identifiable from the binary |
| `[15]` | 0 | `+0x3d` | — | **stored, never displayed** |
| `[16]` | 2 | `+0x40` (string) | `"P-MAX"` | peak max |
| `[16]` | 1 | `+0x40` (string) | `"P-MIN"` | peak min |
| `[16]` | 3 | — | `"AC"` / `"DC"` | **only meaningful for function `0x19` (AC+DC)** |

`+0x3a` and `+0x3d` have setters in the exe (`0x0040ced4`, `0x0040cf34`) but
**no getter anywhere in it** — the official software parses those two bits and
never shows them.

### Corroboration for the AUTO bit

Three independent pieces of evidence agree that the bit set means *manual*:

1. The branch structure below.
2. The official UI screenshot shows **no `AUTO` annunciator** while the bit was
   set on this meter.
3. The meter sat on the **22 A** range with a 0.000 A input. An auto-ranging
   meter would have selected the 2 A range. The screenshot's Record table
   independently shows `Range 22` for the same mode — which also confirms that
   the mode table's third column is the range's full scale, exactly as decoded.

Sending `0x47` (Auto) would have been definitive. It was sent, and the range
flag did not move — but §5a explains why that proves nothing: control commands
have effects the frames do not show. So this stays corroborated, not proven.

The derivation:

```asm
0040363b  call 0x40ce40      ; al = flag (frame[15] bit2)
00403640  test al, al
00403642  jne  0x403658      ; set   -> label = ""
00403644  cmp  bl, 7         ; continuity
00403649  cmp  bl, 8         ; diode
0040364e  mov  edx, "AUTO"   ; clear -> label = "AUTO"
00403653  cmp  bl, 0x14      ; NCV   -> label = ""
```

Pressing **RANGE** on the meter by hand and watching `raw15` would settle it —
see [`wiki/Flags.md`](wiki/Flags.md).

---

## 8. Verification performed

| Test | Result |
|---|---|
| `--scan`, all three commands | `0x5E` answered with a valid 19-byte frame; `0x4A` / `0x46` rejected with `FF 00` |
| Decoder vs. two different meter modes | `DCA` 22 A range and `ACmV` both decoded correctly, unprompted |
| Sustained polling, 25 s @ 20 Hz | **483 frames, 483 valid, 0 checksum failures, 0 desyncs**, all 19 bytes |
| Corrupted frame injection | Rejected with `reason = "checksum mismatch"`, not silently accepted |
| Frame-length self-consistency | `frame_length()` = 19 = actual, on every captured frame |
| All 11 control commands sent | All replied `FF 00` with no change in the frames — **but the meter beeped, changed its display, and sometimes hung.** See §5a |
| Unlisted bytes `0x45`, `0x4F` | Same `FF 00` — the refusal is generic |
| `decode_measurement(None)` | Returns `valid=0`, `reason="no reply"` instead of raising |
| Decoder across four modes | `DCA`, `ACA`, `ACmV`, `ACV` all decoded correctly as the dial moved |

---

## 9. Open items

1. **`frame[15]` bit 1** drives some widget's visibility, and **bits 3 and 0**
   are parsed but never rendered. Exposed raw as `raw15` rather than guessed at.
   Identifying them is a one-minute job with the meter in hand — procedure in
   [`wiki/Flags.md`](wiki/Flags.md).
2. **The AUTO polarity** is corroborated three ways (§7) but not proven. The
   command that would prove it (`0x47` Auto) cannot be trusted to have done
   nothing just because the frames did not change (§5a). One press of **RANGE**
   on the meter settles it safely.
3. **Which control byte hangs the meter**, and what each one actually does.
   Establishing this means deliberately locking up an instrument, so it is left
   undone rather than guessed at.
4. **How the control commands behave on a sibling model** (UT61B+ and friends
   share this binary). Bytes are recorded and named; only hardware is missing.

---

## 10. Tooling used

Static analysis only — no debugger, no USB capture:

* PE section/import parsing and Capstone x86 disassembly (throwaway scripts)
* String-literal cross-referencing to name the mode table and the flag labels
* Automated extraction of all 132 mode-table entries from the constructor
  call sites, rather than transcribing them by hand

Everything above is cited to an address in a shipped binary. Nothing is guessed;
where something could not be determined it is marked as such.
