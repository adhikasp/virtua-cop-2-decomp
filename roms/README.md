# Your ROM set goes here

Put your own `vcop2.zip` (the MAME `vcop2` set, Sega Model 2A-CRX) in this
directory as `vcop2.zip`.

The build identifies the chips by CRC and SHA-1, not by filename, so a set with
different internal names still works; it names the chips it is missing if any are
absent. Nothing from the ROM set is committed to this repository, and the
generated source tree is not either.

```
python3 tools/decompile.py            # reads roms/vcop2.zip, writes build/
```
