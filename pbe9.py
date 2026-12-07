#!/usr/bin/env python3
# pbe9.py -- polar band energy, ninth build, all new: NOTHING INVENTED. By Eniamb, 7 December 2026, for User1 ("an all-new, your-way, pbe9.py").
#
#   python pbe9.py encode "<in.wav>" "<out.pbe9>" [--delta 0.35 | --card] [--weight 0.5] [--stereo] [--sr 16000 | --sr source]     (the source's own rate unless told)
#      with no settings: weight 0.5, step 0.35, the "normal punchcard" (see THE HOLECOUNT). --card finds the step that gives this sound such a card.
#   python pbe9.py decode "<in.pbe9>" "<out.wav>" [--room 0..1] [--float]
#   python pbe9.py ladder "<in.wav>" "<folder>" [--seconds 60] [--from 0] [--weight 0.5] [--stereo] [--sr source]                      (the same sound at every rung, measured)
#
# The idea (User1: "Do Not Invent"). PBE7 sends each band's loudness and a few placed partials, and the receiver fills the rest with
# noise from the room. Noise has a ceiling: no amount of description makes it the sound that was there. PBE9 sends the sound itself:
# every coefficient of the lapped transform, as a whole number of steps against its own band's loudness. One number sets the whole
# codec: DELTA, the step. A coarse step sends only the peaks and costs little; a fine step sends everything and approaches the source.
# What falls below half a step is not sent, and the receiver leaves it SILENT. It loses toward softness and never toward sound that
# was not there. There is no room, no coil, no scribble, no clock and no listener model here.
#
# For hearing what a room would add, the decoder can still be asked for one (--room 1 fills each band's unsent bins with noise up to
# the band's sent loudness). It is an experiment and is off unless asked for.
#
# The file: 'PBE9', then a header, the band edges, and five streams through the house's range coder (rcoder.py / rangecoder.c):
#   ENERGY   each band's loudness per 20 ms frame, in steps of ESTEP dB, as differences from the frame before
#   EMPTY    per band per frame: is anything in it sent at all (a silent band costs one cheap flag, not a bin each)
#   RAW      the bins of the bands that are not empty: whole steps, -L to +L
#   LONG     for a bin at -L or +L, how much further it goes: its size in binary places
#   PLACES   and the places themselves
# STEREO, BY THE ANGLE (after pbe7s.py; file 'PB9S'). Every half second each band finds the direction in which left and right move together
# most: its angle, a point on a circle. Turned to that angle the band is a PRINCIPAL part and, at right angles to it, a REMAINDER. Each is
# sent as PBE9 sends any sound, on the same ruler; so a quiet remainder is the first thing to fall silent at a coarse step, and the picture
# narrows toward the middle before anything else is lost. The turn is exact: with nothing coded, left and right come back as they went.
import sys, os, struct, subprocess
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rcoder as rc

MAGIC = b'PBE9'
ESTEP = 3.0                                  # dB; the loudness is only the ruler the steps are measured against, so it need not be fine
LE = 16; NE = 2 * LE + 1                     # loudness differences, held to 16 steps either way
LONGB = 20                                   # a long bin says how much further it goes as a size (how many binary places, up to 20) and then the places themselves
RUNGS = [2.0, 1.4, 1.0, 0.7, 0.5, 0.35, 0.25, 0.125, 0.0625, 0.03, 0.015]     # the ladder's steps, coarse to fine

def reach(delta):
    """L: how many steps a bin may take either way before it is called long. Wider where the step is finer."""
    return 15 if delta >= 0.5 else 31 if delta >= 0.2 else 63

def source_rate(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=sample_rate', '-of', 'csv=p=0', path], capture_output=True, text=True, check=True).stdout
    return int(out.split()[0])

def load(path, sr, seconds=None, start=0, stereo=False):
    """any sound ffmpeg can read, at the asked rate, as float32: folded to one channel, or (stereo) as two columns, left and right"""
    cmd = ['ffmpeg', '-v', 'error'] + (['-ss', str(start)] if start else []) + ['-i', path] + (['-t', str(seconds)] if seconds else []) + ['-ac', '2' if stereo else '1', '-ar', str(sr), '-f', 'f32le', '-']
    x = np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32).copy()
    return x.reshape(-1, 2) if stereo else x

