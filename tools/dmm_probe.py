#!/usr/bin/env python3
"""
Read a UNI-T UT61E+ over a UT-D07A cable (Silicon Labs CP2110), and log it.

    python tools/dmm_probe.py                  live decoded readings
    python tools/dmm_probe.py --csv run.csv    also append to a CSV
    python tools/dmm_probe.py --once           one reading, then exit
    python tools/dmm_probe.py --raw            show raw frames (debugging)
    python tools/dmm_probe.py --scan           probe, and list control commands

THE METER DOES NOT STREAM.  It transmits nothing until it is polled, which is
why a passive listener sits silent forever no matter what baud rate it tries.
Each reading costs one request frame.  The protocol, and where every constant
in it came from, is documented in ut61e_proto.py.

The CP2110 is a USB *HID* bridge, not a virtual COM port, so no COMx device is
created and pyserial cannot see it.  Windows hands a HID device to one process
at a time: if the UNI-T software (UT61xP.exe) is running, this script cannot
open the cable.  Close it first.

Requires:  python -m pip install hidapi


===========================================================================
WHY THE PREVIOUS VERSION OF THIS FILE NEVER PRINTED ANYTHING
===========================================================================

The old script opened the CP2110 correctly, configured the UART correctly for
what it was told to do, and then sat in a read loop waiting for the meter to
say something.  It never did.  The loop was not broken; the premise was.

Three separate faults, in order of importance:

1.  IT ONLY EVER LISTENED.  This was the real bug and it was fatal on its own.
    The UT61E+ is a request/response device: it sends exactly one frame per
    request frame it receives, and nothing at all otherwise.  The old script
    contained no transmit path whatsoever, so no baud rate, framing, or
    timeout would ever have made it work.  Verified against the official
    software, whose CustomDmm.dll is built around a "CommandPool" /
    "CommandPoolThread" / "nextCommand(Command*)" polling design, and whose
    DeviceSelector.dll exports a write() the UI calls on every cycle.

    FIX: send AB CD 03 5E 01 D9 and read the reply.  See poll_once().

2.  WRONG BAUD RATE.  The old default was 115200, described in its own
    docstring as "the cable's factory default".  It is not.  UT61xP.exe calls
    DeviceSelector::setBaudrate(9600) -- the constant 0x2580 is visible at
    UT61xP.exe:0x004052fd -- and reading this cable's own stored CP2110
    configuration over HID feature report 0x50 returns 9600 8N1 as well.
    This alone would have produced garbage even once transmitting was added.

    FIX: DEFAULT_BAUD = 9600, overridable with --baud.

3.  IT FORCED THE FRAMING.  The old script wrote a full UART config report
    from its own command-line arguments, overwriting data bits, parity, flow
    control and stop bits.  The official software deliberately does not: it
    calls HidUart_GetUartConfig first and then HidUart_SetUartConfig with only
    the baud rate replaced, so a cable programmed differently keeps working.

    FIX: Cp2110.configure() reads the existing config and changes baud only.

Smaller things that were also wrong or missing:

  * The old gap-based packet splitter (0.15 s of silence = end of packet) was
    guesswork.  Frames are self-delimiting -- AB CD then a length byte -- so
    read_frame() uses the length and verifies the trailing checksum instead of
    inferring boundaries from timing.
  * There was no decoder at all; output was raw hex.  Readings are now decoded
    to a mode, a value and a unit, with the raw frame still available via
    --raw and still stored in the CSV.
  * Nothing validated the reply.  Every frame is now checksum-checked, and a
    reading that cannot be vouched for is reported with valid=0 and a reason
    rather than being silently dropped or, worse, passed off as a measurement.
  * dev.read(64) treated a report whose ID was out of range as if the whole
    64-byte buffer were payload, which would have injected padding bytes into
    the stream.  _pump() now only ever trusts a 1..63 byte count.

Two later corrections worth recording, because both were faults in the
REPLACEMENT rather than in the original:

  * --scan initially fired every command byte found in the official software.
    Two of those (0x46 Manual, 0x4A Hold) are front-panel actions, not queries,
    so a command advertised as a read-only probe was pressing buttons on the
    instrument.  Control commands are now listed by --scan and sent only with
    an explicit --scan-control plus a typed confirmation.

  * Those commands were then documented as "refused, this link is read-only",
    on the evidence that they all replied FF 00 and the measurement frame never
    changed.  That was wrong.  Watching the instrument instead of the data, its
    owner saw it beep, change its display, and sometimes lock up completely
    until power-cycled.  The lesson is in the tool now: a reply is not evidence
    of no effect, and side effects here are invisible over the wire.  See the
    CONTROL_COMMANDS warning in ut61e_proto.py.
"""
import argparse
import csv
import struct
import sys
import time

