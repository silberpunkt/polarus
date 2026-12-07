#!/usr/bin/env python3
# rcoder.py -- the adaptive range coder behind PBE7, from Python.
#
# Uses librc.so / librc.dll (built from rangecoder.c) when it sits beside this
# file; otherwise the same algorithm in pure Python, byte-identical and ~100x slower.
#
#   encode(sym, base, nsym, stride, nbase, stride2=0) -> bytes
#   decode(data, base, nsym, stride, nbase, stride2=0) -> np.int32 symbols
#
# A symbol's context is base[i]*(nsym+1) + the symbol `stride` places earlier in the same
# stream (nsym if none), and, with stride2, whether the symbol stride2 back (the neighbouring band)
# was below, at or above the alphabet's middle. Streams are laid out frame-major, so stride = bands
# per frame means "same band, previous frame" and stride2 = 1 means "the band just below".
import os, ctypes, numpy as np
_here = os.path.dirname(os.path.abspath(__file__))
_lib = None
for name in ('librc.so', 'librc.dll', 'rc.dll'):
    p = os.path.join(_here, name)
    if os.path.exists(p):
        try:
            _lib = ctypes.CDLL(p)
            _lib.rc_encode.restype = ctypes.c_size_t
            _lib.rc_encode.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
            _lib.rc_decode.restype = None
            _lib.rc_decode.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
            _lib.rc_free.argtypes = [ctypes.c_void_p]
            break
        except OSError:
            _lib = None

def encode(sym, base, nsym, stride, nbase, stride2=0):
    sym = np.ascontiguousarray(sym, dtype=np.int32); base = np.ascontiguousarray(base, dtype=np.int32)
    assert sym.min() >= 0 and sym.max() < nsym and base.max() < nbase
    if _lib is not None:
        out = ctypes.c_void_p()
        n = _lib.rc_encode(sym.ctypes.data, base.ctypes.data, len(sym), nsym, stride, nbase, stride2, ctypes.byref(out))
        data = ctypes.string_at(out, n); _lib.rc_free(out); return data
    return _py_encode(sym, base, nsym, stride, nbase, stride2)

def decode(data, base, nsym, stride, nbase, stride2=0):
    base = np.ascontiguousarray(base, dtype=np.int32); n = len(base)
    sym = np.zeros(n, np.int32)
    if _lib is not None:
        buf = ctypes.create_string_buffer(bytes(data), len(data))
        _lib.rc_decode(buf, len(data), base.ctypes.data, n, nsym, stride, nbase, stride2, sym.ctypes.data); return sym
    return _py_decode(data, base, nsym, stride, nbase, stride2)

# ---- the same thing in Python -------------------------------------------------------
TOP, BOT, INC, LIMIT, M32 = 1 << 24, 1 << 16, 24, 60000, 0xFFFFFFFF
def _update(f, s):
    f[s] += INC
    if sum(f) > LIMIT:
        for k in range(len(f)): f[k] = (f[k] + 1) >> 1
def _q3(s, nsym):
    mid = nsym // 2; return 0 if s < mid else (1 if s == mid else 2)
def _py_encode(sym, base, nsym, stride, nbase, stride2=0):
    F = {}; low, rng = 0, M32; out = bytearray()
    for i in range(len(sym)):
        prev = sym[i - stride] if stride > 0 and i >= stride else nsym
        p2 = _q3(int(sym[i - stride2]), nsym) if stride2 > 0 and i >= stride2 else 3
        key = (int(base[i]) * (nsym + 1) + int(prev)) * 4 + p2; f = F.get(key)
        if f is None: f = F[key] = [1] * nsym
        s = int(sym[i]); tot = sum(f); cum = sum(f[:s])
        rng //= tot; low = (low + cum * rng) & M32; rng = (rng * f[s]) & M32
        while True:
            if (low ^ ((low + rng) & M32)) < TOP: pass
            elif rng < BOT: rng = (-low) & (BOT - 1)
            else: break
            out.append(low >> 24); low = (low << 8) & M32; rng = (rng << 8) & M32
        _update(f, s)
    for _ in range(4): out.append(low >> 24); low = (low << 8) & M32
    return bytes(out)
def _py_decode(data, base, nsym, stride, nbase, stride2=0):
    F = {}; low, rng = 0, M32; pos = 0; n = len(base); sym = np.zeros(n, np.int32)
    def get():
        nonlocal pos
        b = data[pos] if pos < len(data) else 0; pos += 1; return b
    code = 0
    for _ in range(4): code = ((code << 8) | get()) & M32
    for i in range(n):
        prev = int(sym[i - stride]) if stride > 0 and i >= stride else nsym
        p2 = _q3(int(sym[i - stride2]), nsym) if stride2 > 0 and i >= stride2 else 3
        key = (int(base[i]) * (nsym + 1) + prev) * 4 + p2; f = F.get(key)
        if f is None: f = F[key] = [1] * nsym
        tot = sum(f); rng //= tot; v = ((code - low) & M32) // rng
        if v >= tot: v = tot - 1
        cum = 0; s = 0
        while s < nsym - 1 and cum + f[s] <= v: cum += f[s]; s += 1
        low = (low + cum * rng) & M32; rng = (rng * f[s]) & M32
        while True:
            if (low ^ ((low + rng) & M32)) < TOP: pass
            elif rng < BOT: rng = (-low) & (BOT - 1)
            else: break
            code = ((code << 8) | get()) & M32; low = (low << 8) & M32; rng = (rng << 8) & M32
        _update(f, s); sym[i] = s
    return sym

if __name__ == '__main__':
    rng_ = np.random.default_rng(0); n = 200000
    base = rng_.integers(0, 24, n); sym = np.clip(np.round(rng_.normal(8, 1.5, n)), 0, 16).astype(np.int32)
    d = encode(sym, base, 17, 24, 24, 1); back = decode(d, base, 17, 24, 24, 1)
    print('C' if _lib else 'python', len(d), 'bytes for', n, 'symbols;', 'roundtrip', 'ok' if (back == sym).all() else 'FAILED')
    if _lib:
        d2 = _py_encode(sym[:3000], base[:3000], 17, 24, 24, 1); d1 = encode(sym[:3000], base[:3000], 17, 24, 24, 1)
        print('python and C agree:', d1 == d2, '| python decodes C:', (_py_decode(d1, base[:3000], 17, 24, 24, 1) == sym[:3000]).all())