# ---- the lapped transform: 20 ms frames, a sine window, exact there and back ---------------------------------------------------
def basis(H):
    n = np.arange(2 * H)[:, None]; k = np.arange(H)[None, :]
    return (np.sin(np.pi * (n + 0.5) / (2 * H)) * np.cos(np.pi / H * (n + 0.5 + H / 2) * (k + 0.5))).astype(np.float32)   # window times cosine
def mdct(x, H):
    nf = int(np.ceil(len(x) / H)) + 1; p = np.zeros((nf + 1) * H, np.float32); p[H:H + len(x)] = x
    B = basis(H); X = np.empty((nf, H), np.float32)
    for a in range(0, nf, 512):
        idx = (np.arange(a, min(nf, a + 512)) * H)[:, None] + np.arange(2 * H)[None, :]; X[a:a + len(idx)] = p[idx] @ B
    return X
def imdct(X, H, nsamp):
    nf = len(X); B = basis(H); y = np.zeros((nf + 1) * H, np.float32)
    for a in range(0, nf, 512):
        seg = (X[a:a + 512] @ B.T) * (2.0 / H)
        for i in range(len(seg)): y[(a + i) * H:(a + i + 2) * H] += seg[i]
    return y[H:H + nsamp]

# ---- the bands: even on the ear's own scale (ERB), up to 20 kHz or the rate's ceiling ------------------------------------------
def band_edges(sr, H):
    top = min(20000.0, sr / 2); nb = 24 if sr <= 16000 else 40; erb = lambda f: 21.4 * np.log10(1 + 0.00437 * f); inv = lambda e: (10 ** (e / 21.4) - 1) / 0.00437
    hz = inv(np.linspace(erb(0.0), erb(top), nb + 1)); e = np.round(hz / (sr / 2) * H).astype(int); e[0] = 0
    for i in range(1, len(e)): e[i] = max(e[i], e[i - 1] + 2)                # a band is two bins at least
    e = e[e <= H]; e[-1] = min(e[-1], H)
    return e
def band_of(edges, H):
    b = np.full(H, -1, int)
    for i in range(len(edges) - 1): b[edges[i]:edges[i + 1]] = i
    return b

# ---- encode -------------------------------------------------------------------------------------------------------------------
def encode(x, sr, delta, weight=1.0):
    H = sr // 50; peak = float(np.abs(x).max()) + 1e-9
    return encode_X(mdct(x / peak, H), sr, len(x), peak, delta, weight)

def encode_X(X, sr, nsamp, peak, delta, weight=1.0, ref=None, ruler=None):
    """the coefficients of a sound (already divided by its peak), coded. ruler, ref: another sound's sent loudness and usual loudness, when this
    sound is to be measured on that one's ruler (the stereo remainder on the principal's); it then sends no loudness of its own"""
    H = sr // 50; nf = len(X); edges = band_edges(sr, H); nb = len(edges) - 1; L = reach(delta)
    E = np.stack([np.sqrt((X[:, edges[b]:edges[b + 1]] ** 2).mean(1)) for b in range(nb)], 1)
    db = 20 * np.log10(E + 1e-9); floor = np.percentile(db, 99) - 96
    tgt = np.round(np.maximum(db, floor) / ESTEP).astype(np.int64); eq = np.zeros_like(tgt); dsym = np.zeros_like(tgt); prev = np.zeros(nb, np.int64)
    for t in range(nf):
        d = np.clip(tgt[t] - prev, -LE, LE); prev = prev + d; eq[t] = prev; dsym[t] = d + LE
    Eh = (10 ** (eq * ESTEP / 20)).astype(np.float32)
    if ruler is not None: Eh = ruler
    if ref is None: ref = float(np.sqrt((Eh[db > floor + 30] ** 2).mean())) if (db > floor + 30).any() else 1.0      # the sound's own usual loudness, for a step that is not wholly the band's
    St = delta * (Eh ** weight) * (ref ** (1 - weight))                    # THE STEP, per band per frame. weight 1: a share of the band's own loudness. weight 0: the same step of air everywhere.
    empty = np.zeros((nf, nb), np.int64); Q = np.zeros((nf, H), np.int64)
    for b in range(nb):
        q = np.round(X[:, edges[b]:edges[b + 1]] / St[:, b:b + 1]).astype(np.int64); q = np.clip(q, -(L + (1 << LONGB) - 2), L + (1 << LONGB) - 2)
        Q[:, edges[b]:edges[b + 1]] = q; empty[:, b] = ~(q != 0).any(1)
    bo = band_of(edges, H); used = bo >= 0
    live = (~empty.astype(bool))[:, bo[used]]                                # frame by bin: is this bin's band sent
    qv = Q[:, used][live]; bv = np.broadcast_to(bo[used][None, :], live.shape)[live]
    sym = np.clip(qv, -L, L) + L; far = np.abs(qv) >= L; lv = (np.abs(qv[far]) - L) + 1          # 1 or more
    size = np.floor(np.log2(lv)).astype(np.int64) if len(lv) else lv; rest = lv - (1 << size) if len(lv) else lv
    places = np.concatenate([(rest[i] >> np.arange(size[i])) & 1 for i in range(len(lv))]).astype(np.int64) if len(lv) and size.sum() else np.zeros(0, np.int64)
    streams = [rc.encode(dsym.ravel(), np.tile(np.arange(nb), nf), NE, 0, nb, nb) if ruler is None else b'',
               rc.encode(empty.ravel(), np.tile(np.arange(nb), nf), 2, nb, nb),
               rc.encode(sym, bv, 2 * L + 1, 0, nb, 1) if len(sym) else b'',
               rc.encode(size, bv[far], LONGB + 1, 0, nb) if len(lv) else b'',
               rc.encode(places, np.zeros(len(places), np.int64), 2, 0, 1) if len(places) else b'']
    return dict(sr=sr, H=H, nsamp=nsamp, nf=nf, nb=nb, peak=peak, delta=delta, weight=weight, ref=ref, L=L, edges=edges, Eh=Eh, streams=streams, counts=(int(len(sym)), int(len(lv)), int(len(places))))

