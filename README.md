# Polarus

*A thrifty audio codec with (near) perfect polar alignment. It invents nothing. First filling of this repository: 7 December 2026.*

![A walrus on an ice floe under the North Star, and the word polarus](walrus.png)

Polarus sends the sound itself, as whole steps, and leaves silent whatever falls below half a step. One number, the step, runs the whole codec: from about 8 kilobits a second, where a piece is recognisable and full of holes, to about 400, where the decode is the source to within a fraction of a decibel. Nothing is filled in, guessed or dithered. Where it must lose something it loses toward silence, and never toward sound that was not there.

> Do Not Invent for goodness sake. Think of the poor infinitesimal archivists of the universe, bombarded with unrelated noise. They are retirement age for goodness' sake.
>
> User1

This is PBE9, the ninth build ("polar band energy"). It is, in User1's words, "tons of work, for decent results in amateur codecry": made by testing and by ear, on a handful of pieces. Every figure below was measured on 7 December 2026 and is repeated by one command.

## The one dial, and the card

Open it on the web at [silberpunkt.github.io/polarus](https://silberpunkt.github.io/polarus/), or open `index.html`, to listen, and to put a sound of your own through: the page carries the whole encoder, written again in JavaScript, and needs no Python. It advises a step for your sound, says what it will cost, and gives back a WAV and the PBE9 file. Nothing leaves the page.

With no settings, `encode` gives what this house calls the **normal punchcard**.

> If one of these looks like a lightly used classic punchcard, I will like it. Below that, the intershred. Card falls apart. Above that, blank card. Ideal, but one likes to give up a little and save a lot.
>
> User1, looking at pictures of what each step had lost

The picture of a sound is its loudness, band by band and frame by frame. A **hole** is a cell of that picture where the decode is more than 10 dB from the source. Count the holes and you have named the card:

| Holes | The card | What it is like |
|---|---|---|
| under 0.5% | blank card | ideal, and costly |
| 0.5% to 5% | normal punchcard | a little given up, a lot saved ("sweetness itself", he said of it) |
| 5% to 20% | heavily punched | all there; its air is thinning |
| over 20% | falls apart | recognisable, glassy, whistling |

The edges of that table were set to one listener's ears on three pieces, not to the statistics of real cards. `--card` finds the step that gives any sound a normal punchcard.

## Measured

Eye Know You Sci (an instrumental with a flute and plucked violins; its left and right are almost unrelated), the first minute, 48 kHz stereo:

| Step | kbit/s | Signal over noise | Bands within 3 dB | Holes | The card |
|---|---|---|---|---|---|
| 2 | 10.4 | 7.8 dB | 16.5% | 48.0% | falls apart |
| 1 | 16.3 | 12.7 dB | 41.2% | 24.8% | falls apart |
| 0.7 | 20.9 | 15.3 dB | 55.6% | 14.2% | heavily punched |
| 0.5 | 26.2 | 17.9 dB | 67.8% | 7.2% | heavily punched |
| 0.35 | 33.5 | 20.8 dB | 78.8% | 2.7% | normal punchcard |
| 0.25 | 42.1 | 23.5 dB | 87.4% | 0.9% | normal punchcard |
| 0.125 | 67.7 | 29.3 dB | 97.3% | 0.1% | blank card |
| 0.0625 | 106.7 | 35.2 dB | 99.7% | 0.0% | blank card |
| 0.03 | 163.9 | 41.6 dB | 100.0% | 0.0% | blank card |

The same step costs what the music costs. A dense, loud minute of a rock recording took 76.5 kbit/s at step 0.35 where this piece takes 33.5; a full choir, folded to one channel, took 33.8. A second song given `--card` chose step 0.375 for itself, came to 42.7 kbit/s in stereo, and measured 3.4% holes over its whole length.

Left and right stay as far apart as they were: the likeness between the channels came back within 0.04 of the source's at every step tried.

A codec that invents nothing can only be blamed for what is missing. The best evidence so far is an accusation that failed:

> This was so nice, I was thinking, it's too bad about the soft maraca effect. I went back to hear the original and the soft maracas were in the original.
>
> User1, of Eye Know You Sci at step 0.35

## What it does not do, yet

- **Strikes.** The frame is a fixed 20 ms. Nothing shapes a sharp attack inside it.
- **The lowest rates.** Below about 15 kbit/s it keeps only each band's strongest partials, and lone bins flicker on and off: whistles ("One can tell what is happening but, ugh"). A trial of frames cut to the pitch pleased the ear on a single reader's voice at about 10 kbit/s and shredded a full choir at a like cost; it is not in this build.
- **Wide stereo is dear.** Where the channels really are two sounds, the fine steps cost nearly twice one channel. That is the price of not inventing the second one.
- **The top of the air.** Every source tried but one stops near 16 kHz, so little here has been tested above it.
- **Speed.** `pbe9.py` is Python with numpy and has not been timed. The page's encoder, on the bench under node, put a minute of stereo through in about three seconds; its file came out 10 bytes from Python's in 251,400, and `pbe9.py` decoded it to the page's own WAV within one step of 16 bits.
- **One listener.** No listening test has been run on PBE9.

## Running it

Needs Python 3 with numpy and scipy, and ffmpeg on the path (it reads any sound ffmpeg can).

    python pbe9.py encode "in.wav" "out.pbe9" [--stereo] [--delta 0.35 | --card] [--weight 0.5] [--sr 16000 | --sr source]
    python pbe9.py decode "out.pbe9" "back.wav" [--float]
    python pbe9.py ladder "in.wav" "a folder" [--stereo] [--seconds 60] [--from 0]

`ladder` encodes the same stretch at eleven steps, decodes each, and prints the table above for it.

For speed, build the range coder beside the program: `gcc -O2 -shared -fPIC -o librc.so rangecoder.c` (Linux), or the same as `librc.dll` on Windows. Without it the same coder runs in pure Python and gives the same bytes, more slowly.

## How it works

**The transform.** The sound is cut into 20 ms frames by a lapped transform with a sine window, which is exact there and back.

**The ruler.** Each band's loudness is sent every frame, in steps of 3 dB, as a difference from the frame before. It is only the ruler the steps are measured against.

**The step.** Every coefficient is sent as a whole number of steps. The step in a band is `delta` times the band's loudness raised to `weight`, times the sound's usual loudness raised to one minus `weight`. At weight 1 every band is kept equally well, at great cost; at weight 0 the step is the same everywhere, and quiet bands fall silent first; 0.5 is between, and is the default because it measured best per bit.

**The coder.** An adaptive range coder. A band in which nothing is sent costs one cheap flag.

**Stereo, as a point on a circle.** Every half second each band finds the direction in which left and right move together most: its angle. Turned to that angle the band is a principal part and, at right angles to it, a remainder. Both are sent as above, the remainder measured on the principal's ruler, so that where it is far quieter it is the first thing to fall silent. The turn is exact.

The layout of a file is in `FORMAT.md`.

## Its names in the trade

None of the parts is new. A lapped transform quantised against band energies and range-coded is how most codecs since the 1990s work; turning a band to its principal direction is stereo by principal components. What is unusual here is what is left out: no noise filling, no model of the listener, no second engine for speech, and one dial.

## The lineage

PBE7 came first and is a different animal: at about 10 kbit/s it describes the sound (each band's loudness, a few placed partials, rests and beats) and the receiver rebuilds the rest from noise. On one listener's test it did very well against other codecs at that rate. It invents, on purpose, and so it has a ceiling. PBE9 began on 7 December 2026 from the question of how to spend more bits and get nearer, and from the rule "Do Not Invent". PBE7 and its instruments are not in this repository yet.

> The advantage of having one's own in-house sound codec is that, though it will not exceed the best, one may throw things against it and apologize to no-one but Father Time.
>
> User1

## IOU

What Polarus owes back to the work it stands on is kept in [`__IOU`](__IOU): to this house's Bureau-Banana frame and to the Imagophone, with thanks beyond the house to those whose ideas these are.

## Licence

MIT; see [LICENSE](LICENSE), kept also as [License .txt](License%20.txt), word for word. Eye Know You Sci, the piece in `listen`, is User1's own, shared here by him.

*Made by User1 (silberpunkt) and Eniamb.*
