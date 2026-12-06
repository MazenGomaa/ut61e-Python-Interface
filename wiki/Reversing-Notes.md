# Reversing notes

How the protocol was recovered, so it can be re-checked or extended to another
UNI-T model. Static analysis only — no debugger, no USB capture, no patching.

## The binaries

`C:\Program Files (x86)\UT61E+`, UT61xP.exe v2.00 (2022-04-26), 32-bit, Qt 5.

| File | Role |
|---|---|
| `UT61xP.exe` | UI; owns the command pool slot and the DeviceSelector config |
| `DeviceSelector.dll` | Picks CH9329 vs CP2110; **statically imports `SLABHIDtoUART`** — this is the real transport |
| `Lib\CustomDmm.dll` | Framing, checksum, command construction, mode table, payload decode |
| `Lib\CP2110.dll` | A Qt wrapper resolving the same SLAB entry points via `QLibrary::resolve` — not on the active path |
| `SLABHIDtoUART.dll`, `SLABHIDDevice.dll` | Silicon Labs' own HID-to-UART library |

`options.xml` beside the exe names the model (`UT61E+`) and the UI's sample rate.

## The trail

**1 — Strings first.** `CustomDmm.dll` gave the whole shape away before a single
instruction was disassembled:

```
CommandPoolThread          nextCommand(Command*)        CommandPool
ACV  ACmV  DCV  DCmV  FREQ  Duty Cycle  RES  Short-Circuit  Diode  CAP
Celsius  DCuA  ACuA  DCmA  ACmA  DCA  ACA  hFE  Live  NCV  LozV  LPF  AC+DC
P-MAX  P-MIN  MAX  MIN  O  L  -
```

A *command pool* in a device driver means polling. That single word is what
identified the root cause.

**2 — Baud.** Scanning the exe's disassembly for common baud constants found one
hit, `0x2580`, inside a run of setter calls. Resolving the import thunks named
them:

```
0041ba2c  jmp [0x436000]   ?setBaudrate@DeviceSelector@@QAEXABI@Z
0041ba14  jmp [0x43600c]   ?setCh9329VID@DeviceSelector@@QAEXABG@Z
0041ba20  jmp [0x436014]   ?setCp2110VID@DeviceSelector@@QAEXABG@Z
0041ba3e  jmp [0x436024]   ?write@DeviceSelector@@QAEXPBEH@Z
```

The presence of `write()` confirmed the polling design independently.

**3 — Framing.** The single-byte `QByteArray::append` sites in `CustomDmm.dll`
were the command payloads (`0x5E`, `0x4A`, `0x46`); the function that appends
`-0x55` and `-0x33` (= `0xAB`, `0xCD`) then a length then a running sum was the
frame builder at `0x10002480`. Its mirror at `0x10002540` verifies incoming
frames the same way.

**4 — First contact.** With framing in hand, `AB CD 03 5E 01 D9` was sent to the
real meter and it answered immediately. Everything after this point was checked
against live hardware as well as the binary.

**5 — Payload layout.** The decoder at `0x10007d50` indexes `at(3)` and `at(4)`,
then does `data() + 5` with length 7 for the reading. Grepping every
`data@QByteArray` call site in the DLL showed **`add eax, 5` and nothing else** —
which is how we know bytes 12 and 13 are genuinely unused.

**6 — Mode table.** 132 entries built by repeated calls to a constructor at
`0x100094d0`. Rather than transcribing them, a script walked the disassembly,
pulled the three integer arguments from the `push` sequence before each call and
the string literals from the `QString` constructions before that. Two gotchas:

* arguments are pushed right-to-left, so the *last* push is the first argument;
* later entries use `QString(const char*)` with the `push` two or three
  instructions before the `call`, not immediately before it.

Both produced silently wrong output at first — the sanity check was that the
full-scale values had to line up as `2 / 22 / 220 / 1000`.