try:
    import hid
except ImportError:
    sys.exit('hidapi missing:  python -m pip install hidapi')

import ut61e_proto as proto

VID, PID = 0x10C4, 0xEA80

# CP2110 HID feature report IDs (Silicon Labs AN434).
REPORT_UART_ENABLE = 0x41
REPORT_PURGE_FIFOS = 0x43
REPORT_UART_CONFIG = 0x50

PARITY_NAMES = ('N', 'O', 'E', 'M', 'S')
DATABIT_NAMES = (5, 6, 7, 8)

DEFAULT_BAUD = 9600          # what UT61xP.exe sets; see ut61e_proto.py
DEFAULT_INTERVAL = 0.5       # seconds between polls
REPLY_TIMEOUT = 0.5          # seconds to wait for a reply frame
POLL_SLEEP = 0.002           # HID read backoff while waiting


class Cp2110:
    """Minimal CP2110 UART bridge.  Non-blocking reads, no busy-waiting."""

    def __init__(self, path):
        self.dev = hid.device()
        self.dev.open_path(path)
        self.dev.set_nonblocking(1)
        self._rx = bytearray()

    @staticmethod
    def find():
        for d in hid.enumerate(VID, PID):
            return d['path']
        return None

    def get_uart_config(self):
        """Returns (baud, parity, flow, databits, stopbits) as stored."""
        r = bytes(self.dev.get_feature_report(REPORT_UART_CONFIG, 9))
        if len(r) < 9:
            raise IOError('short UART config report: %s' % r.hex(' '))
        return (struct.unpack('>I', r[1:5])[0], r[5], r[6], r[7], r[8])

    def configure(self, baud):
        """Set the baud rate, leaving framing exactly as the cable holds it.

        This is what the official software does: HidUart_GetUartConfig, then
        HidUart_SetUartConfig with only the baud replaced.  Forcing 8N1 here
        would silently override a cable programmed differently.
        """
        _, parity, flow, databits, stopbits = self.get_uart_config()
        self.dev.send_feature_report(bytes([REPORT_UART_ENABLE, 0x00]))
        self.dev.send_feature_report(
            bytes([REPORT_UART_CONFIG]) + struct.pack('>I', baud)
            + bytes([parity, flow, databits, stopbits]))
        self.dev.send_feature_report(bytes([REPORT_PURGE_FIFOS, 0x03]))
        self.dev.send_feature_report(bytes([REPORT_UART_ENABLE, 0x01]))
        return (baud, parity, flow, databits, stopbits)

    def write(self, data):
        """Send UART bytes.  The HID report ID is the byte count."""
        data = bytes(data)
        while data:
            chunk, data = data[:63], data[63:]
            self.dev.write(bytes([len(chunk)]) + chunk)

    def _pump(self):
        r = self.dev.read(64)
        if not r:
            return False
        n = r[0]
        self._rx += bytes(r[1:1 + n]) if 1 <= n <= 63 else bytes(r)
        return True

    def purge(self):
        self._rx.clear()
        while self._pump():
            pass
        self._rx.clear()

    def read_frame(self, timeout=REPLY_TIMEOUT):
        """Wait for one complete AB CD frame.  Returns bytes, or None."""
        deadline = time.monotonic() + timeout
        while True:
            # Resynchronise: drop anything before a plausible preamble.
            while len(self._rx) >= 2 and (self._rx[0] != 0xAB
                                          or self._rx[1] != 0xCD):
                del self._rx[0]
            if len(self._rx) == 1 and self._rx[0] != 0xAB:
                del self._rx[0]
            try:
                total = proto.frame_length(self._rx)
            except proto.ProtocolError:
                del self._rx[0]
                continue
            if total is not None and len(self._rx) >= total:
                frame = bytes(self._rx[:total])
                del self._rx[:total]
                return frame
            if time.monotonic() >= deadline:
                return None
            if not self._pump():
                time.sleep(POLL_SLEEP)

    def close(self):
        try:
            self.dev.send_feature_report(bytes([REPORT_UART_ENABLE, 0x00]))
        except Exception:
            pass
        self.dev.close()


