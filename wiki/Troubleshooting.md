# Troubleshooting

## "No CP2110 found (10C4:EA80)"

Either the cable is unplugged, or **`UT61xP.exe` has it open**. Windows grants
HID devices exclusively — while the UNI-T software is running the device will
not even enumerate to a second process. Close it and retry.

Check what's actually attached:

```python
import hid
for d in hid.enumerate():
    if d['vendor_id'] == 0x10C4:
        print(d)
```

Expected:

```
{'vendor_id': 4292, 'product_id': 60032, 'serial_number': '<your cable serial>',
 'manufacturer_string': 'Silicon Laboratories',
 'product_string': 'CP2110 HID USB-to-UART Bridge', ...}
```

If you see VID `0x1A86` / PID `0xE429` instead, you have the **CH9329** flavour
of the cable. The exe supports both (`setCh9329VID` / `setCh9329PID`), but
`dmm_probe.py` only implements the CP2110 path.

## "Found the CP2110 but cannot open it"

Same cause as above — something else holds the handle. Also check Task Manager
for a lingering `UT61xP.exe`.

## Nothing on a COM port / pyserial can't find it

There is no COM port. The CP2110 is a HID device by design. See
[Transport-CP2110](Transport-CP2110.md).

## "no reply" on every poll

In likelihood order:

1. **The optical head isn't seated** on the meter's IR window, or is on
   backwards. This is by far the most common cause once the software side works.
2. **The meter is off**, or has auto-powered-off.
3. Wrong baud. Confirm with `--scan`; the header line prints what the cable is
   actually configured to.
4. Wrong cable type (CH9329 — see above).

Note there is **no setting on the meter to enable data output**. The UT61E+
always answers a poll; there is no "RS232" annunciator to switch on.

## Readings come back with `valid=0`

Look at the `reason` column.

| Reason | Meaning |
|---|---|
| `checksum mismatch` | Frame corrupted in transit. Occasional single events are unremarkable; a steady stream means a bad optical coupling or a flaky cable. |
| `over-range` | The meter displayed `OL`. Not an error — the reading is genuinely off-scale. `value` holds ± full scale as a limit. |
| `unknown mode 0xNNNN` | A function/range pair not in the table. See below. |
| `short frame (N bytes, need 19)` | Truncated reply; usually a timeout firing mid-frame. Raise `--timeout`. |
| `unparseable display '…'` | The 7-character field wasn't a number. Capture the `raw_hex` and open an issue against the table. |
| `no reply` | The meter did not answer within the timeout. Raise `--timeout`. |

## "unknown mode 0xNNNN"

The 71-entry table covers every function/range pair in the UT61E+ table inside
`CustomDmm.dll`. If you hit an unknown key:

1. The meter is a different model. `CustomDmm.dll` also carries a 6000-count
   table (UT61B+) with identical names and prefixes but different full-scale
   values — only the full-scale column would need swapping.
2. Note the `func` and `range` from the error and add the entry to
   `MODES` in `tools/ut61e_proto.py`.

The decoder deliberately refuses to guess a unit for an unknown mode rather than
emitting a plausible-looking wrong number.

## Frames look shifted or garbled

`read_frame()` resynchronises by discarding bytes until it sees `AB CD`, then
trusts the length byte and verifies the checksum. If you have modified the
transport, make sure you are honouring the HID report-ID-is-length rule in both
directions — a report ID outside 1…63 is not a data report and its buffer must
not be appended wholesale.

## Can I press Hold / change range from the PC?

Yes — the eleven control bytes are recovered and named (see
[Protocol](Protocol.md)) — **but do this carefully.**

The meter replies `FF 00` to all of them and the measurement frame never
changes, so over the wire they look inert. They are not. On a real UT61E+ they
produce **beeps**, **display changes**, and sometimes a **complete lock-up
requiring a power cycle**. Which byte causes the hang is unknown.

`--scan-control` sends the whole set, but only after you type `yes`. Prefer
sending one byte at a time with the meter in front of you.

## My meter has gone unresponsive

If you sent control commands, that is almost certainly why. **Power-cycle it.**

The reading path (`0x5E`) alone has never done this — 483 consecutive polls at
20 Hz with no ill effect. Only the control bytes have been seen to hang it.

## Polling faster doesn't give more resolution

The meter's own conversion rate is a few readings per second. Above that you get
the same value repeated. ~20 Hz is achievable and stable, but it is not more
information.

## Sanity check without a meter

The decoder is pure and needs no hardware:

```python
import sys; sys.path.insert(0, 'tools')
import ut61e_proto as p

assert p.build_frame(0x5E) == bytes.fromhex('abcd035e01d9')

f = bytes.fromhex('abcd1010312020302e3030300000303430038b')
r = p.decode_measurement(f)
assert r['valid'] and r['mode'] == 'DCA' and r['value'] == 0.0

bad = bytearray(f); bad[7] ^= 0xFF
assert p.decode_measurement(bytes(bad))['reason'] == 'checksum mismatch'
print('ok')
```
