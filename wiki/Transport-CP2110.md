# Transport — the CP2110 cable

## It is not a COM port

The UT-D07A contains a **Silicon Labs CP2110**, which is a USB **HID**-class
USB-to-UART bridge (VID `0x10C4`, PID `0xEA80`). Unlike a CP2102/CP2104, it
enumerates as a HID device: Windows creates **no `COMx` port**, and `pyserial`
will never see it. You talk to it with raw HID reports.

That is also why this is not a `pyserial` problem in disguise — there is no
serial port to open.

## Data reports — the report ID *is* the byte count

UART traffic moves in numbered HID reports where the report ID equals the number
of payload bytes:

```
report 0x05 ,  b0 b1 b2 b3 b4          -> five bytes of UART data
report 0x13 ,  b0 … b18                -> nineteen bytes
```

Legal counts are 1…63. Anything outside that range is not a data report, and
must not be treated as payload — the old script's fallback of using the whole
64-byte buffer would have injected padding into the stream.

```python
def _pump(self):
    r = self.dev.read(64)
    if not r:
        return False
    n = r[0]
    self._rx += bytes(r[1:1 + n]) if 1 <= n <= 63 else bytes(r)
    return True
```

Writing follows the same rule — prefix the length, and split anything over 63
bytes across multiple reports:

```python
self.dev.write(bytes([len(chunk)]) + chunk)
```

## Feature reports (Silicon Labs AN434)

| ID | Bytes | Meaning |
|---|---|---|
| `0x41` | 1 | UART enable — `0` off, `1` on |
| `0x43` | 1 | Purge FIFOs — bitmask, `0x03` = transmit + receive |
| `0x50` | 8 | UART config — baud BE32, parity, flow, data bits, stop bits |

`0x50` layout, after the report-ID byte:

| Offset | Field | Encoding |
|---|---|---|
| 0–3 | Baud rate | big-endian `uint32` |
| 4 | Parity | 0 N, 1 O, 2 E, 3 M, 4 S |
| 5 | Flow control | 0 none, 1 hardware |
| 6 | Data bits | 0→5, 1→6, 2→7, 3→8 |
| 7 | Stop bits | 0→1, 1→2 |

This bench cable, read back unprompted:

```
0x50 -> 50 00 00 25 80 00 00 03 00
        baud 9600 | parity N | flow none | 8 data bits | 1 stop bit
0x41 -> 41 01                     UART already enabled
```

## Set the baud, not the framing

`UT61xP.exe` sets **9600** (`DeviceSelector::setBaudrate(0x2580)` at
`UT61xP.exe:0x004052fd`).

But note *how* `DeviceSelector.dll` applies it (`0x10004829`):

```asm
10004843  call  HidUart_GetUartConfig     ; read what the cable already has
1000486c  call  HidUart_SetUartConfig     ; write it back, baud replaced
10004884  call  HidUart_SetTimeouts
```

It reads the existing configuration and overrides **only** the baud rate, so a
cable programmed with different framing keeps working. `dmm_probe.py` does the
same:

```python
_, parity, flow, databits, stopbits = self.get_uart_config()
self.dev.send_feature_report(bytes([0x41, 0x00]))                    # disable
self.dev.send_feature_report(bytes([0x50]) + struct.pack('>I', baud)
                             + bytes([parity, flow, databits, stopbits]))
self.dev.send_feature_report(bytes([0x43, 0x03]))                    # purge
self.dev.send_feature_report(bytes([0x41, 0x01]))                    # enable
```

Hard-coding `8N1` here would silently stamp over a differently-programmed cable.

## One process at a time

Windows grants HID devices exclusively. **If `UT61xP.exe` is running, nothing
else can open the cable** — it will not even enumerate to a second process.
Close the UNI-T software first.

## Throughput

Each exchange is 6 bytes out and 19 bytes in. Measured on this hardware:

* ~20 polls/second sustained with `--interval 0.05`, 483/483 frames valid
* the meter's own display updates far slower, so polling faster than a few Hz
  mostly returns repeats

There is no flow control and no inter-frame delay requirement beyond waiting for
the reply.