def open_meter(baud):
    path = Cp2110.find()
    if not path:
        sys.exit(
            'No CP2110 found (%04X:%04X).\n'
            'Either the UT-D07A cable is unplugged, or the UNI-T software\n'
            '(UT61xP.exe) has it open -- Windows gives a HID device to ONE\n'
            'process at a time.  Close UT61xP and retry.' % (VID, PID))
    try:
        dev = Cp2110(path)
    except OSError as e:
        sys.exit('Found the CP2110 but cannot open it: %s\n'
                 'Close the UNI-T software (UT61xP.exe) and retry.' % e)
    cfg = dev.configure(baud)
    return dev, cfg


def describe_config(cfg):
    baud, parity, flow, databits, stopbits = cfg
    return '%d %s%s%s%s' % (
        baud,
        DATABIT_NAMES[databits] if databits < len(DATABIT_NAMES) else '?',
        PARITY_NAMES[parity] if parity < len(PARITY_NAMES) else '?',
        '2' if stopbits else '1',
        ' +flow' if flow else '')


def poll_once(dev, command=proto.CMD_READ, timeout=REPLY_TIMEOUT):
    """Send one command, return the reply frame or None."""
    dev.purge()
    dev.write(proto.build_frame(command))
    return dev.read_frame(timeout)


def show_exchange(cmd, frame, label=''):
    print('  0x%02X %-18s ->  %s' % (cmd, label, proto.build_frame(cmd).hex(' ')))
    if frame is None:
        print('       %-18s <-  (no reply)' % '')
        return
    ok = 'ok' if proto.check_frame(frame) else 'CHECKSUM BAD'
    print('       %-18s <-  %s   [%s]' % ('', frame.hex(' '), ok))
    if proto.is_refusal(frame):
        print('       %-18s     refused by this meter' % '')
    elif len(frame) >= proto.MEASUREMENT_FRAME_LEN:
        print('       %-18s     %s'
              % ('', proto.format_reading(proto.decode_measurement(frame))))


def cmd_scan(dev, include_control=False, assume_yes=False):
    """Probe the read command.  Control commands only on explicit request.

    --scan used to fire every command byte found in the official software,
    including Hold and Manual.  Those are front-panel actions, not queries: a
    probe must not press buttons on someone's instrument as a side effect.

    Worse, the meter's FF 00 reply and the unchanged measurement frame make
    them *look* inert when they are not -- they beep, change the display, and
    can hang the meter until it is power-cycled.  So sending them needs a
    deliberate flag AND a typed confirmation.
    """
    print('Read command:')
    print()
    show_exchange(proto.CMD_READ, poll_once(dev), 'read measurement')

    print()
    print('Control commands recovered from the official UI (%d):'
          % len(proto.CONTROL_COMMANDS))
    for c, name in sorted(proto.CONTROL_COMMANDS.items()):
        print('  0x%02X  %s' % (c, name))

    if not include_control:
        print()
        print('Not sent.  These are front-panel actions (Hold, Light, range '
              'mode):')
        print('the meter acts on them, and some can lock it up until you '
              'power-cycle it.')
        print('Pass --scan-control if you really want to send them.')
        return

    print()
    print('!' * 74)
    print('WARNING: this SENDS every command above to the meter.')
    print('They are front-panel actions.  Observed on a real UT61E+: audible')
    print('beeps, changes to the display, and on some occasions a COMPLETE')
    print('LOCK-UP requiring a power cycle.  Which byte does that is unknown.')
    print('The FF 00 reply does NOT mean the command was ignored.')
    print('!' * 74)
    if not assume_yes:
        try:
            answer = input('Type "yes" to send them: ')
        except EOFError:
            print('No terminal to confirm on.  Nothing sent. '
                  '(Use --yes to skip this prompt.)')
            return
        if answer.strip().lower() != 'yes':
            print('Aborted.  Nothing sent.')
            return

    print()
    print('Sending:')
    print()
    for c, name in sorted(proto.CONTROL_COMMANDS.items()):
        # A reply can take noticeably longer than a reading, especially late
        # in a sequence, so be generous here.
        frame = poll_once(dev, c, timeout=max(1.5, REPLY_TIMEOUT))
        show_exchange(c, frame, name)
        time.sleep(0.3)
    print()
    print('Done.  Check the meter itself -- the effect of these commands is')
    print('NOT visible in the frames above.  Power-cycle it if it is stuck.')


