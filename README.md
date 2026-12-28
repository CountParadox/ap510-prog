# AP510 programmer

Programs the SainSonic AP510 / AVRT5 APRS tracker from a web page on this computer.

Double-click `Start AP510 Programmer.bat`. It needs Python 3.9 or newer, and installs pyserial into `.venv` the first time.

1. Turn the radio off, press **Read radio**, then hold the red button until it beeps and turns on.
2. Edit, then **Write**. You see each change first; the radio is backed up, written, and read back to check it.
3. Restart the radio.

Backups go in `backups/`. To restore one, choose **Open…**, then **Write to radio**.
If the port won't open, unplug the USB cable and plug it back in.

Choose "Demo radio" in the port list to try it with nothing connected.
Firmware from before December 2014 can be viewed but not written.

## Tested with

One radio: firmware 20210404, on Windows 11 with a CH340 cable. The USB adapter on that setup locked up about
10 seconds after the radio powered on, so the program keeps each session short.
Use at your own risk, and keep the backups.

## Protocol

9600 baud, 8N1, lines end in CR LF. Send `SETUP` repeatedly while the radio powers on until it echoes `SETUP`.
`DISP` returns every setting as `NN=value`; `NN=value` sets one. Field layouts are in `ap510/config.py`.

Clear a path (fields 25-27) with `0` and six spaces. A bare `0` leaves part of the old path behind on firmware 20210404.

Worked out from the [KC5EVE manual](https://perens.com/static/AVRT5_AP510/201511-AP510-EnglishManual-KC5EVE-Version20151031.pdf),
the [CHIRP](https://chirpmyradio.com) AP510 driver by Tom Hayward, and a real radio.

Tests: `.venv\Scripts\python -m unittest discover -s tests`

## License

Copyright (C) 2026 Lewys Martin. [GPL version 3](LICENSE) or, at your option, any later version. It comes with no warranty.
