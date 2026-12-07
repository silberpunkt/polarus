# The PBE9 file

*By Eniamb, 7 December 2026, read from `pbe9.py` as it stands. Where a detail is in the program and not here, the program is right. This layout is a first one and may change; it carries no version number yet.*

All numbers are little-endian.

## One sound (magic `PBE9`)

| Bytes | Type | Field |
|---|---|---|
| 0 to 3 | 4 ASCII | magic, `PBE9` |
| 4 to 7 | uint32 | sample rate in Hz |
| 8 to 11 | uint32 | hop: samples per frame (the rate divided by 50: 20 ms) |
| 12 to 15 | uint32 | samples in the original |
| 16 to 19 | uint32 | frames |
| 20 to 21 | uint16 | bands |
| 22 to 23 | uint16 | L: how many steps a bin may take either way before it is called long (15, 31 or 63) |
| 24 to 27 | float32 | the source's peak, so the decode returns at the source's own loudness |
| 28 to 31 | float32 | delta, the step |
| 32 to 35 | float32 | the loudness step in dB (3) |
| 36 to 39 | float32 | weight |
| 40 to 43 | float32 | ref: the sound's usual loudness |

Then the band edges, bands + 1 of them, each a uint16 bin number. Then three uint32 counts: raw symbols, long bins, places. Then five streams, each a uint32 length followed by that many bytes of range-coded symbols:

| # | Name | What it carries |
|---|---|---|
| 0 | energy | each band's loudness per frame, as steps up or down from the frame before, held to 16 either way. Empty when the sound is measured on another's ruler (see stereo) |
| 1 | empty | per band per frame: 1 if nothing in the band is sent |
| 2 | raw | the bins of the bands that are not empty, in order: whole steps, from -L to +L |
| 3 | long | for a bin at -L or +L: how many binary places its further reach takes |
| 4 | places | those places, lowest first |

To decode a bin: its value is its whole steps times the step, where the step is delta times (the band's sent loudness to the power weight) times (ref to the power one minus weight). A long bin's further reach is two to the power of its size, plus its places, minus one, added away from zero. An inverse lapped transform (sine window, hop as given) and a multiplication by the peak return the sound.

The range coder's contexts: energy by band and by the same band's last step, coarsely; empty by band and the same band's last flag; raw by band and by whether the bin below was under, at or over zero; long by band; places with none. `rcoder.py` and `rangecoder.c` give identical bytes.

## Two channels, by the angle (magic `PB9S`)

| Bytes | Type | Field |
|---|---|---|
| 0 to 3 | 4 ASCII | magic, `PB9S` |
| 4 to 7 | uint32 | sample rate in Hz |
| 8 to 11 | uint32 | hop |
| 12 to 15 | uint32 | samples per channel |
| 16 to 19 | uint32 | frames |
| 20 to 21 | uint16 | bands |
| 22 to 23 | uint16 | frames per angle (25: half a second) |
| 24 to 25 | uint16 | angle steps over half a turn (32: 5.6 degrees each) |
| 26 to 27 | uint16 | angle blocks |

Then three parts, each a uint32 length and that many bytes:

1. **The angles**: one step number per band per half second, range-coded with the band and the same band's angle before as context.
2. **The principal sound**: a whole `PBE9` sound as above.
3. **The remainder**: a whole `PBE9` sound whose energy stream is empty. It is measured on the principal's sent loudness and the principal's ref.

To decode: read the angles; decode the principal's coefficients, then the remainder's against the principal's loudness; for each band of each frame, left = cos a times principal minus sin a times remainder, right = sin a times principal plus cos a times remainder; transform each back.

## To mend before the format is called fixed

1. No version number.
2. The band edges are carried, but the rule that makes them lives in the program.
3. The remainder's header repeats what the stereo header already says.
