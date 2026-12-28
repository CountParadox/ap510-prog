"""AP510 / AVRT5 configuration format.

The radio describes itself as `KEY=VALUE` lines. `Config` keeps every raw value
as Latin-1 text and only rewrites the parts of a value that actually change, so
fields (or bytes) this program doesn't understand are never disturbed.

Field meanings: KC5EVE's AP510 manual (2015-10-31), checked against a radio
running firmware 20210404.
"""
import re

LINE = re.compile(r"\r\n(?=\d\d=)")
POSITION_END = re.compile(r"[\x00\r\xff]")
CALL = re.compile(r"^[A-Z0-9]{3,6}$")

PATHS = ("25", "26", "27")
# The manual gives "0" for an unused path, but the radio only overwrites as many
# characters as it receives, leaving the old path's tail behind. Send full width.
NO_PATH = "0      "

# (key, start, length) slices inside fixed-width values
SLICES = {
    "sb_low": ("18", 0, 3), "sb_slow_rate": ("18", 3, 4), "sb_high": ("18", 7, 3),
    "sb_fast_rate": ("18", 10, 3), "sb_slope": ("18", 13, 3),
    "sb_angle": ("18", 16, 3), "sb_time": ("18", 19, 3),
    "mice_message": ("28", 0, 1), "volt": ("28", 1, 1), "temp": ("28", 2, 1),
    "tfx": ("28", 3, 1), "squelch": ("28", 4, 1), "blue_led": ("28", 5, 1),
    "telemetry": ("28", 6, 1), "telemetry_every": ("28", 7, 2),
    "dcd": ("28", 12, 1), "tf_format": ("28", 13, 1), "low_led": ("28", 14, 1),
    "auto_on": ("29", 0, 1), "auto_on_delay": ("29", 1, 5),
    "sym_emergency": ("29", 6, 2), "sym_high": ("29", 8, 2),
    "sym_mid": ("29", 10, 2), "sym_low": ("29", 12, 2),
    "mice_emergency": ("29", 14, 1),
    "tf_interval": ("31", 0, 4), "digi_timer": ("31", 4, 4), "temp_f": ("31", 8, 1),
    "china_on": ("14", 0, 1),
}
WHOLE = {
    "ptt_delay": "02", "decode_out": "03", "mice": "04", "symbol": "06",
    "tx_mode": "07", "interval": "08", "status": "09", "comment": "10",
    "auto_off": "13", "beep": "17", "high_altitude": "19", "busy_wait": "20",
    "tx_volume": "21", "rx_volume": "22", "tx_power": "23", "tx_serial": "24",
    "emergency_text": "30",
}
BOOLS = {"volt", "temp", "tfx", "blue_led", "telemetry", "dcd", "low_led", "auto_on",
         "temp_f", "china_on", "mice", "auto_off", "beep", "high_altitude",
         "busy_wait", "tx_serial"}
# name: (low, high, digits written)
INTS = {
    "sb_low": (1, 999, 3), "sb_slow_rate": (1, 9999, 4), "sb_high": (1, 999, 3),
    "sb_fast_rate": (1, 999, 3), "sb_slope": (1, 999, 3), "sb_angle": (1, 999, 3),
    "sb_time": (1, 999, 3), "mice_message": (0, 7, 1), "squelch": (0, 8, 1),
    "telemetry_every": (0, 99, 2), "tf_format": (0, 1, 1),
    "auto_on_delay": (0, 99999, 5), "mice_emergency": (0, 7, 1),
    "tf_interval": (0, 9999, 4), "digi_timer": (0, 9999, 4),
    "ptt_delay": (1, 7, 1), "decode_out": (1, 3, 1), "tx_mode": (1, 5, 1),
    "interval": (10, 9999, 4), "tx_volume": (1, 6, 1), "rx_volume": (1, 9, 1),
    "tx_power": (0, 1, 1),
}
TEXT = {"status": 48, "comment": 48, "emergency_text": 31}
LABELS = {
    "interval": "Beacon interval", "sb_low": "Low speed", "sb_high": "High speed",
    "sb_slow_rate": "Slow rate", "sb_fast_rate": "Fast rate", "sb_slope": "Turn slope",
    "sb_angle": "Turn angle", "sb_time": "Turn time", "telemetry_every": "Telemetry every",
    "tf_interval": "Card write interval", "digi_timer": "Digipeater timer",
    "auto_on_delay": "Switch-off delay", "status": "Status text", "comment": "Comment",
    "emergency_text": "Emergency text",
}


