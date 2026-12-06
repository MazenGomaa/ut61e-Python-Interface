#!/usr/bin/env python3
"""
UNI-T UT61E+ serial protocol, over a UT-D07A cable (Silicon Labs CP2110).

WHY THIS FILE EXISTS
--------------------
The meter does NOT stream.  It says nothing at all until it is asked, which is
why a passive listener sees an idle line forever.  The PC software polls it.

Everything below was recovered from the official UNI-T software in
"C:\\Program Files (x86)\\UT61E+":  UT61xP.exe, DeviceSelector.dll and
Lib\\CustomDmm.dll.  Nothing here is guessed; the derivation is noted per item.

TRANSPORT
    UT61xP.exe calls DeviceSelector::setBaudrate(9600).       [UT61xP.exe .text
                                                              near 0x004052fd]
    DeviceSelector calls HidUart_GetUartConfig() and then HidUart_SetUartConfig()
    overriding ONLY the baud rate, so data bits, parity, flow control and stop
    bits stay as the cable's own EEPROM holds them.  This module does the same
    rather than forcing 8N1.  (The cable on this bench reports 9600 8N1, no
    flow control.)

    CP2110 is a USB *HID* bridge, not a virtual COM port, so no COMx device
    exists and pyserial cannot see it.  UART data moves in numbered HID reports
    where THE REPORT ID IS THE BYTE COUNT: report 0x05 carries five bytes.
    Feature reports (Silicon Labs AN434):
        0x41  UART enable   1 byte   0 = off, 1 = on
        0x43  purge FIFOs   1 byte   bitmask, 0x03 = both
        0x50  UART config   8 bytes  baud BE32, parity, flow, databits, stop

FRAMING                                    [CustomDmm.dll 0x10002480 builds,
                                                          0x10002540 verifies]
    AB CD <len> <payload...> <cksum_hi> <cksum_lo>

    len   = len(payload) + 2   (so the whole frame is len + 3 bytes)
    cksum = 16-bit sum of every byte from AB up to the last payload byte,
            sent big-endian.

COMMANDS                                   [CustomDmm.dll, QByteArray::append]
    0x5E  read measurement   -> 14-byte payload, decoded below
    0x4A  (unknown)          -> this meter answers FF 00, i.e. rejected
    0x46  (unknown)          -> this meter answers FF 00, i.e. rejected

MEASUREMENT PAYLOAD (command 0x5E)         [CustomDmm.dll 0x10007d50 decoder]
    frame[3]      function code
    frame[4]      range code, ASCII '0'..'7'
    frame[5..11]  reading, 7 ASCII chars, decimal point already placed.
                  Read as fromLatin1(frame.data() + 5, 7).
                  "OL" anywhere in it means over-range.
    frame[12]     never read by the official decoder
    frame[13]     never read by the official decoder
    frame[14]     bit3 MAX, bit2 MIN, bit1 HOLD, bit0 REL
    frame[15]     bit3 parsed but never displayed
                  bit2 MANUAL range (when CLEAR the UI shows "AUTO")
                  bit1 shows/hides one UI widget; which one is not
                       identifiable from the binary
                  bit0 parsed but never displayed
    frame[16]     bit2 P-MAX, bit1 P-MIN;
                  bit3 selects AC vs DC, but only for function 0x19 (AC+DC)
    Bytes 14-16 arrive as ASCII digits, so the flags are the low nibble.

    Flag names were recovered by following each bit through the decoder into a
    DmmData member and then into the label the exe renders it with:
        frame[14] bit1 -> DmmData+0x38 -> QLabel "H"     (UT61xP.exe 0x004033a3)
        frame[14] bit0 -> DmmData+0x39 -> QLabel "Rel"   (            0x00403482)
        frame[15] bit2 -> DmmData+0x3b -> QLabel "AUTO"  (            0x0040363b)
        frame[15] bit1 -> DmmData+0x3c -> QWidget::setVisible (       0x004036ad)
    DmmData+0x3a and +0x3d (frame[15] bits 3 and 0) have setters in the exe but
    no getter anywhere in it, so the official software stores those two bits and
    never shows them.  They are exposed here raw rather than named.

    (frame[3] << 8) | frame[4] is the key into MODES below.  The official DLL
    carries two such tables: a 6000-count one (UT61B+) and the 22000-count one
    used here.  They agree on every name, prefix and unit, and differ only in
    full scale, which is used solely to give an over-range reading a magnitude.
"""