def pack(e):
    out = [MAGIC + struct.pack('<IIIIHHfffff', e['sr'], e['H'], e['nsamp'], e['nf'], e['nb'], e['L'], e['peak'], e['delta'], ESTEP, e['weight'], e['ref']),
           np.asarray(e['edges'], '<u2').tobytes(), struct.pack('<III', *e['counts'])]
    for s in e['streams']: out += [struct.pack('<I', len(s)), s]
    return b''.join(out)

def write(path, e):
    data = pack_stereo(e) if 'angles' in e else pack(e)
    with open(path, 'wb') as f: f.write(data)
    secs = e['nsamp'] / e['sr']; r = dict(bytes=len(data), kbit_s=round(len(data) * 8 / secs / 1000, 2))
    if 'angles' in e: r['parts'] = dict(angles=len(e['angles']), principal=len(pack(e['P'])), remainder=len(pack(e['Q'])))
    else: r['streams'] = {n: len(s) for n, s in zip(['energy', 'empty', 'raw', 'long', 'places'], e['streams'])}
    return r

# ---- decode -------------------------------------------------------------------------------------------------------------------
def unpack(data, room=0.0, ruler=None):
    """the bytes of one sound, back to its coefficients (still divided by its peak). ruler: the loudness to measure by, for a sound that sent none"""
    import io; f = io.BytesIO(data)
    assert f.read(4) == MAGIC; sr, H, nsamp, nf, nb, L, peak, delta, estep, weight, ref = struct.unpack('<IIIIHHfffff', f.read(40))
    edges = np.frombuffer(f.read(2 * (nb + 1)), '<u2').astype(int); nsym, nlong, nplaces = struct.unpack('<III', f.read(12)); S = []
    for _ in range(5): n = struct.unpack('<I', f.read(4))[0]; S.append(f.read(n))
    if len(S[0]): Eh = (10 ** (np.cumsum(rc.decode(S[0], np.tile(np.arange(nb), nf), NE, 0, nb, nb).reshape(nf, nb).astype(np.int64) - LE, axis=0) * estep / 20)).astype(np.float32)
    else: Eh = ruler; room = 0.0
    empty = rc.decode(S[1], np.tile(np.arange(nb), nf), 2, nb, nb).reshape(nf, nb).astype(bool)
    bo = band_of(edges, H); used = bo >= 0; live = (~empty)[:, bo[used]]; bv = np.broadcast_to(bo[used][None, :], live.shape)[live]
    assert len(bv) == nsym
    q = (rc.decode(S[2], bv, 2 * L + 1, 0, nb, 1).astype(np.int64) - L) if nsym else np.zeros(0, np.int64)
    far = np.abs(q) >= L
    if nlong:
        size = rc.decode(S[3], bv[far], LONGB + 1, 0, nb).astype(np.int64); places = rc.decode(S[4], np.zeros(nplaces, np.int64), 2, 0, 1).astype(np.int64) if nplaces else np.zeros(0, np.int64)
        at = np.concatenate([[0], np.cumsum(size)]); rest = np.array([int((places[at[i]:at[i + 1]] << np.arange(size[i])).sum()) for i in range(nlong)], np.int64)
        q[far] += np.sign(q[far]) * ((1 << size) + rest - 1)
    Qu = np.zeros(live.shape, np.int64); Qu[live] = q; X = np.zeros((nf, H), np.float32)
    St = delta * (Eh ** weight) * (ref ** (1 - weight)); X[:, used] = Qu * St[:, bo[used]]
    if room > 0:                                                             # THE ROOM, ONLY IF ASKED FOR: an experiment, to hear what invention would add
        rng = np.random.default_rng(1)
        for b in range(nb):
            sl = slice(edges[b], edges[b + 1]); w = edges[b + 1] - edges[b]; blank = X[:, sl] == 0
            lack = np.maximum(0.0, (Eh[:, b] ** 2) * w - (X[:, sl] ** 2).sum(1)); n0 = np.maximum(blank.sum(1), 1)
            X[:, sl] += blank * rng.standard_normal((nf, w)).astype(np.float32) * (room * np.sqrt(lack / n0))[:, None]
    return X, dict(sr=sr, H=H, nsamp=nsamp, peak=peak, nb=nb, edges=edges, Eh=Eh)

