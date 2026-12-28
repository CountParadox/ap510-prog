import unittest

from ap510.config import Config, ConfigError
from ap510.radio import Cancelled, Radio, RadioError
from ap510.simulator import SAMPLE, SimulatedPort

# Shape of a dump from a real radio on firmware 20210404 (field 15 is erased flash).
RAW = SAMPLE


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.c = Config.parse(RAW)

    def changed(self, **values):
        new = self.c.apply(values)
        return {k: new.fields[k] for k in self.c.changes(new)}

    def test_round_trip(self):
        self.assertEqual(self.c.dump(), RAW)
        self.assertEqual(self.c.apply(self.c.settings()).dump(), RAW)

    def test_decoding(self):
        s = self.c.settings()
        for k, v in dict(callsign="N0CALL", ssid=9, frequency="144.3900", sb_low=10, sb_slow_rate=300,
                         sb_high=60, sb_fast_rate=10, sb_slope=240, sb_angle=28, sb_time=5, mice_message=7,
                         squelch=1, telemetry_every=10, dcd=False, tf_format=1, low_led=False,
                         sym_emergency="+/", sym_low="P\\", tf_interval=10, digi_timer=800, temp_f=False,
                         digi_on=False, digi_alias=4, china_lat=0, path1="WIDE1", path1_n=1, path3="",
                         fixed_on=False, fixed_text="").items():
            self.assertEqual(s[k], v, k)

    def test_edits_touch_only_their_own_bytes(self):
        self.assertEqual(self.changed(callsign="vk2abc", ssid=14), {"01": "VK2ABC>"})
        self.assertEqual(self.changed(callsign="G4X"), {"01": "G4X   9"})
        self.assertEqual(self.changed(frequency="145.175"), {"16": "145.1750"})
        self.assertEqual(self.changed(squelch=3, low_led=True), {"28": "711131010001011"})
        self.assertEqual(self.changed(sb_slow_rate=600), {"18": "0100600060010240028005"})
        self.assertEqual(self.changed(auto_on_delay=45, sym_mid="k/"), {"29": "000045+/[/k/P\\0"})
        self.assertEqual(self.changed(digi_on=True), {"12": "14"})
        self.assertEqual(self.changed(temp_f=True), {"31": "001008001"})
        self.assertEqual(self.changed(path3="WIDE3", path3_n=0), {"27": "WIDE3 0"})
        self.assertEqual(self.changed(path2=""), {"26": "0      "})
        self.assertEqual(self.changed(china_lon=-3), {"14": "0MP"})
        text = "!3351.00S/15112.00E-"
        self.assertEqual(self.changed(fixed_on=True, fixed_text=text), {"15": "1" + text + "\0"})

    def test_rejects_bad_values(self):
        for bad in (dict(callsign="A"), dict(callsign="TOOLONG"), dict(ssid=15), dict(ssid="3"),
                    dict(frequency="200"), dict(frequency="abc"), dict(squelch=9), dict(interval=5),
                    dict(comment="x" * 49), dict(comment="a\r\n01=EVIL"), dict(symbol=">"),
                    dict(sb_low=60), dict(sb_slow_rate=5), dict(fixed_on=True), dict(mice=0),
                    dict(fixed_text="here"), dict(path1="RELAY"), dict(digi_timer=True)):
            with self.assertRaises(ConfigError, msg=str(bad)):
                self.c.apply(bad)

    def test_rejects_damaged_dumps(self):
        for raw in (b"", b"hello", RAW[:100], RAW[:-1]):
            with self.assertRaises(ValueError):
                Config.parse(raw)

    def test_text_may_look_like_a_field(self):
        c = self.c.apply({"comment": "x 01=Y"})
        self.assertEqual(Config.parse(c.dump()).settings()["comment"], "x 01=Y")

    def test_old_firmware_is_not_writable(self):
        self.assertTrue(self.c.supported)
        old = Config(dict(self.c.fields, **{"18": "\x01\x00" * 7}))
        self.assertFalse(old.supported)


class RadioTest(unittest.TestCase):
    def test_wait_read_write_verify(self):
        waits = []
        port = SimulatedPort(power_on_after=1.2, raw=RAW)
        r = Radio(port)
        r.connect(5, lambda: waits.append(1))
        before = r.read()
        self.assertEqual((before.dump(), waits), (RAW, [1]))
        after, wrong = r.write(before, before.apply({"comment": "Hi", "beep": False}))
        self.assertEqual((wrong, after.settings()["comment"]), ([], "Hi"))
        self.assertEqual([l for l in port.received if l[2:3] == b"="], [b"10=Hi", b"17=0"])

    def test_fixed_position_ignores_leftover_flash(self):
        for tail in ("", "\r" + "\xff" * 6, "\0\r\xff\xff"):
            stored = Config(dict(Config.parse(RAW).fields, **{"15": "1!3350.00S/15100.00E#" + tail}))
            self.assertEqual(stored.settings()["fixed_text"], "!3350.00S/15100.00E#")
            wanted = Config.parse(RAW).apply({"fixed_on": True, "fixed_text": "!3350.00S/15100.00E#"})
            self.assertNotIn("15", stored.changes(wanted))
        self.assertIn("15", Config.parse(RAW).changes(wanted))

    def test_clearing_paths(self):
        # Seen on firmware 20210404: a bare "0" leaves "0\rDE2 1" behind.
        port = SimulatedPort(power_on_after=0, raw=RAW)
        r = Radio(port)
        r.connect(5)
        port.write(b"26=0\r\n")
        before = r.read()
        self.assertEqual(before.fields["26"], "0\rDE2 1")
        self.assertEqual(before.settings()["path2"], "")
        # Files holding the short form still write cleanly.
        after, wrong = r.write(before, Config(dict(before.fields, **{"26": "0"})))
        self.assertEqual((wrong, after.fields["26"]), ([], "0      "))

    def test_reports_settings_the_radio_dropped(self):
        r = Radio(SimulatedPort(power_on_after=0, raw=RAW, ignore=("17",)))
        r.connect(5)
        before = r.read()
        self.assertEqual(r.write(before, before.apply({"beep": False}))[1], ["17"])

    def test_lost_contact_during_write_says_state_is_unknown(self):
        port = SimulatedPort(power_on_after=0, raw=RAW)
        r = Radio(port)
        r.connect(5)
        before = r.read()
        port.read = lambda n=1: b""  # adapter goes quiet without an error
        with self.assertRaisesRegex(RadioError, "only some"):
            r.write(before, before.apply({"beep": False}))

    def test_cancel(self):
        with self.assertRaises(Cancelled):
            Radio(SimulatedPort(power_on_after=99, raw=RAW), lambda: True).connect(5)


if __name__ == "__main__":
    unittest.main()