# ---------------------------------------------------------------- mode table
# key -> (name, si_prefix, unit, full_scale)
# Extracted from the 22000-count table in CustomDmm.dll (entry ctor 0x100094d0).
MODES = {
    0x0030: ('ACV',           '',  'V',      2),
    0x0031: ('ACV',           '',  'V',     22),
    0x0032: ('ACV',           '',  'V',    220),
    0x0033: ('ACV',           '',  'V',   1000),
    0x0130: ('ACmV',          'm', 'V',    220),
    0x0230: ('DCV',           '',  'V',      2),
    0x0231: ('DCV',           '',  'V',     22),
    0x0232: ('DCV',           '',  'V',    220),
    0x0233: ('DCV',           '',  'V',   1000),
    0x0330: ('DCmV',          'm', 'V',    220),
    0x0430: ('FREQ',          '',  'Hz',    22),
    0x0431: ('FREQ',          '',  'Hz',   220),
    0x0432: ('FREQ',          'K', 'Hz',     2),
    0x0433: ('FREQ',          'K', 'Hz',    22),
    0x0434: ('FREQ',          'K', 'Hz',   220),
    0x0435: ('FREQ',          'M', 'Hz',     2),
    0x0436: ('FREQ',          'M', 'Hz',    22),
    0x0437: ('FREQ',          'M', 'Hz',   220),
    0x0530: ('Duty Cycle',    '',  '%',    999),
    0x0630: ('RES',           '',  'Ohm',  220),
    0x0631: ('RES',           'K', 'Ohm',    2),
    0x0632: ('RES',           'K', 'Ohm',   22),
    0x0633: ('RES',           'K', 'Ohm',  220),
    0x0634: ('RES',           'M', 'Ohm',    2),
    0x0635: ('RES',           'M', 'Ohm',   22),
    0x0636: ('RES',           'M', 'Ohm',  220),
    0x0730: ('Short-Circuit', '',  'Ohm',  200),
    0x0830: ('Diode',         '',  'V',      2),
    0x0930: ('CAP',           'n', 'F',     22),
    0x0931: ('CAP',           'n', 'F',    220),
    0x0932: ('CAP',           'u', 'F',      2),
    0x0933: ('CAP',           'u', 'F',     22),
    0x0934: ('CAP',           'u', 'F',    220),
    0x0935: ('CAP',           'm', 'F',      2),
    0x0936: ('CAP',           'm', 'F',     22),
    0x0937: ('CAP',           'm', 'F',    220),
    0x0a31: ('Celsius',       '',  'degC',  300),
    # Function 0x0b reuses the "Celsius" string in the DLL, but its full scale
    # is 572, which is 300 degC expressed in degF.  Labelled accordingly.
    0x0b31: ('Fahrenheit',    '',  'degF',  572),
    0x0c30: ('DCuA',          'u', 'A',    220),
    0x0c31: ('DCuA',          'u', 'A',   2200),
    0x0d30: ('ACuA',          'u', 'A',    220),
    0x0d31: ('ACuA',          'u', 'A',   2200),
    0x0e30: ('DCmA',          'm', 'A',     22),
    0x0e31: ('DCmA',          'm', 'A',    220),
    0x0f30: ('ACmA',          'm', 'A',     22),
    0x0f31: ('ACmA',          'm', 'A',    220),
    0x1030: ('DCA',           '',  'A',      2),
    0x1031: ('DCA',           '',  'A',     22),
    0x1130: ('ACA',           '',  'A',      2),
    0x1131: ('ACA',           '',  'A',     22),
    0x1230: ('hFE',           '',  '',    6000),
    0x1330: ('Live',          '',  '',    6000),
    0x1430: ('NCV',           '',  '',    6000),
    0x1431: ('NCV',           '',  '',    6000),
    0x1530: ('LozV',          '',  'V',    600),
    0x1531: ('LozV',          '',  'V',   1000),
    0x1630: ('FREQ',          '',  'Hz',    99),
    0x1631: ('FREQ',          '',  'Hz',   999),
    0x1632: ('FREQ',          'K', 'Hz',     9),
    0x1633: ('FREQ',          'K', 'Hz',    99),
    0x1634: ('FREQ',          'K', 'Hz',   999),
    0x1635: ('FREQ',          'M', 'Hz',     9),
    0x1730: ('Duty Cycle',    '',  '%',    999),
    0x1830: ('LPF',           '',  'V',      2),
    0x1831: ('LPF',           '',  'V',     22),
    0x1832: ('LPF',           '',  'V',    220),
    0x1833: ('LPF',           '',  'V',   1000),
    0x1930: ('AC+DC',         '',  'V',      2),
    0x1931: ('AC+DC',         '',  'V',     22),
    0x1932: ('AC+DC',         '',  'V',    220),
    0x1933: ('AC+DC',         '',  'V',   1000),
}

