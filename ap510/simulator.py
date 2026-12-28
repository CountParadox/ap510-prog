"""A pretend AP510 that speaks the same protocol, for demos and tests."""
import time

from .config import PATHS, Config

SAMPLE = (b"\r\n00= AVRT5 20210404\r\n01=N0CALL9\r\n02=4\r\n03=1\r\n04=1\r\n05=2\r\n06=>/\r\n07=5"
          b"\r\n08=0060\r\n09=AP510\r\n10=Demo radio\r\n12=04\r\n13=0\r\n14=0PP\r\n15=0" + b"\xff" * 27 +
          b"\r\n16=144.3900\r\n17=1\r\n18=0100300060010240028005\r\n19=0\r\n20=0\r\n21=6\r\n22=8"
          b"\r\n23=1\r\n24=0\r\n25=WIDE1 1\r\n26=WIDE2 1\r\n27=0\r\n28=711111010001010"
          b"\r\n29=000030+/[/>/P\\0\r\n30=Emergency test.....\r\n31=001008000\r\n")
_flash = {}  # survives between connections, like the real thing


class SimulatedPort:
    def __init__(self, power_on_after=1.5, raw=None, ignore=()):
        if raw is not None or not _flash:
            _flash.clear()
            _flash.update(Config.parse(raw or SAMPLE).fields)
        self.on_at = time.monotonic() + power_on_after
        self.setup, self.out, self.buf, self.ignore = False, b"", b"", ignore
        self.received = []

    def write(self, data):
        if time.monotonic() < self.on_at:
            return
        self.buf += data
        while b"\r\n" in self.buf:
            line, self.buf = self.buf.split(b"\r\n", 1)
            if not line:
                continue
            self.received.append(line)
            if line == b"SETUP":
                self.setup = True
                self.out += b"\r\nSETUP\r\n"
            elif self.setup and line == b"DISP":
                self.out += Config(_flash).dump()
            elif self.setup and line[2:3] == b"=":
                key = line[:2].decode()
                if key not in self.ignore:
                    value = line[3:].decode("latin-1")
                    if key in PATHS:  # real radios keep the tail of a longer old value
                        value = (value + "\r" + _flash[key][len(value) + 1:])[:7] if len(value) < 7 else value
                    _flash[key] = value

    def read(self, n=1):
        if not self.out:
            time.sleep(0.02)
        data, self.out = self.out[:n], self.out[n:]
        return data

    def reset_input_buffer(self):
        self.out = b""

    def close(self):
        pass