def decode_file(path, room=0.0):
    """the sound (one column, or two for a stereo file) and its rate"""
    data = open(path, 'rb').read()
    if data[:4] == MAGIC2: return decode_stereo(data, room)
    X, m = unpack(data, room); return imdct(X, m['H'], m['nsamp']) * m['peak'], m['sr']

# ---- stereo, by the angle -------------------------------------------------------------------------------------------------------
MAGIC2 = b'PB9S'
BLK = 25                                     # frames per angle: half a second
NANG = 32                                    # angle steps over half a turn: 5.6 degrees each
def turn_table(idx, nf, edges, H):
    """cosine and sine for every frame and bin, from the angle steps (one per band per half second)"""
    bo = band_of(edges, H); a = (idx * (np.pi / NANG))[np.minimum(np.arange(nf) // BLK, len(idx) - 1)]     # frame by band
    ab = np.zeros((nf, H), np.float32); ab[:, bo >= 0] = a[:, bo[bo >= 0]]; return np.cos(ab), np.sin(ab)
def encode_stereo(x2, sr, delta, weight=1.0):
    H = sr // 50; peak = float(np.abs(x2).max()) + 1e-9; XL = mdct(x2[:, 0] / peak, H); XR = mdct(x2[:, 1] / peak, H); nf = len(XL); edges = band_edges(sr, H); nb = len(edges) - 1
    nblk = int(np.ceil(nf / BLK)); idx = np.zeros((nblk, nb), np.int64)
    for k in range(nblk):
        for b in range(nb):
            l = XL[k * BLK:(k + 1) * BLK, edges[b]:edges[b + 1]]; r = XR[k * BLK:(k + 1) * BLK, edges[b]:edges[b + 1]]
            a = 0.5 * np.arctan2(2 * float((l * r).sum()), float((l * l).sum() - (r * r).sum()))            # the direction they move together in most
            idx[k, b] = int(np.round(a / (np.pi / NANG))) % NANG
    c, s = turn_table(idx, nf, edges, H); P = c * XL + s * XR; Q = c * XR - s * XL
    eP = encode_X(P, sr, len(x2), peak, delta, weight); eQ = encode_X(Q, sr, len(x2), peak, delta, weight, ref=eP['ref'], ruler=eP['Eh'])     # the remainder on the principal's ruler: where it is far quieter than the principal, it is silent
    ang = rc.encode(idx.ravel(), np.tile(np.arange(nb), nblk), NANG, nb, nb)
    return dict(sr=sr, H=H, nsamp=len(x2), nf=nf, nb=nb, peak=peak, delta=delta, weight=weight, angles=ang, nblk=nblk, P=eP, Q=eQ, edges=edges)
def pack_stereo(e):
    p = pack(e['P']); q = pack(e['Q'])
    return MAGIC2 + struct.pack('<IIIIHHHH', e['sr'], e['H'], e['nsamp'], e['nf'], e['nb'], BLK, NANG, e['nblk']) + struct.pack('<I', len(e['angles'])) + e['angles'] + struct.pack('<I', len(p)) + p + struct.pack('<I', len(q)) + q
def decode_stereo(data, room=0.0):
    sr, H, nsamp, nf, nb, blk, nang, nblk = struct.unpack('<IIIIHHHH', data[4:28]); o = 28; parts = []
    for _ in range(3): n = struct.unpack('<I', data[o:o + 4])[0]; parts.append(data[o + 4:o + 4 + n]); o += 4 + n
    idx = rc.decode(parts[0], np.tile(np.arange(nb), nblk), nang, nb, nb).reshape(nblk, nb).astype(np.int64)
    P, m = unpack(parts[1], room); Q, _ = unpack(parts[2], 0.0, ruler=m['Eh']); c, s = turn_table(idx, nf, m['edges'], H)
    XL = c * P - s * Q; XR = s * P + c * Q
    return np.stack([imdct(XL, H, nsamp), imdct(XR, H, nsamp)], 1) * m['peak'], sr

def save(path, y, sr, as_float=False):
    from scipy.io import wavfile
    if as_float: wavfile.write(path, sr, y.astype(np.float32)); return '32-bit float, 1:1'
    m = float(np.abs(y).max()); held = 0.0
    if m > 0.999: held = 20 * np.log10(0.999 / m); y = y * (0.999 / m)
    wavfile.write(path, sr, np.round(y * 32767).astype(np.int16)); return '16-bit, 1:1' if held == 0 else f'16-bit, held {held:.2f} dB so as not to clip'

# ---- the card -------------------------------------------------------------------------------------------------------------------
# THE HOLECOUNT (User1, 7 xii 2026: "If one of these looks like a lightly used classic punchcard, I will like it. Below that ... Card falls
# apart. Above that, blank card."). The picture of a sound is its loudness band by band, frame by frame. A HOLE is a cell of that picture
# where the decode is more than 10 dB from the source. The share of cells that are holes names the card. The edges below were set to his
# ears on three pieces (the step he called sweetness itself gave 0.7 to 2.7% holes), not to the statistics of real cards.
HOLE_DB = 10.0
CARDS = [(0.5, 'blank card'), (5.0, 'normal punchcard'), (20.0, 'heavily punched'), (101.0, 'falls apart')]
def card_of(pct): return next(name for edge, name in CARDS if pct < edge)
def holes(x, y, sr):
    """the share of cells, in percent, where the decode is more than HOLE_DB from the source (two channels: each counted, then averaged)"""
    if x.ndim == 2: return float(np.mean([holes(x[:, i], y[:, i], sr) for i in (0, 1)]))
    n = min(len(x), len(y)); H = sr // 50; e = band_edges(sr, H); nb = len(e) - 1; A = mdct(x[:n], H); B = mdct(y[:n], H)
    da = 20 * np.log10(np.stack([np.sqrt((A[:, e[b]:e[b + 1]] ** 2).mean(1)) for b in range(nb)], 1) + 1e-9); db = 20 * np.log10(np.stack([np.sqrt((B[:, e[b]:e[b + 1]] ** 2).mean(1)) for b in range(nb)], 1) + 1e-9)
    fl = np.percentile(da, 99) - 70; return float((np.abs(np.maximum(db, fl) - np.maximum(da, fl)) > HOLE_DB).mean() * 100)
def step_for_card(x, sr, weight, stereo, aim=2.0):
    """the step at which this sound's card has about `aim` percent holes, found by halving on its middle half minute"""
    n = len(x); a = max(0, n // 2 - 15 * sr); seg = x[a:a + 30 * sr]; lo, hi = 0.1, 1.5; p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_card_tmp.pbe9')
    for _ in range(7):
        mid = float(np.sqrt(lo * hi)); write(p, encode_stereo(seg, sr, mid, weight) if stereo else encode(seg, sr, mid, weight)); y, _ = decode_file(p)
        if holes(seg, y, sr) > aim: hi = mid
        else: lo = mid
    os.remove(p); return round(float(np.sqrt(lo * hi)), 3)

def measure(x, y, sr):
    """how near: the noise under the signal overall (SNR), and band by band per frame, the share within 1 and 3 dB of the source's loudness.
    For two channels: each channel measured and the two averaged; and how alike left and right are (their correlation), source and decode."""
    if x.ndim == 2:
        n = min(len(x), len(y)); a = measure(x[:n, 0], y[:n, 0], sr); b = measure(x[:n, 1], y[:n, 1], sr); r = {k: round((a[k] + b[k]) / 2, 1) for k in a}
        r['snr_db'] = round(float(10 * np.log10((x[:n] ** 2).sum() / (((x[:n] - y[:n]) ** 2).sum() + 1e-20))), 1)
        r['alike_source'] = round(float(np.corrcoef(x[:n, 0], x[:n, 1])[0, 1]), 2); r['alike_decode'] = round(float(np.corrcoef(y[:n, 0], y[:n, 1])[0, 1]), 2); return r
    n = min(len(x), len(y)); x = x[:n]; y = y[:n]; snr = 10 * np.log10((x ** 2).sum() / (((x - y) ** 2).sum() + 1e-20))
    H = sr // 50; edges = band_edges(sr, H); nb = len(edges) - 1; A = mdct(x, H); B = mdct(y, H)
    ea = np.stack([np.sqrt((A[:, edges[b]:edges[b + 1]] ** 2).mean(1)) for b in range(nb)], 1); eb = np.stack([np.sqrt((B[:, edges[b]:edges[b + 1]] ** 2).mean(1)) for b in range(nb)], 1)
    da = 20 * np.log10(ea + 1e-9); dbb = 20 * np.log10(eb + 1e-9); livec = da > np.percentile(da, 99) - 70; D = np.abs(dbb - da)[livec]
    kept = 100 * (B ** 2).sum() / ((A ** 2).sum() + 1e-20)
    return dict(snr_db=round(float(snr), 1), within_1_db=round(float((D <= 1).mean() * 100), 1), within_3_db=round(float((D <= 3).mean() * 100), 1), energy_kept_pct=round(float(kept), 1))

if __name__ == '__main__':
    a = sys.argv; cmd = a[1]; opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d; st = '--stereo' in a
    enc = lambda x, sr, d, w: encode_stereo(x, sr, d, w) if st else encode(x, sr, d, w)
    if cmd == 'encode':
        v = opt('--sr', 'source'); sr = source_rate(a[2]) if v == 'source' else int(v)
        x = load(a[2], sr, stereo=st); wt = float(opt('--weight', 0.5)); d = float(opt('--delta', 0.35))
        if '--card' in a: d = step_for_card(x, sr, wt, st); print(f'the step for a normal punchcard here: {d:g}')
        print(write(a[3], enc(x, sr, d, wt)))
    elif cmd == 'decode':
        y, sr = decode_file(a[2], room=float(opt('--room', 0))); print(save(a[3], y, sr, '--float' in a))
    elif cmd == 'ladder':
        v = opt('--sr', 'source'); sr = source_rate(a[2]) if v == 'source' else int(v); secs = float(opt('--seconds', 60)); start = float(opt('--from', 0))
        x = load(a[2], sr, secs, start, st); os.makedirs(a[3], exist_ok=True); wt = float(opt('--weight', 0.5)); tag = 'stereo, ' if st else ''
        stem = os.path.splitext(os.path.basename(a[2]))[0].strip(); save(os.path.join(a[3], f'{stem} - the source, {tag}{sr} Hz .wav'), x, sr)
        print(f'{stem}: {len(x) / sr:.1f} s from {start:g} s, at {sr} Hz, {"two channels by the angle" if st else "one channel"}, weight {wt:g}')
        print('  step    kbit/s    SNR dB   bands within 1 dB   within 3 dB   energy kept   holes   the card            ' + ('   left-right likeness (source, decode)   remainder share of bytes' if st else ''))
        for d in RUNGS:
            p = os.path.join(a[3], f'{stem} - {tag}weight {wt:g}, step {d:g} .pbe9'); w = write(p, enc(x, sr, d, wt)); y, _ = decode_file(p); m = measure(x, y, sr)
            save(os.path.join(a[3], f'{stem} - {tag}weight {wt:g}, step {d:g}, {w["kbit_s"]:.0f} kbit .wav'), y, sr)
            more = f'   {m["alike_source"]:>+12.2f}, {m["alike_decode"]:+.2f}   {100 * w["parts"]["remainder"] / w["bytes"]:>22.0f}%' if st else ''
            hp = holes(x, y, sr)
            print(f'  {d:<7g} {w["kbit_s"]:>6.1f}   {m["snr_db"]:>6.1f}   {m["within_1_db"]:>10.1f}%   {m["within_3_db"]:>10.1f}%   {m["energy_kept_pct"]:>8.1f}%   {hp:>5.1f}%  {card_of(hp):<18}' + more)