# SI prefix -> multiplier, read out of the QMap built at CustomDmm.dll
# 0x100011f0 (the doubles live at 0x1000e8d8 onward).  Both 'K' and 'k' occur.
PREFIX = {'': 1.0, ' ': 1.0, 'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'm': 1e-3,
          'k': 1e3, 'K': 1e3, 'M': 1e6, 'G': 1e9, 'T': 1e12}

CMD_READ = 0x5E

# ------------------------------------------------------------ control commands
# The official UI's command toolbar is one QActionGroup whose every action
# carries its command byte as QAction::setData(int).  Recovered from
# UT61xP.exe:0x00405633 onward, where each action is paired with its byte:
#
#     ui->action @ 0x50 -> 0x46 ... @ 0x74 -> 0x42
#
# and matched to its label through retranslateUi at 0x00407447 onward.
#
# ###########################################################################
# DANGER -- THESE ARE NOT HARMLESS, AND THE REPLY LIES ABOUT THAT.
#
# Every one of these was sent to a real UT61E+.  All of them answered
# AB CD 04 FF 00 02 7B, and the polled measurement frame showed no change --
# so an earlier version of this file concluded they were "refused" and that
# the link was read-only.  THAT CONCLUSION WAS WRONG.
#
# The meter's owner, watching the instrument itself rather than the data,
# reported that during those tests it BEEPED, CHANGED WHAT IT DISPLAYED, and
# on some occasions LOCKED UP COMPLETELY, needing a power cycle to recover.
#
# So `FF 00` is not "unsupported".  It is a generic acknowledgement that says
# nothing about what the meter then did, and the effect is invisible in the
# measurement frame -- the only way to observe it is to look at the meter.
# Never infer "no effect" from a reply.
#
# WHICH bytes cause the hang is NOT known.  They were sent as a batch, and
# narrowing it down means deliberately hanging the instrument again.  Treat
# every byte in this table as capable of it.
#
# Send these only deliberately, one at a time, with the meter in sight, and
# expect that you may have to power-cycle it.  dmm_probe.py will not send any
# of them without an explicit interactive confirmation.
#
# UT61xP.exe drives the whole UT61x+ family from one binary, so behaviour
# very likely differs between models.
# ###########################################################################
CONTROL_COMMANDS = {
    0x41: 'Max/Min',
    0x42: 'Exit Max/Min',
    0x46: 'Manual',
    0x47: 'Auto',
    0x48: 'Rel',
    0x49: 'Hz %',
    0x4A: 'Hold',
    0x4B: 'Light',
    0x4C: 'Select',
    0x4D: 'PEAK Max/Min',
    0x4E: 'Exit PEAK Max/Min',
}

# Payload the meter sends back for a command it does not implement.
REFUSED_PAYLOAD = b'\xFF\x00'


def is_refusal(frame):
    """True if `frame` is the meter's generic FF 00 acknowledgement.

    NAME IS HISTORICAL AND MISLEADING: this does NOT mean the meter ignored
    the command.  A UT61E+ answers FF 00 to control commands it demonstrably
    acts on -- see the CONTROL_COMMANDS warning above.  It only tells you the
    reply was FF 00.
    """
    return (frame is not None and len(frame) == 7
            and check_frame(frame) and bytes(frame[3:5]) == REFUSED_PAYLOAD)

MEASUREMENT_FRAME_LEN = 19


class ProtocolError(Exception):
    pass


def build_frame(payload):
    """Wrap a payload in AB CD <len> ... <cksum_be16>.  Returns bytes."""
    if isinstance(payload, int):
        payload = bytes([payload])
    payload = bytes(payload)
    if not 1 <= len(payload) <= 0xFC:
        raise ValueError('payload length %d out of range' % len(payload))
    body = bytearray([0xAB, 0xCD, len(payload) + 2]) + payload
    cksum = sum(body) & 0xFFFF
    body += bytes([cksum >> 8, cksum & 0xFF])
    return bytes(body)


def frame_length(buf):
    """Total length of the frame starting at buf[0], or None if not yet known.

    Raises ProtocolError if buf does not start with the AB CD preamble.
    """
    if len(buf) < 2:
        return None
    if buf[0] != 0xAB or buf[1] != 0xCD:
        raise ProtocolError('bad preamble %02x %02x' % (buf[0], buf[1]))
    if len(buf) < 3:
        return None
    return buf[2] + 3


