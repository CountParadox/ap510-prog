"""Serial conversation with the AP510.

Programming mode only opens for a moment while the radio powers on, so
`connect` keeps offering SETUP until the radio echoes it.

Keep sessions short: with some cables the USB adapter locks up several seconds
after the radio powers on, so nothing here waits longer than it needs to.
"""
import time

from .config import Config, same

BAUD = 9600
SETUP = b"\r\nSETUP\r\n"
DISP = b"\r\nDISP\r\n"


class RadioError(Exception):
    pass


class Cancelled(Exception):
    pass


class Radio:
    def __init__(self, port, cancelled=lambda: False):
        self.port, self.cancelled = port, cancelled

    def _collect(self, quiet, limit, complete=lambda data: False):
        """Read until the line has been silent for `quiet` seconds.

        0.2 seconds of silence is enough once `complete(data)` is true."""
        start = last = time.monotonic()
        data = b""
        while time.monotonic() - last < (0.2 if complete(data) else quiet) and time.monotonic() - start < limit:
            chunk = self.port.read(1024)
            if chunk:
                data += chunk
                last = time.monotonic()
        return data

    def _display(self):
        self.port.reset_input_buffer()
        self.port.write(DISP)
        return self._collect(0.8, 6, complete=lambda d: b"\r\n00=" in d and d.endswith(b"\r\n"))

    def connect(self, timeout=90, on_wait=lambda: None):
        # Already in programming mode, e.g. a write straight after a read?
        if b"\r\n00=" in self._display():
            return
        on_wait()
        end = time.monotonic() + timeout
        seen = b""
        while time.monotonic() < end:
            if self.cancelled():
                raise Cancelled()
            self.port.write(SETUP)
            seen = (seen + self._collect(0.2, 0.3))[-200:]
            if b"SETUP" in seen:
                self._collect(0.1, 1)
                return
        raise RadioError("The radio didn't answer. Turn it off, then start again and "
                         "power it on while this program is waiting.")

    def read(self):
        problem = None
        for _ in range(3):
            try:
                return Config.parse(self._display())
            except ValueError as e:
                problem = e
        raise RadioError("Couldn't read a complete configuration. %s" % problem)

    def write(self, before, target, on_step=lambda done, total: None):
        """Send the settings that differ, then read back and compare."""
        keys = before.changes(target)
        target = target.normalized()
        try:
            for i, key in enumerate(keys):
                on_step(i, len(keys))
                line = "%s=%s\r\n" % (key, target.fields[key])
                self.port.write(line.encode("latin-1"))
                self._collect(0.05, 0.5)
            on_step(len(keys), len(keys))
            self._collect(0.2, 1)
            after = self.read()
        except (RadioError, OSError) as e:
            raise RadioError("Lost contact during the write, so the radio may have only some of the "
                             "new settings. Replug the USB cable, read the radio and check it "
                             "before using it.") from e
        wrong = [k for k in keys if not same(k, after.fields.get(k), target.fields[k])]
        return after, wrong


def open_port(name):
    if name == "demo":
        from .simulator import SimulatedPort
        return SimulatedPort()
    import serial
    try:
        return serial.Serial(name, BAUD, timeout=0.05, write_timeout=2)
    except serial.SerialException as e:
        text = str(e)
        if "FileNotFoundError" in text:
            raise RadioError("%s isn't there. Check the USB cable." % name)
        if "Access is denied" in text:
            raise RadioError("%s is in use by another program." % name)
        raise RadioError("%s won't open. Unplug the USB cable, plug it back in and try again." % name)


def list_ports():
    from serial.tools import list_ports as lp
    ports = [{"id": p.device, "name": "%s – %s" % (p.device, (p.description or "").replace(" (%s)" % p.device, "")),
              "likely": p.vid == 0x1A86} for p in lp.comports()]
    ports.sort(key=lambda p: (not p["likely"], len(p["id"]), p["id"]))
    return ports + [{"id": "demo", "name": "Demo radio (nothing connected)", "likely": False}]