def cmd_run(dev, args):
    writer = None
    fh = None
    if args.csv:
        fh = open(args.csv, 'a', newline='', encoding='utf-8')
        writer = csv.writer(fh)
        if fh.tell() == 0:
            # value_si is in BASE units (V, A, F, Ohm, Hz); display/display_unit
            # are what the meter's screen shows.  Keeping them in separate
            # columns is deliberate: one column holding 0.00819 next to another
            # reading "mV" is a reading that is wrong by 1000x to anyone who
            # trusts it.
            writer.writerow(['iso_time', 'unix_time', 'mode',
                             'value_si', 'si_unit', 'display', 'display_unit',
                             'valid', 'overload', 'reason',
                             'func', 'range', 'flags', 'raw_hex'])

    if not args.once:
        print('Polling every %.3f s.  Ctrl-C to stop.\n' % args.interval)

    n_ok = n_bad = n_silent = 0
    try:
        while True:
            t0 = time.monotonic()
            stamp = time.time()
            frame = poll_once(dev, proto.CMD_READ, args.timeout)

            if frame is None:
                n_silent += 1
                print('%s  no reply' % time.strftime('%H:%M:%S'))
            else:
                if args.raw:
                    print('%s  %s' % (time.strftime('%H:%M:%S'),
                                      frame.hex(' ')))
                r = proto.decode_measurement(frame)
                if r['valid']:
                    n_ok += 1
                else:
                    n_bad += 1
                if not args.raw:
                    print('%s  %s' % (time.strftime('%H:%M:%S'),
                                      proto.format_reading(r)))
                if writer:
                    flags = ' '.join(
                        k for k in ('HOLD', 'REL', 'MAX', 'MIN', 'P-MAX', 'P-MIN')
                        if r['flags'].get(k))
                    writer.writerow([
                        time.strftime('%Y-%m-%dT%H:%M:%S',
                                      time.localtime(stamp)),
                        '%.3f' % stamp,
                        r['mode'] or '',
                        '' if r['value'] is None else '%.10g' % r['value'],
                        r['unit'] or '',
                        (r['display'] or '').strip(),
                        (r['prefix'] or '') + (r['unit'] or ''),
                        int(bool(r['valid'])),
                        int(bool(r['overload'])),
                        r['reason'] or '',
                        '' if r['func'] is None else '0x%02x' % r['func'],
                        r['range'] if r['range'] is not None else '',
                        flags,
                        frame.hex(),
                    ])
                    fh.flush()

            if args.once:
                break
            slack = args.interval - (time.monotonic() - t0)
            if slack > 0:
                time.sleep(slack)
    except KeyboardInterrupt:
        print()
    finally:
        if fh:
            fh.close()

    if not args.once:
        print('readings: %d valid, %d rejected, %d unanswered'
              % (n_ok, n_bad, n_silent))
        if n_ok == 0 and n_bad == 0 and n_silent:
            print('The meter never answered.  Check that the optical head is\n'
                  'seated on the meter and that the cable is the UT-D07A.')


def main():
    ap = argparse.ArgumentParser(
        description='Poll and decode a UNI-T UT61E+ over a CP2110 cable.')
    ap.add_argument('--baud', type=int, default=DEFAULT_BAUD,
                    help='baud rate (default %d, what UT61xP.exe uses)'
                         % DEFAULT_BAUD)
    ap.add_argument('--interval', type=float, default=DEFAULT_INTERVAL,
                    help='seconds between polls (default %.1f)'
                         % DEFAULT_INTERVAL)
    ap.add_argument('--timeout', type=float, default=REPLY_TIMEOUT,
                    help='seconds to wait for a reply (default %.1f)'
                         % REPLY_TIMEOUT)
    ap.add_argument('--csv', metavar='FILE',
                    help='append readings to this CSV (created if absent)')
    ap.add_argument('--once', action='store_true',
                    help='take a single reading and exit')
    ap.add_argument('--raw', action='store_true',
                    help='print raw reply frames instead of decoded lines')
    ap.add_argument('--scan', action='store_true',
                    help='probe the read command and list the control commands')
    ap.add_argument('--scan-control', action='store_true',
                    help='with --scan, also SEND every control command. These '
                         'are front-panel actions (Hold, Light, range mode): '
                         'the meter acts on them and CAN LOCK UP until power '
                         'cycled. Asks for confirmation.')
    ap.add_argument('--yes', action='store_true',
                    help='skip the --scan-control confirmation prompt')
    args = ap.parse_args()

    dev, cfg = open_meter(args.baud)
    print('CP2110 open at %s' % describe_config(cfg))
    try:
        if args.scan or args.scan_control:
            cmd_scan(dev, include_control=args.scan_control,
                     assume_yes=args.yes)
        else:
            cmd_run(dev, args)
    finally:
        dev.close()


if __name__ == '__main__':
    main()
