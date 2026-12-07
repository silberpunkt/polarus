/* rangecoder.c -- an adaptive range coder for the PBE7 streams. The file is real bytes now.
 *
 *   gcc -O2 -shared -fPIC -o librc.so rangecoder.c          (Linux / the sandbox)
 *   gcc -O2 -shared -o librc.dll rangecoder.c                (Windows, mingw)
 *   cl /O2 /LD /Felibrc.dll rangecoder.c                                        (Windows, MSVC)
 *
 * Subbotin's carryless range coder (32-bit), with one adaptive frequency table per
 * context. A symbol's context is  base[i], the previous symbol of the same stream `stride`
 * positions back (nsym when there is none), and -- when stride2 > 0 -- whether the symbol
 * stride2 back (the neighbouring band, usually) was below, at or above the middle of the
 * alphabet; so the decoder can rebuild every context from what it has already decoded. rcoder.py carries the same
 * algorithm in pure Python for machines without a compiler; the bytes are identical.
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define TOP (1u << 24)
#define BOT (1u << 16)
#define INC 24
#define LIMIT 60000

typedef struct { uint32_t low, range, code; uint8_t *out; size_t n, cap; const uint8_t *in; size_t inpos, inlen; } rc_t;

static void put(rc_t *r, uint8_t b) { if (r->n == r->cap) { r->cap = r->cap ? r->cap * 2 : 1 << 16; r->out = realloc(r->out, r->cap); } r->out[r->n++] = b; }
static uint8_t get(rc_t *r) { return r->inpos < r->inlen ? r->in[r->inpos++] : 0; }

static void enc_norm(rc_t *r) {
    while ((r->low ^ (r->low + r->range)) < TOP || (r->range < BOT && ((r->range = -r->low & (BOT - 1)), 1))) {
        put(r, r->low >> 24); r->low <<= 8; r->range <<= 8;
    }
}
static void dec_norm(rc_t *r) {
    while ((r->low ^ (r->low + r->range)) < TOP || (r->range < BOT && ((r->range = -r->low & (BOT - 1)), 1))) {
        r->code = (r->code << 8) | get(r); r->low <<= 8; r->range <<= 8;
    }
}
static void model_update(uint32_t *f, int nsym, int s) {
    f[s] += INC; uint32_t tot = 0; for (int k = 0; k < nsym; k++) tot += f[k];
    if (tot > LIMIT) for (int k = 0; k < nsym; k++) f[k] = (f[k] + 1) >> 1;
}

/* encode n symbols; returns byte count written into *out (malloc'd; free with rc_free) */
static int q3(int s, int nsym) { int mid = nsym / 2; return s < mid ? 0 : (s == mid ? 1 : 2); }
size_t rc_encode(const int32_t *sym, const int32_t *base, size_t n, int nsym, int stride, int nbase, int stride2, uint8_t **out) {
    int nctx = nbase * (nsym + 1) * 4;
    uint32_t *F = malloc(sizeof(uint32_t) * nctx * nsym);
    for (int i = 0; i < nctx * nsym; i++) F[i] = 1;
    rc_t r = { 0, 0xFFFFFFFFu, 0, NULL, 0, 0, NULL, 0, 0 };
    for (size_t i = 0; i < n; i++) {
        int prev = (stride > 0 && i >= (size_t)stride) ? sym[i - stride] : nsym;
        int p2 = (stride2 > 0 && i >= (size_t)stride2) ? q3(sym[i - stride2], nsym) : 3;
        uint32_t *f = F + ((size_t)(base[i] * (nsym + 1) + prev) * 4 + p2) * nsym;
        uint32_t tot = 0, cum = 0; for (int k = 0; k < nsym; k++) tot += f[k];
        for (int k = 0; k < sym[i]; k++) cum += f[k];
        r.range /= tot; r.low += cum * r.range; r.range *= f[sym[i]];
        enc_norm(&r);
        model_update(f, nsym, sym[i]);
    }
    for (int i = 0; i < 4; i++) { put(&r, r.low >> 24); r.low <<= 8; }
    free(F); *out = r.out; return r.n;
}

void rc_decode(const uint8_t *in, size_t inlen, const int32_t *base, size_t n, int nsym, int stride, int nbase, int stride2, int32_t *sym) {
    int nctx = nbase * (nsym + 1) * 4;
    uint32_t *F = malloc(sizeof(uint32_t) * nctx * nsym);
    for (int i = 0; i < nctx * nsym; i++) F[i] = 1;
    rc_t r = { 0, 0xFFFFFFFFu, 0, NULL, 0, 0, in, 0, inlen };
    for (int i = 0; i < 4; i++) r.code = (r.code << 8) | get(&r);
    for (size_t i = 0; i < n; i++) {
        int prev = (stride > 0 && i >= (size_t)stride) ? sym[i - stride] : nsym;
        int p2 = (stride2 > 0 && i >= (size_t)stride2) ? q3(sym[i - stride2], nsym) : 3;
        uint32_t *f = F + ((size_t)(base[i] * (nsym + 1) + prev) * 4 + p2) * nsym;
        uint32_t tot = 0; for (int k = 0; k < nsym; k++) tot += f[k];
        r.range /= tot; uint32_t v = (r.code - r.low) / r.range; if (v >= tot) v = tot - 1;
        uint32_t cum = 0; int s = 0; while (s < nsym - 1 && cum + f[s] <= v) { cum += f[s]; s++; }
        r.low += cum * r.range; r.range *= f[s];
        dec_norm(&r);
        model_update(f, nsym, s);
        sym[i] = s;
    }
    free(F);
}
void rc_free(uint8_t *p) { free(p); }