**7 — Flag names.** Each flag bit is stored via a one-line setter into a
`DmmData` member. `DmmData` has no vtable, so the exe addresses the same members
by raw offset, and its accessors are equally trivial:

```
CustomDmm 0x10008ca0   mov byte ptr [ecx + 0x38], al     <- frame[14] bit 1
exe       0x0040ce30   mov al, byte ptr [ecx + 0x38]
exe       0x004033a3   call 0x40ce30 ; then setText("H")
```

Following that chain named `HOLD`, `REL`, `AUTO`, `MAX`, `MIN`, `P-MAX`,
`P-MIN`. Two members (`+0x3a`, `+0x3d`) have setters but no getter anywhere in
the exe — the software parses those bits and never displays them.

**8 — Control commands.** A screenshot of the running UI showed a command
toolbar (Hold, Auto, Manual, Light, …) that the DLL's three payloads could not
account for. `CustomDmm.dll` turned out to expose a generic "send this payload"
entry at `0x10008650`, and the bytes come from the exe: the toolbar is one
`QActionGroup` whose every action carries its command byte as
`QAction::setData(int)`, assigned at `UT61xP.exe:0x00405633` and matched to its
label through `retranslateUi`. All eleven were then sent to the meter, which
replied `FF 00` to each with no change in the measurement frame — from which I
wrongly concluded they were refused. See the method note below.

Two traps here, both of which produced wrong answers first:

* In `retranslateUi` the `tr()` result is pushed and applied to the action named
  in the *following* block, so a naive pairing is off by one throughout.
* The `setData` values look sequential (`0x46, 0x47, 0x48…`) but the Ui offsets
  are not (`0x78` sits between `0x64` and `0x68`), so the order must be read
  from the code rather than assumed.

**9 — Prefix multipliers.** `0x10009910` looks a prefix string up in a `QMap`
built at `0x100011f0`; the `double` constants were read straight out of `.rdata`
at `0x1000e8d8` onward: `1e-12, 1e-9, 1e-6, 1e-3, 1, 1e3, 1e6, 1e9, 1e12`.

## Method notes

* **A screenshot is evidence too.** The UI screenshot did three things static
  analysis had not: it revealed a control-command set the DLL alone did not
  explain, it corroborated the `AUTO` polarity (no annunciator while the bit was
  set), and its Record table's `Range 22` column independently confirmed that
  the mode table's third field is the range full scale.
* **Two independent sources for every claim.** Baud came from both the exe's
  `setBaudrate` and the cable's own stored config. The payload layout came from
  the decoder and from live frames in two different meter modes.
* **Generate, don't transcribe.** The mode table is produced by a script and
  regenerated into [Mode-Table](Mode-Table.md) from the shipped Python, so the
  documentation cannot drift from the code.
* **Mark the gaps.** Three bits could not be identified. They are exposed raw
  rather than given plausible names — a wrong label in a decoder is worse than
  no label, because it will be believed.
* **A reply is not evidence of no effect — this one I got wrong.** The eleven
  control commands all answered `FF 00` with no change in the measurement
  frame, and I wrote that up as "refused, the link is read-only". The meter's
  owner then reported that it had been beeping, changing its display and
  occasionally locking up during those very tests. The side effect was real and
  simply not observable through the one channel I was watching. Absence of
  evidence in the only channel you can see is not evidence of absence — and a
  probe should never have been firing those bytes in the first place.

## Extending to another UNI-T model

Most of the work is already done. `CustomDmm.dll` is shared across the `+`
series and already contains the 6000-count (UT61B+) table alongside the
22000-count one. To port:

1. Check the model's `options.xml` and confirm which table applies.
2. Swap the `full_scale` column in `MODES`; names, prefixes and units are
   identical between the two tables.
3. The eleven control commands are named but poorly understood: a UT61E+
   answers `FF 00` to all of them while still acting on them, sometimes hanging.
   If you probe them on another model, do it one byte at a time, watching the
   instrument, and expect to power-cycle it.