def check_frame(frame):
    """True if the trailing big-endian 16-bit sum matches the frame body."""
    if len(frame) < 5:
        return False
    want = (frame[-2] << 8) | frame[-1]
    return (sum(frame[:-2]) & 0xFFFF) == want


def decode_measurement(frame):
    """Decode a reply to command 0x5E.

    Returns a dict.  'valid' is False whenever the reading cannot be vouched
    for, and 'value' is then None with 'reason' saying why.  The raw display
    string is always kept in 'display', so a rejected reading never destroys
    the evidence behind it.
    """
    out = {
        'valid': False, 'reason': None, 'value': None, 'display': None,
        'mode': None, 'unit': None, 'prefix': None, 'func': None,
        'range': None, 'overload': False, 'flags': {},
        'raw': b'' if frame is None else bytes(frame),
    }
    # poll_once() returns None when the meter did not answer.  Accept that
    # here rather than making every caller guard, and rather than raising --
    # "no reply" is a normal outcome on a link that can drop a frame, not an
    # exceptional one.
    if frame is None:
        out['reason'] = 'no reply'
        return out
    if len(frame) < MEASUREMENT_FRAME_LEN:
        out['reason'] = 'short frame (%d bytes, need %d)' % (
            len(frame), MEASUREMENT_FRAME_LEN)
        return out
    if not check_frame(frame):
        out['reason'] = 'checksum mismatch'
        return out

    func, rng = frame[3], frame[4]
    out['func'] = func
    out['range'] = chr(rng) if 32 <= rng < 127 else rng
    key = (func << 8) | rng

    display = frame[5:12].decode('latin1')
    out['display'] = display

    f14, f15, f16 = frame[14] & 0x0F, frame[15] & 0x0F, frame[16] & 0x0F
    out['flags'] = {
        'MAX':   bool(f14 & 0x08),
        'MIN':   bool(f14 & 0x04),
        'HOLD':  bool(f14 & 0x02),
        'REL':   bool(f14 & 0x01),
        # The UI prints "AUTO" when frame[15] bit2 is CLEAR, so the bit itself
        # means manual ranging.  Reported the way the meter shows it.
        'AUTO':  not (f15 & 0x04),
        'P-MAX': bool(f16 & 0x04),
        'P-MIN': bool(f16 & 0x02),
        # Only meaningful for function 0x19 (AC+DC); see the module docstring.
        'AC':    bool(f16 & 0x08) if func == 0x19 else None,
        # frame[15] bit1 toggles a widget's visibility, and bits 3 and 0 are
        # stored by the official software but never rendered.  Kept raw rather
        # than guessed at: watch them while pressing buttons to identify them.
        'raw14': f14, 'raw15': f15, 'raw16': f16,
    }

    if key not in MODES:
        out['reason'] = 'unknown mode 0x%04x (func 0x%02x range %r)' % (
            key, func, out['range'])
        return out

    name, prefix, unit, full_scale = MODES[key]
    out['mode'], out['prefix'], out['unit'] = name, prefix, unit

    text = display.strip()
    if 'OL' in text.upper():
        # Over-range.  The official software reports +/- full scale here; that
        # is a limit rather than a measurement, so it is not marked valid.
        out['overload'] = True
        sign = -1.0 if text.startswith('-') else 1.0
        out['value'] = sign * full_scale * PREFIX.get(prefix, 1.0)
        out['reason'] = 'over-range'
        return out

    try:
        out['value'] = float(text) * PREFIX.get(prefix, 1.0)
    except ValueError:
        out['reason'] = 'unparseable display %r' % display
        return out

    out['valid'] = True
    return out


def format_reading(r):
    """One-line human-readable rendering of a decode_measurement() result."""
    flags = [k for k in ('HOLD', 'REL', 'MAX', 'MIN', 'P-MAX', 'P-MIN')
             if r['flags'].get(k)]
    if r['flags'].get('AC') is not None:
        flags.append('AC' if r['flags']['AC'] else 'DC')
    tail = ('  [' + ' '.join(flags) + ']') if flags else ''
    unit = (r['prefix'] or '') + (r['unit'] or '')
    if r['valid']:
        return '%-13s %12s %-5s%s' % (r['mode'], r['display'].strip(), unit, tail)
    if r['overload']:
        return '%-13s %12s %-5s%s' % (r['mode'], 'OL', unit, tail)
    return '%-13s %12s       (%s)%s' % (
        r['mode'] or '?', (r['display'] or '').strip(), r['reason'], tail)
