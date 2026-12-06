# Contributing

Thanks for looking. This tool talks to a real instrument, so a few rules matter
more than usual.

## 1. Safety

### Never send control commands casually

The meter accepts eleven control bytes (`0x41`, `0x42`, `0x46`–`0x4E`) that
correspond to front-panel buttons: Hold, Auto, Manual, Rel, Light, Max/Min, PEAK
Max/Min, Select, Hz %.

**These have been observed to lock the meter up until it is power-cycled.**

Worse, **you cannot tell from the wire that anything happened.** Every one of
them replies `AB CD 04 FF 00 02 7B` and the measurement frame is unchanged, but
the meter beeps and changes its display anyway.

* `--scan` must never send them. It lists them only.
* `--scan-control` must keep its typed-`yes` confirmation.
* Do not add a code path that fires them without explicit user intent.
* When probing, send **one byte at a time, with the meter in sight.**

The reading path is safe: command `0x5E` alone has run 483 consecutive polls at
~20 Hz with no ill effect, and normal logging only ever sends `0x5E`.

## 2. Principles the code is written to

1. **Never present an unverifiable reading as a measurement.** Every frame is
   checksum-checked. A reading that cannot be vouched for gets `valid=0` and a
   `reason`. It is never silently dropped, and never guessed at.
2. **Never destroy the evidence.** The raw display string and the full raw frame
   survive into the result dict and the CSV, even for rejected readings.
3. **Units are never ambiguous.** `value_si` is base units (V, A, Ω, F, Hz);
   `display` + `display_unit` are what the screen showed. Do not merge them.
4. **Mark the gaps; do not invent labels.** Unidentified flag bits are exposed
   raw as `raw14`/`raw15`/`raw16`. A wrong label is worse than no label.
5. **A reply is not evidence of no effect.** See §1.
6. **Probes must be side-effect free.** Anything named `--scan`, `--probe`,
   `--check` must be safe to run on someone's live instrument.
7. **Cite the binary.** Every protocol constant carries the address it came
   from. If you add one, cite it too.

## 3. House rules

* Keep the split: `tools/ut61e_proto.py` is protocol only (no I/O, no
  dependencies); `tools/dmm_probe.py` is transport and CLI.
* **Do not hard-code framing.** `Cp2110.configure()` reads the cable's stored
  config and replaces only the baud rate.
* **Do not split frames on timing.** They are self-delimiting: `AB CD` then a
  length byte.
* **Honour the HID report-ID rule in both directions.** A report ID outside
  1…63 is not a data report.
* **`MODES` is generated, not typed.** If you edit the table, regenerate
  `wiki/Mode-Table.md` from `ut61e_proto.MODES`.
* `decode_measurement()` accepts `None` (returns `reason='no reply'`). Keep that.
* No dependencies beyond `hidapi`.
* If you resolve an open question, update `ut61e_proto.py`, `FINDINGS.md` and
  the relevant wiki page in the same commit.
* Don't commit device serial numbers, local paths or CSV logs from your own
  bench (CSV files are git-ignored).

## 4. Verifying a change

No hardware needed for the decoder:

```python
import sys; sys.path.insert(0, 'tools')
import ut61e_proto as p

assert p.build_frame(0x5E) == bytes.fromhex('abcd035e01d9')

f = bytes.fromhex('abcd1010312020302e3030300000303430038b')
r = p.decode_measurement(f)
assert r['valid'] and r['mode'] == 'DCA' and r['value'] == 0.0

bad = bytearray(f); bad[7] ^= 0xFF
assert p.decode_measurement(bytes(bad))['reason'] == 'checksum mismatch'
assert p.decode_measurement(None)['reason'] == 'no reply'
```

With hardware, and safe to run (close `UT61xP.exe` first):

```
python tools/dmm_probe.py --once
python tools/dmm_probe.py --scan          # lists control cmds, sends none
```