def same(key, a, b):
    """Whether two raw values mean the same thing to the radio."""
    if key == "15" and a is not None and b is not None:
        # Fixed position ends at NUL; whatever follows is leftover flash.
        return POSITION_END.split(a)[0] == POSITION_END.split(b)[0]
    return a == b


class ConfigError(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


class Config:
    def __init__(self, fields):
        self.fields = dict(fields)

    # ---- raw form -------------------------------------------------------
    @classmethod
    def parse(cls, raw):
        text = raw.decode("latin-1")
        start = text.find("\r\n00=")
        if start < 0:
            raise ValueError("This isn't an AP510 configuration.")
        text = text[start:]
        if not text.endswith("\r\n"):
            raise ValueError("The configuration is cut short.")
        fields = {}
        for part in LINE.split(text[:-2])[1:]:
            fields[part[:2]] = part[3:]
        missing = {"01", "09", "10", "16"} - set(fields)
        if missing:
            raise ValueError("The configuration is incomplete (missing %s)." % ", ".join(sorted(missing)))
        return cls(fields)

    def dump(self):
        body = "".join("\r\n%s=%s" % kv for kv in sorted(self.fields.items()))
        return (body + "\r\n").encode("latin-1")

    @property
    def firmware(self):
        return self.fields.get("00", "").strip()

    @property
    def supported(self):
        """True for the plain-text generation of firmware (2014-12-15 onwards)."""
        return (re.fullmatch(r"\d{22}", self.fields.get("18", "")) is not None
                and len(self.fields.get("28", "")) >= 14)

    def changes(self, other):
        """Keys whose value differs in `other`, never including the version."""
        return [k for k in sorted(other.fields)
                if k != "00" and not same(k, self.fields.get(k), other.fields[k])]

    def normalized(self):
        """The same configuration with every unused path written in full."""
        return Config({k: NO_PATH if k in PATHS and v[:1] == "0" else v
                       for k, v in self.fields.items()})

    # ---- settings -------------------------------------------------------
    def settings(self):
        f, out = self.fields, {}
        for name, key in WHOLE.items():
            if key in f:
                out[name] = f[key]
        for name, (key, start, n) in SLICES.items():
            if len(f.get(key, "")) >= start + n:
                out[name] = f[key][start:start + n]
        for name in list(out):
            if name in BOOLS:
                out[name] = out[name] == "1"
            elif name in INTS:
                out[name] = int(out[name]) if out[name].isdigit() else INTS[name][0]
        call = f["01"]
        out["callsign"], out["ssid"] = call[:6].strip(), max(0, ord(call[6]) - 48) if len(call) > 6 else 0
        out["frequency"] = f["16"].strip()
        for i, key in enumerate(PATHS, 1):
            if key in f:
                value = f[key]
                used = len(value) >= 7 and value[0] != "0"
                out["path%d" % i] = value[:6].strip() if used else ""
                out["path%d_n" % i] = ord(value[6]) - 48 if used else 0
        if "12" in f:
            out["digi_on"] = f["12"][:1] == "1"
            out["digi_alias"] = int(f["12"][1:2]) if f["12"][1:2] in tuple("12345") else 1
        if "14" in f and len(f["14"]) >= 3:
            out["china_lon"], out["china_lat"] = ord(f["14"][1]) - 80, ord(f["14"][2]) - 80
        if "15" in f:
            out["fixed_on"] = f["15"][:1] == "1"
            # an untouched slot is erased flash (0xFF)
            out["fixed_text"] = POSITION_END.split(f["15"][1:])[0]
        return out

    def apply(self, values):
        """Return a new Config with `values` merged in. Raises ConfigError."""
        new, current = Config(self.fields), self.settings()
        for name, value in values.items():
            # A path's hop count is rewritten along with its alias.
            alias = name[:-2] if name.endswith("_n") else None
            moved = alias in values and values[alias] != current.get(alias) and values[alias]
            if name in current and (value != current[name] or moved):
                new._set(name, value)
        s = new.settings()
        if "sb_low" in s and any(n.startswith("sb_") for n in values):
            if s["sb_low"] >= s["sb_high"]:
                raise ConfigError("sb_low", "Low speed must be below high speed.")
            if s["sb_slow_rate"] < s["sb_fast_rate"]:
                raise ConfigError("sb_slow_rate", "Slow rate must be at least the fast rate.")
        if s.get("fixed_on") and not s.get("fixed_text"):
            raise ConfigError("fixed_text", "Enter a position, or turn fixed position off.")
        return new

    def _set(self, name, value):
        f = self.fields
        if name in BOOLS or name in ("digi_on", "fixed_on"):
            if not isinstance(value, bool):
                raise ConfigError(name, "Expected on or off.")
        elif name in ("path1", "path2", "path3", "callsign", "frequency", "fixed_text", "symbol") \
                or name in TEXT or name.startswith("sym_"):
            if not isinstance(value, str):
                raise ConfigError(name, "Expected text.")
        elif type(value) is not int:
            raise ConfigError(name, "Enter a whole number.")

        if name in BOOLS:
            self._put(name, "1" if value else "0")
        elif name in INTS:
            low, high, width = INTS[name]
            if not low <= value <= high:
                raise ConfigError(name, "%s must be %d to %d." % (LABELS.get(name, "Value"), low, high))
            self._put(name, "%0*d" % (width, value))
        elif name in TEXT:
            self._text(name, value, TEXT[name])
            self._put(name, value)
        elif name == "symbol" or name.startswith("sym_"):
            if not re.fullmatch(r"[!-~][/\\0-9A-Z]", value):
                raise ConfigError(name, "Pick a symbol, then a table: / or \\ or an overlay 0-9, A-Z.")
            self._put(name, value)
        elif name == "callsign":
            value = value.strip().upper()
            if not CALL.match(value):
                raise ConfigError(name, "Callsign must be 3 to 6 letters and digits.")
            f["01"] = value.ljust(6) + f["01"][6:7]
        elif name == "ssid":
            if not 0 <= value <= 14:
                raise ConfigError(name, "SSID must be 0 to 14. The radio can't use 15.")
            f["01"] = f["01"][:6].ljust(6) + chr(48 + value)
        elif name == "frequency":
            if not re.fullmatch(r"\d{3}(\.\d{1,4})?", value.strip()):
                raise ConfigError(name, "Enter the frequency in MHz, like 145.1750.")
            mhz = float(value)
            if not 136 <= mhz <= 174:
                raise ConfigError(name, "Frequency must be 136 to 174 MHz.")
            f["16"] = "%.4f" % mhz
        elif re.fullmatch(r"path[123](_n)?", name):
            key = str(24 + int(name[4]))
            alias, n = f[key][:6], f[key][6:7]
            if len(f[key]) < 7 or f[key][0] == "0":
                alias, n = "", "1"
            if name.endswith("_n"):
                if not 0 <= value <= 9:
                    raise ConfigError(name, "Hops must be 0 to 9.")
                n = str(value)
            else:
                allowed = {"25": ("", "WIDE1", "WIDE2", "TEMP1"), "26": ("", "WIDE2"),
                           "27": ("", "WIDE3")}[key]
                if value not in allowed:
                    raise ConfigError(name, "The radio only accepts %s here." % ", ".join(filter(None, allowed)))
                alias = value
            f[key] = alias.ljust(6) + n if alias.strip() else NO_PATH
        elif name == "digi_on":
            f["12"] = ("1" if value else "0") + f["12"][1:]
        elif name == "digi_alias":
            if not 1 <= value <= 5:
                raise ConfigError(name, "Unknown alias.")
            f["12"] = f["12"][:1] + str(value)
        elif name in ("china_lon", "china_lat"):
            if not -45 <= value <= 45:
                raise ConfigError(name, "Offset must be -45 to 45.")
            v = list(f["14"])
            v[1 if name == "china_lon" else 2] = chr(value + 80)
            f["14"] = "".join(v)
        elif name == "fixed_on":
            f["15"] = ("1" if value else "0") + f["15"][1:]
        elif name == "fixed_text":
            self._text(name, value, 27)
            if value and not re.match(r"^[!=]\d{4}\.\d\d[NS].\d{5}\.\d\d[EW].", value):
                raise ConfigError(name, "Use APRS form, like !3351.00S/15112.00E-")
            f["15"] = f["15"][:1] + value + ("\x00" if value else "")

    @staticmethod
    def _text(name, value, limit):
        if len(value) > limit:
            raise ConfigError(name, "Too long: %d characters at most." % limit)
        if not re.fullmatch(r"[ -~]*", value):
            raise ConfigError(name, "Use plain keyboard characters only.")

    def _put(self, name, text):
        if name in WHOLE:
            self.fields[WHOLE[name]] = text
        else:
            key, start, n = SLICES[name]
            v = self.fields[key]
            self.fields[key] = v[:start] + text + v[start + n:]
