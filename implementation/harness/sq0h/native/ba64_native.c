/*
 * ba64_native.c -- compiled BA64 kernels: the same computations as sq0h/ba64.py.
 *
 * Purpose: separate the verifier's METHOD cost from the Python VEHICLE cost
 * (owner decision D-exp-framework-04). Every function here must return the
 * same bits as its namesake in sq0h/ba64.py, or raise the same exception
 * class with the same message through the wrapper (sq0h/native/__init__.py),
 * which maps the error code and value of ba64n_err; the tests in
 * tests/test_native_ba64.py check that on formal's vectors and on random cases.
 *
 * Source read: eca.spec.uncertainty section 7, Rule 7.1, on ws/formal @ 09f4922
 * (architecture/spec/uncertainty.md), and sq0h/ba64.py. Formal's executable
 * reference (uncertainty/reference.py) and ref-impl's eca/core were NOT read.
 * This file is therefore a second implementation of sq0h.ba64 by the same
 * author, not an independent one: agreement with sq0h.ba64 is evidence that the
 * vehicle changed nothing, not evidence about the specification.
 *
 * Fixed by Rule 7.1:
 *  - up(x o y) = nextUp(RN(x o y)), down(x o y) = nextDown(RN(x o y));
 *  - every sum is evaluated left to right in increasing index order and its
 *    first term enters unchanged;
 *  - no FMA, no extended precision, no reassociation;
 *  - in an upper bound a zero factor of a magnitude product is exact
 *    (0 * inf is 0 before rounding); any other NaN in an upper bound is +inf;
 *  - a NaN in a lower bound makes the rule inapplicable: an error code here,
 *    never a value;
 *  - round-to-nearest-even with gradual underflow, probed before every
 *    array-level call (fp_guard).
 * Free, because Rule 7.1 allows it: the order in which INDEPENDENT sums are
 * advanced. The kernels advance two rows (or two entries (i, j) of R A) per
 * SSE2 register, tile rows and columns for the cache, and never split,
 * reorder or regroup the terms of one sum.
 *
 * nextUp/nextDown: the scalar paths call libm nextafter(x, +-inf); the SSE2
 * paths use the bit form (v_nu: x + 0.0 maps -0 to +0, then bits +- 1, and
 * minpd maps the +inf case and any NaN to +inf). ba64n_selftest compares the
 * two on the boundary cases at every load, and the tests compare both with
 * Python's math.nextafter on random bit patterns. The bit form is correct only
 * without DAZ/FTZ, which fp_guard refuses.
 *
 * Prototype limits:
 *  - x86-64 baseline SSE2 only (2 lanes): no AVX, AVX2 or AVX-512, although
 *    the host has them, so that the object cannot contain an FMA by
 *    construction. Wider vectors would change the vehicle cost, not the method.
 *  - single thread. Independent sums could run on several cores (Rule 7.1
 *    allows it); not built.
 *  - other ISAs compile to the scalar paths (no MXCSR probe there); not
 *    compiled or tested on another ISA.
 *
 * Build: build.sh (-std=c11 -O2 -ffp-contract=off -fno-fast-math, x86-64
 * baseline, -mno-fma, -mno-80387). build.sh rejects an object that contains
 * an FMA or x87 instruction.
 */
#include <float.h>
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(__FAST_MATH__)
#error "BA64 must not be compiled with -ffast-math (Rule 7.1 item 3)"
#endif
#if !defined(FLT_EVAL_METHOD) || FLT_EVAL_METHOD != 0
#error "BA64 needs FLT_EVAL_METHOD == 0: no extended precision (Rule 7.1 item 3)"
#endif

#if defined(__SSE2__)
#include <emmintrin.h>
#define BA64N_SSE2 1
#else
#define BA64N_SSE2 0
#endif
#if defined(__SSE__) && (defined(__x86_64__) || defined(__i386__))
#include <xmmintrin.h>
#define BA64N_MXCSR 1
#else
#define BA64N_MXCSR 0
#endif

#ifndef BA64N_BUILD_FLAGS
#define BA64N_BUILD_FLAGS "unknown (not built by build.sh)"
#endif

#define BA64N_ABI 2
#define AINL static inline __attribute__((always_inline))

typedef ptrdiff_t idx;

/* Error codes; the wrapper maps them to exceptions. */
enum {
    E_OK = 0,
    E_NAN_LOWER = 1,   /* NaN in a lower bound: Inapplicable */
    E_DIV_NONPOS = 2,  /* divisor lower bound not positive: Inapplicable */
    E_GAMMA = 3,       /* gamma_n with n u >= 1: Inapplicable */
    E_THETA = 4,       /* theta >= 1: Inapplicable */
    E_SINGULAR = 5,    /* ||A^-1|| eps_A >= 1: Inapplicable */
    E_ZERODIV = 6,     /* mirrors Python's ZeroDivisionError in ba64.div_down */
    E_DOMAIN = 7,      /* mirrors Python's math.sqrt ValueError in ba64.sqrt_up */
    E_FPMODE = 8,      /* floating-point mode is not RN with gradual underflow */
    E_NOMEM = 9
};

/* First error wins; `val` is the offending value for the message
 * (divisor lower bound, theta), as sq0h.ba64 puts it in its exception text. */
typedef struct {
    int code;
    double val;
} ba64n_err;

static inline void seterr_v(ba64n_err *err, int code, double val)
{
    if (err->code == E_OK) {
        err->code = code;
        err->val = val;
    }
}

static inline void seterr(ba64n_err *err, int code) { seterr_v(err, code, NAN); }

/* ------------------------------------------------------------------------- */
/* Scalar operations (libm nextafter)                                          */
/* ------------------------------------------------------------------------- */

static inline double nu(double x) { return nextafter(x, INFINITY); }
static inline double nd(double x) { return nextafter(x, -INFINITY); }

/* up of an already rounded RN result: NaN -> +inf, then nextUp. */
static inline double s_up(double s) { return s != s ? INFINITY : nu(s); }

/* down of an already rounded RN result: NaN -> inapplicable. */
static inline double s_down(double s, ba64n_err *err)
{
    if (s != s) {
        seterr(err, E_NAN_LOWER);
        return NAN;
    }
    return nd(s);
}

/* up(a*b) for non-negative magnitudes, zero factor exact (Rule 7.1 item 6). */
static inline double s_mulmag_up(double a, double b)
{
    if (a == 0.0 || b == 0.0)
        return nu(0.0);
    return s_up(a * b);
}

/* max of two values, NaN-propagating (numpy.maximum). */
static inline double s_max2(double a, double b)
{
    if (a != a || b != b)
        return NAN;
    return a >= b ? a : b;
}

double ba64n_add_up(double a, double b, ba64n_err *err) { (void)err; return s_up(a + b); }
double ba64n_sub_up(double a, double b, ba64n_err *err) { (void)err; return s_up(a - b); }

double ba64n_mul_up(double a, double b, ba64n_err *err)
{
    (void)err;
    return s_mulmag_up(a, b);
}

double ba64n_div_up(double a, double b, ba64n_err *err)
{
    if (!(b > 0.0)) {
        seterr_v(err, E_DIV_NONPOS, b);
        return NAN;
    }
    return s_up(a / b);
}

double ba64n_sqrt_up(double a, ba64n_err *err)
{
    if (a != a)
        return INFINITY;
    if (a < 0.0) { /* sq0h.ba64 calls math.sqrt, which raises ValueError */
        seterr(err, E_DOMAIN);
        return NAN;
    }
    return nu(sqrt(a));
}

double ba64n_add_down(double a, double b, ba64n_err *err) { return s_down(a + b, err); }
double ba64n_sub_down(double a, double b, ba64n_err *err) { return s_down(a - b, err); }

double ba64n_mul_down(double a, double b, ba64n_err *err)
{
    if (a == 0.0 || b == 0.0)
        return nd(0.0);
    return s_down(a * b, err);
}

double ba64n_div_down(double a, double b, ba64n_err *err)
{
    if (b != b || a != a) {
        seterr(err, E_NAN_LOWER);
        return NAN;
    }
    if (b == 0.0) { /* sq0h.ba64 divides Python floats: ZeroDivisionError */
        seterr(err, E_ZERODIV);
        return NAN;
    }
    return s_down(a / b, err);
}

double ba64n_sqrt_down(double a, ba64n_err *err)
{
    if (a != a) {
        seterr(err, E_NAN_LOWER);
        return NAN;
    }
    return nd(sqrt(a < 0.0 ? 0.0 : a));
}

double ba64n_sum_up(idx n, const double *t, idx ts, ba64n_err *err)
{
    (void)err;
    if (n <= 0)
        return 0.0;
    double s = t[0];
    for (idx k = 1; k < n; ++k)
        s = s_up(s + t[k * ts]);
    return s;
}

double ba64n_sum_down(idx n, const double *t, idx ts, ba64n_err *err)
{
    if (n <= 0)
        return 0.0;
    double s = t[0];
    for (idx k = 1; k < n; ++k) {
        s = s_down(s + t[k * ts], err);
        if (err->code)
            return NAN;
    }
    return s;
}

/* gamma_n = n u / (1 - n u); nf is float(n), converted by the caller. */
double ba64n_gamma_up(double nf, double u, ba64n_err *err)
{
    double nuv = ba64n_mul_up(nf, u, err);
    double d = ba64n_sub_down(1.0, nuv, err);
    if (err->code)
        return NAN;
    if (!(d > 0.0)) {
        seterr_v(err, E_GAMMA, nf);
        return NAN;
    }
    return ba64n_div_up(nuv, d, err);
}

/* ------------------------------------------------------------------------- */
/* SSE2 elementwise operations (bit-form nextUp)                               */
/* ------------------------------------------------------------------------- */

#if BA64N_SSE2
typedef __m128d V;

AINL V v_sel(V m, V a, V b) { return _mm_or_pd(_mm_and_pd(m, a), _mm_andnot_pd(m, b)); }
AINL V v_abs(V x) { return _mm_andnot_pd(_mm_set1_pd(-0.0), x); }

/* nextUp for non-NaN x. x + (+0.0) is x exactly, except that -0 becomes +0
 * (RN); then bits+1 for x >= +0, bits-1 for x < 0, which gives 2^-1074 for
 * +-0, -DBL_MAX for -inf and +inf for DBL_MAX; +inf + 1 bit is a NaN pattern,
 * and minpd returns its second operand (+inf) when the first is NaN. */
AINL V v_nu(V x)
{
    const __m128i one = _mm_set1_epi64x(1);
    V xc = _mm_add_pd(x, _mm_setzero_pd());
    __m128i neg = _mm_castpd_si128(_mm_cmplt_pd(xc, _mm_setzero_pd()));   /* -1 where x < 0 */
    __m128i r = _mm_add_epi64(_mm_castpd_si128(xc), _mm_or_si128(neg, one));
    return _mm_min_pd(_mm_castsi128_pd(r), _mm_set1_pd(INFINITY));
}

/* nextDown(x) = -nextUp(-x). */
AINL V v_nd(V x)
{
    const V sgn = _mm_set1_pd(-0.0);
    return _mm_xor_pd(v_nu(_mm_xor_pd(x, sgn)), sgn);
}

/* up: NaN -> +inf (minpd returns +inf when s is NaN), then nextUp. */
AINL V v_up(V s)
{
    return v_nu(_mm_min_pd(s, _mm_set1_pd(INFINITY)));
}

/* down: a NaN lane is recorded in *flag (inapplicable); its result is unused. */
AINL V v_down(V s, V *flag)
{
    *flag = _mm_or_pd(*flag, _mm_cmpunord_pd(s, s));
    return v_nd(s);
}

AINL V v_mulmag_up(V a, V b)
{
    const V zero = _mm_setzero_pd();
    V z = _mm_or_pd(_mm_cmpeq_pd(a, zero), _mm_cmpeq_pd(b, zero));
    V p = _mm_andnot_pd(z, _mm_mul_pd(a, b));                 /* zero factor -> +0 */
    return v_up(p);
}

AINL V ld2(const double *p, idx s)
{
    return s == 1 ? _mm_loadu_pd(p) : _mm_set_pd(p[s], p[0]);
}

AINL int flag_set(V f) { return _mm_movemask_pd(f) != 0; }
#endif

/* Running max with numpy.max semantics (NaN anywhere -> NaN). */
typedef struct {
    double m;
    int any;
    int nan;
} maxacc;

static inline void max_add(maxacc *a, double v)
{
    if (v != v) {
        a->nan = 1;
    } else if (!a->any || v > a->m) {
        a->m = v;
    }
    a->any = 1;
}

static inline double max_get(const maxacc *a, double empty)
{
    if (a->nan)
        return NAN;
    return a->any ? a->m : empty;
}

/* ------------------------------------------------------------------------- */
/* Floating-point mode probes (Rule 7.1 item 7)                                */
/* ------------------------------------------------------------------------- */
/* The same nine probes as sq0h.ba64._PROBES (working tree of 2026-12-02,
 * after review dot2-adversarial F1), done once with scalar SSE2 and once with
 * packed SSE2, plus a direct read of MXCSR on x86. Results are compared BIT FOR
 * BIT, not with ==: on x86 a floating-point comparison also obeys DAZ, so
 * `r == 2^-1073` holds under DAZ when r is 0, and an ==-based probe cannot see
 * DAZ [measured on this host: sq0h/native/__init__.py docstring]. */

static inline int same_bits(double a, double b)
{
    uint64_t x, y;
    memcpy(&x, &a, sizeof x);
    memcpy(&y, &b, sizeof y);
    return x == y;
}

#define PROBE_LIST(P) \
    P(rn_tie_up)  P(rn_tie_down) P(rn_tie_neg) P(rn_nearest) P(no_ftz_div) \
    P(no_ftz_sub) P(no_daz_mul)  P(no_daz_add) P(no_daz_sub)
#define P_SCALAR(n) "scalar." #n ","
#define P_SIMD(n) "simd." #n ","

static const char PROBE_NAMES[] =
    PROBE_LIST(P_SCALAR)
#if BA64N_SSE2
    PROBE_LIST(P_SIMD)
#endif
#if BA64N_MXCSR
    "mxcsr.rn,mxcsr.no_ftz,mxcsr.no_daz,"
#endif
    ;   /* trailing comma; the wrapper drops the empty last name */

#define NPROBE_MAX 21

/* Operands and expected results, as in sq0h.ba64._PROBES:
 *  1 + 2^-53 -> 1;  1 - 2^-54 -> 1;  -1 - 2^-53 -> -1;  1 + 3*2^-54 -> 1 + 2^-52;
 *  2^-1022 / 2 -> 2^-1023;  1.5*2^-1022 - 2^-1022 -> 2^-1023;
 *  2^-1074 * 2 -> 2^-1073;  2^-1074 + 2^-1074 -> 2^-1073;  3*2^-1074 - 2^-1074 -> 2^-1073. */
static int fp_probe_all(int *o)
{
    volatile double one = 1.0, mone = -1.0, two = 2.0;
    volatile double t53 = 0x1p-53, mt53 = -0x1p-53, mt54 = -0x1p-54, t354 = 0x1.8p-53;
    volatile double minnorm = 0x1p-1022, n15 = 0x1.8p-1022, tiny = 0x1p-1074, tiny3 = 0x0.0000000000003p-1022;
    volatile double r;
    int k = 0;
    r = one + t53;      o[k++] = same_bits(r, 1.0);
    r = one + mt54;     o[k++] = same_bits(r, 1.0);
    r = mone + mt53;    o[k++] = same_bits(r, -1.0);
    r = one + t354;     o[k++] = same_bits(r, 0x1.0000000000001p+0);
    r = minnorm / two;  o[k++] = same_bits(r, 0x1p-1023);
    r = n15 - minnorm;  o[k++] = same_bits(r, 0x1p-1023);
    r = tiny * two;     o[k++] = same_bits(r, 0x1p-1073);
    r = tiny + tiny;    o[k++] = same_bits(r, 0x1p-1073);
    r = tiny3 - tiny;   o[k++] = same_bits(r, 0x1p-1073);
#if BA64N_SSE2
    {
        double v[2];
#define PV(expr, want) (_mm_storeu_pd(v, (expr)), same_bits(v[0], (want)) && same_bits(v[1], (want)))
#define B(x) _mm_set1_pd(x)
        o[k++] = PV(_mm_add_pd(B(one), B(t53)), 1.0);
        o[k++] = PV(_mm_add_pd(B(one), B(mt54)), 1.0);
        o[k++] = PV(_mm_add_pd(B(mone), B(mt53)), -1.0);
        o[k++] = PV(_mm_add_pd(B(one), B(t354)), 0x1.0000000000001p+0);
        o[k++] = PV(_mm_div_pd(B(minnorm), B(two)), 0x1p-1023);
        o[k++] = PV(_mm_sub_pd(B(n15), B(minnorm)), 0x1p-1023);
        o[k++] = PV(_mm_mul_pd(B(tiny), B(two)), 0x1p-1073);
        o[k++] = PV(_mm_add_pd(B(tiny), B(tiny)), 0x1p-1073);
        o[k++] = PV(_mm_sub_pd(B(tiny3), B(tiny)), 0x1p-1073);
#undef PV
#undef B
    }
#endif
#if BA64N_MXCSR
    {
        unsigned csr = _mm_getcsr();
        o[k++] = ((csr >> 13) & 3u) == 0;   /* RC = round to nearest */
        o[k++] = ((csr >> 15) & 1u) == 0;   /* FTZ off */
        o[k++] = ((csr >> 6) & 1u) == 0;    /* DAZ off */
    }
#endif
    return k;
}

/* 1 if every probe passes. Cost: 18 floating-point operations and an MXCSR read. */
static int fp_guard(ba64n_err *err)
{
    int o[NPROBE_MAX];
    int k = fp_probe_all(o);
    for (int i = 0; i < k; ++i) {
        if (!o[i]) {
            seterr(err, E_FPMODE);
            return 0;
        }
    }
    return 1;
}

int ba64n_abi(void) { return BA64N_ABI; }
const char *ba64n_probe_names(void) { return PROBE_NAMES; }
const char *ba64n_build_info(void)
{
    return "cc " __VERSION__ "; flags " BA64N_BUILD_FLAGS
#if BA64N_SSE2
           "; paths scalar+sse2"
#else
           "; paths scalar"
#endif
        ;
}

int ba64n_probe(int *out, int nout)
{
    int o[NPROBE_MAX];
    int k = fp_probe_all(o);
    for (int i = 0; i < k && i < nout; ++i)
        out[i] = o[i];
    return k;
}

/* 1 if the bit-form nextUp/nextDown (SSE2) equals libm nextafter on the
 * boundary cases of the binary64 grid. */
int ba64n_selftest(void)
{
    static const double cases[] = {
        0.0, -0.0, 0x1p-1074, -0x1p-1074, 0x0.fffffffffffffp-1022, -0x0.fffffffffffffp-1022,
        0x1p-1022, -0x1p-1022, 1.0, -1.0, 0x1.fffffffffffffp-1, -0x1.fffffffffffffp-1,
        DBL_MAX, -DBL_MAX, INFINITY, -INFINITY, 3.0, -3.0};
    const int nc = (int)(sizeof cases / sizeof cases[0]);
    int ok = 1;
    for (int i = 0; i < nc; ++i) {
        double x = cases[i];
        double u = nu(x), d = nd(x);
#if BA64N_SSE2
        double vu[2], vd[2];
        _mm_storeu_pd(vu, v_nu(_mm_set1_pd(x)));
        _mm_storeu_pd(vd, v_nd(_mm_set1_pd(x)));
        ok &= same_bits(vu[0], u) && same_bits(vu[1], u);
        ok &= same_bits(vd[0], d) && same_bits(vd[1], d);
#endif
        /* libm itself against the definition on a few known values */
        if (same_bits(x, 0.0) || same_bits(x, -0.0))
            ok &= same_bits(u, 0x1p-1074) && same_bits(d, -0x1p-1074);
        if (same_bits(x, INFINITY))
            ok &= same_bits(u, INFINITY) && same_bits(d, DBL_MAX);
        if (same_bits(x, -INFINITY))
            ok &= same_bits(u, -DBL_MAX) && same_bits(d, -INFINITY);
    }
    return ok;
}

/* Test support: out[i] = nextUp(x[i]) (dir > 0) or nextDown(x[i]) (dir < 0),
 * through the SSE2 bit form for pairs and libm for an odd tail. NaN inputs
 * give NaN (nextUp is not applied to NaN by any kernel). */
void ba64n_nextafter_array(idx n, const double *x, double *out, int dir)
{
    idx i = 0;
#if BA64N_SSE2
    for (; i + 2 <= n; i += 2) {
        V v = _mm_loadu_pd(x + i);
        V nan = _mm_cmpunord_pd(v, v);
        V r = dir > 0 ? v_nu(v) : v_nd(v);
        _mm_storeu_pd(out + i, v_sel(nan, v, r));
    }
#endif
    for (; i < n; ++i)
        out[i] = x[i] != x[i] ? x[i] : (dir > 0 ? nu(x[i]) : nd(x[i]));
}

/* ------------------------------------------------------------------------- */
/* Column sweeps: independent row sums advanced together, each in column order */
/* ------------------------------------------------------------------------- */

/* Rows per tile. Column-contiguous A (rs == 1): 256 rows, contiguous loads.
 * Otherwise (C order): 8 rows, so that each row is a short sequential stream
 * the prefetcher follows and each cache line serves 8 columns; at n = 2048 a
 * 256-row tile on C-ordered A ran about 3x slower than 8 rows [measured,
 * indicative, 2026-12-02]. Tiling changes no sum's order. */
#define TI 256
#define TIC 8

/* One row tile of the residual and/or its bound.
 *   r_i   = b_i - (sum_j A_ij x_j)                   in RN (Rule 7.1 item 4)
 *   s_i   = up(|b_i| + sum_j up(|A_ij| |x_j|))       (|A||x| summed with up)
 * A points at A[i0, 0]; b at b[i0]; r (contiguous) at r[i0] or NULL.
 * Running maxima: rmax over |r_i|, smax over s_i. */
AINL void resid_tile(idx ni, idx n, const double *A, idx rs, idx cs, const double *x, idx xs,
                     const double *b, idx bs, double *r, maxacc *rmax, maxacc *smax,
                     const int want_r, const int want_s)
{
    double accR[TI], accU[TI];
    {
        const double x0 = x[0], ax0 = fabs(x0);
        idx i = 0;
#if BA64N_SSE2
        const V vx0 = _mm_set1_pd(x0), vax0 = _mm_set1_pd(ax0);
        for (; i + 2 <= ni; i += 2) {
            V a = ld2(A + i * rs, rs);
            if (want_r) _mm_storeu_pd(accR + i, _mm_mul_pd(a, vx0));
            if (want_s) _mm_storeu_pd(accU + i, v_mulmag_up(v_abs(a), vax0));
        }
#endif
        for (; i < ni; ++i) {
            double a = A[i * rs];
            if (want_r) accR[i] = a * x0;
            if (want_s) accU[i] = s_mulmag_up(fabs(a), ax0);
        }
    }
    for (idx j = 1; j < n; ++j) {
        const double xj = x[j * xs], axj = fabs(xj);
        const double *Aj = A + j * cs;
        idx i = 0;
#if BA64N_SSE2
        const V vxj = _mm_set1_pd(xj), vaxj = _mm_set1_pd(axj), vtiny = _mm_set1_pd(0x1p-1074);
        /* Rule 7.1 item 6 needs the zero mask only when x_j is 0, inf or NaN;
         * the three cases give the bits of v_mulmag_up exactly. */
        const int xmode = axj == 0.0 ? 0 : (axj < INFINITY ? 1 : 2);
        for (; i + 2 <= ni; i += 2) {
            V a = ld2(Aj + i * rs, rs);
            if (want_r) {
                V p = _mm_mul_pd(a, vxj);                       /* RN product ... */
                _mm_storeu_pd(accR + i, _mm_add_pd(_mm_loadu_pd(accR + i), p)); /* ... then RN add */
            }
            if (want_s) {
                V t;
                if (xmode == 1)      t = v_up(_mm_mul_pd(v_abs(a), vaxj));  /* finite x_j != 0: 0*x_j is +0 */
                else if (xmode == 0) t = vtiny;                            /* x_j = 0: every product is 0 */
                else                 t = v_mulmag_up(v_abs(a), vaxj);      /* x_j inf or NaN: full rule */
                _mm_storeu_pd(accU + i, v_up(_mm_add_pd(_mm_loadu_pd(accU + i), t)));
            }
        }
#endif
        for (; i < ni; ++i) {
            double a = Aj[i * rs];
            if (want_r) {
                double p = a * xj;
                accR[i] = accR[i] + p;
            }
            if (want_s)
                accU[i] = s_up(accU[i] + s_mulmag_up(fabs(a), axj));
        }
    }
    for (idx i = 0; i < ni; ++i) {
        const double bi = b[i * bs];
        if (want_r) {
            double ri = bi - accR[i];
            if (r) r[i] = ri;
            max_add(rmax, fabs(ri));
        }
        if (want_s)
            max_add(smax, s_up(fabs(bi) + accU[i]));
    }
}

static void resid_sweep(idx m, idx n, const double *A, idx rs, idx cs, const double *x, idx xs,
                        const double *b, idx bs, double *r, maxacc *rmax, maxacc *smax,
                        int want_r, int want_s)
{
    const idx ti = rs == 1 ? TI : TIC;
    for (idx i0 = 0; i0 < m; i0 += ti) {
        idx ni = m - i0 < ti ? m - i0 : ti;
        const double *Ai = A + i0 * rs;
        const double *bi = b + i0 * bs;
        double *ri = r ? r + i0 : NULL;
        if (rs == 1) {
            if (want_r && want_s) resid_tile(ni, n, Ai, 1, cs, x, xs, bi, bs, ri, rmax, smax, 1, 1);
            else if (want_r)      resid_tile(ni, n, Ai, 1, cs, x, xs, bi, bs, ri, rmax, smax, 1, 0);
            else                  resid_tile(ni, n, Ai, 1, cs, x, xs, bi, bs, ri, rmax, smax, 0, 1);
        } else {
            if (want_r && want_s) resid_tile(ni, n, Ai, rs, cs, x, xs, bi, bs, ri, rmax, smax, 1, 1);
            else if (want_r)      resid_tile(ni, n, Ai, rs, cs, x, xs, bi, bs, ri, rmax, smax, 1, 0);
            else                  resid_tile(ni, n, Ai, rs, cs, x, xs, bi, bs, ri, rmax, smax, 0, 1);
        }
    }
}

/* One row tile of a canonical row sum, up or down, of M or |M|. */
AINL void rowsum_tile(idx ni, idx n, const double *M, idx rs, idx cs, const int use_abs,
                      const int down, double *out, int *nanflag)
{
    idx i = 0;
    for (i = 0; i < ni; ++i) {
        double v = M[i * rs];
        out[i] = use_abs ? fabs(v) : v;                    /* first term unchanged */
    }
    for (idx j = 1; j < n; ++j) {
        const double *Mj = M + j * cs;
        i = 0;
#if BA64N_SSE2
        V flag = _mm_setzero_pd();
        for (; i + 2 <= ni; i += 2) {
            V t = ld2(Mj + i * rs, rs);
            if (use_abs) t = v_abs(t);
            V s = _mm_add_pd(_mm_loadu_pd(out + i), t);
            _mm_storeu_pd(out + i, down ? v_down(s, &flag) : v_up(s));
        }
        if (down && flag_set(flag)) *nanflag = 1;
#endif
        for (; i < ni; ++i) {
            double t = Mj[i * rs];
            if (use_abs) t = fabs(t);
            double s = out[i] + t;
            if (down) {
                if (s != s) { *nanflag = 1; out[i] = NAN; }
                else out[i] = nd(s);
            } else {
                out[i] = s_up(s);
            }
        }
    }
}

static void rowsum_sweep(idx m, idx n, const double *M, idx rs, idx cs, int use_abs, int down,
                         double *out, int *nanflag)
{
    if (n == 0) {
        for (idx i = 0; i < m; ++i) out[i] = 0.0;
        return;
    }
    const idx ti = rs == 1 ? TI : TIC;
    for (idx i0 = 0; i0 < m; i0 += ti) {
        idx ni = m - i0 < ti ? m - i0 : ti;
        const double *Mi = M + i0 * rs;
        double *o = out + i0;
#define RS_CALL(RS) do { \
            if (use_abs && down)  rowsum_tile(ni, n, Mi, RS, cs, 1, 1, o, nanflag); \
            else if (use_abs)     rowsum_tile(ni, n, Mi, RS, cs, 1, 0, o, nanflag); \
            else if (down)        rowsum_tile(ni, n, Mi, RS, cs, 0, 1, o, nanflag); \
            else                  rowsum_tile(ni, n, Mi, RS, cs, 0, 0, o, nanflag); \
        } while (0)
        if (rs == 1) RS_CALL(1); else RS_CALL(rs);
#undef RS_CALL
    }
}

/* ------------------------------------------------------------------------- */
/* Array-level entry points (sq0h.ba64 namesakes)                              */
/* ------------------------------------------------------------------------- */

double ba64n_vec_norm_inf(idx n, const double *x, idx xs, ba64n_err *err)
{
    if (!fp_guard(err)) return NAN;
    maxacc a = {0.0, 0, 0};
    for (idx i = 0; i < n; ++i) max_add(&a, fabs(x[i * xs]));
    return max_get(&a, 0.0);
}

void ba64n_rowsum(idx m, idx n, const double *M, idx rs, idx cs, int down, double *out, ba64n_err *err)
{
    if (!fp_guard(err)) return;
    int nanflag = 0;
    rowsum_sweep(m, n, M, rs, cs, 0, down, out, &nanflag);
    if (nanflag) seterr(err, E_NAN_LOWER);
}

static double mat_norm(idx m, idx n, const double *M, idx rs, idx cs, int down, ba64n_err *err)
{
    double *buf = malloc((size_t)(m > 0 ? m : 1) * sizeof(double));
    if (!buf) { seterr(err, E_NOMEM); return NAN; }
    int nanflag = 0;
    rowsum_sweep(m, n, M, rs, cs, 1, down, buf, &nanflag);
    maxacc a = {0.0, 0, 0};
    for (idx i = 0; i < m; ++i) max_add(&a, buf[i]);
    free(buf);
    if (nanflag) { seterr(err, E_NAN_LOWER); return NAN; }
    return max_get(&a, NAN);
}

double ba64n_mat_norm_inf(idx m, idx n, const double *M, idx rs, idx cs, int down, ba64n_err *err)
{
    if (!fp_guard(err)) return NAN;
    return mat_norm(m, n, M, rs, cs, down, err);
}

void ba64n_residual_rn(idx m, idx n, const double *A, idx rs, idx cs, const double *b, idx bs,
                       const double *x, idx xs, double *r, ba64n_err *err)
{
    if (!fp_guard(err)) return;
    maxacc rmax = {0.0, 0, 0}, smax = {0.0, 0, 0};
    resid_sweep(m, n, A, rs, cs, x, xs, b, bs, r, &rmax, &smax, 1, 0);
}

/* ||r||_inf <= ||r_hat|| + gamma_{n+1} || |b| + |A||x| || + (n+1) eta (1 + gamma_{n+1}).
 * have_rhat: use the given r_hat (any length, stride rhs) for ||r_hat||;
 * otherwise compute r_hat in the same sweep (into rhat_out if not NULL). */
double ba64n_residual_bound_inf(idx m, idx n, const double *A, idx rs, idx cs,
                                const double *b, idx bs, const double *x, idx xs, double u_r,
                                const double *rhat, idx rhn, idx rhs, int have_rhat,
                                double *rhat_out, ba64n_err *err)
{
    if (!fp_guard(err)) return NAN;
    maxacc rmax = {0.0, 0, 0}, smax = {0.0, 0, 0};
    double rn;
    if (have_rhat) {
        resid_sweep(m, n, A, rs, cs, x, xs, b, bs, NULL, &rmax, &smax, 0, 1);
        maxacc a = {0.0, 0, 0};
        for (idx i = 0; i < rhn; ++i) max_add(&a, fabs(rhat[i * rhs]));
        rn = max_get(&a, 0.0);
    } else {
        resid_sweep(m, n, A, rs, cs, x, xs, b, bs, rhat_out, &rmax, &smax, 1, 1);
        rn = max_get(&rmax, 0.0);
    }
    double N = max_get(&smax, NAN);
    double np1 = (double)(n + 1);
    double g = ba64n_gamma_up(np1, u_r, err);
    if (err->code) return NAN;
    double term_b = ba64n_mul_up(g, N, err);
    double term_c = ba64n_mul_up(ba64n_mul_up(np1, 0x1p-1074, err), ba64n_add_up(1.0, g, err), err);
    return ba64n_add_up(ba64n_add_up(rn, term_b, err), term_c, err);
}

/* eta(x) <= r_bound / (||A||_down ||x|| + ||b||), all in BA64. */
double ba64n_backward_error_inf_up(idx m, idx n, const double *A, idx rs, idx cs,
                                   const double *b, idx bn, idx bs,
                                   const double *x, idx xn, idx xs, double r_bound, ba64n_err *err)
{
    if (!fp_guard(err)) return NAN;
    double Alo = mat_norm(m, n, A, rs, cs, 1, err);
    if (err->code) return NAN;
    maxacc ax = {0.0, 0, 0}, ab = {0.0, 0, 0};
    for (idx i = 0; i < xn; ++i) max_add(&ax, fabs(x[i * xs]));
    for (idx i = 0; i < bn; ++i) max_add(&ab, fabs(b[i * bs]));
    double xnorm = max_get(&ax, 0.0), bnorm = max_get(&ab, 0.0);
    double den = ba64n_add_down(ba64n_mul_down(Alo, xnorm, err), bnorm, err);
    if (err->code) return NAN;
    return ba64n_div_up(r_bound, den, err);
}

/* theta >= ||I - R A||_inf by entrywise enclosure (uncertainty section 6.3):
 *   S+_ij = sum_k up(R_ik A_kj), S-_ij = sum_k down(R_ik A_kj), k increasing,
 *   lo = down(delta_ij - S+), hi = up(delta_ij - S-),
 *   theta = max_i sum_j max(|lo|, |hi|), j increasing (row sums with up).
 * Blocking: JB columns by IB rows of (S+, S-) stay in L1 while k runs over
 * 0..n-1 in order; the row sums over j are carried across column blocks in
 * increasing j. A is read by rows (A[k, j..]), so a C-ordered A gives
 * contiguous loads; any strides are accepted. */
#define JB 256
#define IB 4

static double theta_kernel(idx n, const double *A, idx ars, idx acs, const double *R, idx rrs,
                           idx rcs, ba64n_err *err)
{
    double *rowacc = malloc((size_t)n * sizeof(double));
    if (!rowacc) { seterr(err, E_NOMEM); return NAN; }
    double Sp[IB][JB] __attribute__((aligned(16)));   /* 2 x 8 KiB on the stack */
    double Sm[IB][JB] __attribute__((aligned(16)));
    int nanflag = 0;
#if BA64N_SSE2
    V vflag = _mm_setzero_pd();
#endif
    for (idx jb = 0; jb < n; jb += JB) {
        const idx jn = n - jb < JB ? n - jb : JB;
        for (idx ib = 0; ib < n; ib += IB) {
            const idx in = n - ib < IB ? n - ib : IB;
            for (idx k = 0; k < n; ++k) {
                const double *Ak = A + k * ars + jb * acs;
                for (idx ii = 0; ii < in; ++ii) {
                    const double r = R[(ib + ii) * rrs + k * rcs];
                    double *sp = Sp[ii], *sm = Sm[ii];
                    idx j = 0;
#if BA64N_SSE2
                    const V vr = _mm_set1_pd(r);
                    if (k == 0) {
                        for (; j + 2 <= jn; j += 2) {
                            V p = _mm_mul_pd(vr, ld2(Ak + j * acs, acs));
                            _mm_store_pd(sp + j, v_up(p));             /* first term unchanged */
                            _mm_store_pd(sm + j, v_down(p, &vflag));
                        }
                    } else if (acs == 1) {
                        for (; j + 2 <= jn; j += 2) {
                            V p = _mm_mul_pd(vr, _mm_loadu_pd(Ak + j));
                            V pu = v_up(p), pd = v_down(p, &vflag);
                            _mm_store_pd(sp + j, v_up(_mm_add_pd(_mm_load_pd(sp + j), pu)));
                            _mm_store_pd(sm + j, v_down(_mm_add_pd(_mm_load_pd(sm + j), pd), &vflag));
                        }
                    } else {
                        for (; j + 2 <= jn; j += 2) {
                            V p = _mm_mul_pd(vr, ld2(Ak + j * acs, acs));
                            V pu = v_up(p), pd = v_down(p, &vflag);
                            _mm_store_pd(sp + j, v_up(_mm_add_pd(_mm_load_pd(sp + j), pu)));
                            _mm_store_pd(sm + j, v_down(_mm_add_pd(_mm_load_pd(sm + j), pd), &vflag));
                        }
                    }
#endif
                    for (; j < jn; ++j) {
                        double p = r * Ak[j * acs];
                        double pu = s_up(p);
                        double pd = p != p ? (nanflag = 1, NAN) : nd(p);
                        if (k == 0) {
                            sp[j] = pu;
                            sm[j] = pd;
                        } else {
                            sp[j] = s_up(sp[j] + pu);
                            double t = sm[j] + pd;
                            sm[j] = t != t ? (nanflag = 1, NAN) : nd(t);
                        }
                    }
                }
            }
            /* enclosure of I - R A on this tile, then row sums in increasing j */
            for (idx ii = 0; ii < in; ++ii) {
                const idx i = ib + ii;
                for (idx j = 0; j < jn; ++j) {
                    const idx col = jb + j;
                    const double d = (i == col) ? 1.0 : 0.0;
                    double lo = d - Sp[ii][j];
                    if (lo != lo) { nanflag = 1; lo = NAN; } else lo = nd(lo);
                    double hi = s_up(d - Sm[ii][j]);
                    double mv = s_max2(fabs(lo), fabs(hi));
                    rowacc[i] = (col == 0) ? mv : s_up(rowacc[i] + mv);
                }
            }
        }
    }
#if BA64N_SSE2
    if (flag_set(vflag)) nanflag = 1;
#endif
    maxacc a = {0.0, 0, 0};
    for (idx i = 0; i < n; ++i) max_add(&a, rowacc[i]);
    free(rowacc);
    if (nanflag) { seterr(err, E_NAN_LOWER); return NAN; }
    return max_get(&a, NAN);
}

double ba64n_theta_inf_up(idx n, const double *A, idx ars, idx acs, const double *R, idx rrs,
                          idx rcs, ba64n_err *err)
{
    if (!fp_guard(err)) return NAN;
    return theta_kernel(n, A, ars, acs, R, rrs, rcs, err);
}

/* ||A^-1||_inf <= ||R|| / (1 - theta), theta < 1. With have_theta the given
 * theta is used and A is not read; R may then be any Rm x Rn matrix. */
double ba64n_inv_norm_bound_inf_up(idx n, const double *A, idx ars, idx acs,
                                   idx Rm, idx Rn, const double *R, idx rrs, idx rcs,
                                   double theta, int have_theta, ba64n_err *err)
{
    if (!fp_guard(err)) return NAN;
    if (!have_theta) {
        theta = theta_kernel(n, A, ars, acs, R, rrs, rcs, err);
        if (err->code) return NAN;
    }
    if (!(theta < 1.0)) { seterr_v(err, E_THETA, theta); return NAN; }
    double Rnorm = mat_norm(Rm, Rn, R, rrs, rcs, 0, err);
    if (err->code) return NAN;
    double den = ba64n_sub_down(1.0, theta, err);
    if (err->code) return NAN;
    return ba64n_div_up(Rnorm, den, err);
}

/* Theorem 6.1: ||x - x*|| <= N/(1 - N eps_A) * (||r|| + eps_b + eps_A ||x||). */
double ba64n_solve_forward_bound_inf(double N, double r_bound, double eps_A, double eps_b,
                                     const double *x, idx xn, idx xs, ba64n_err *err)
{
    if (!fp_guard(err)) return NAN;
    maxacc ax = {0.0, 0, 0};
    for (idx i = 0; i < xn; ++i) max_add(&ax, fabs(x[i * xs]));
    double xnorm = max_get(&ax, 0.0);
    double t = ba64n_mul_up(N, eps_A, err);
    double den = ba64n_sub_down(1.0, t, err);
    if (err->code) return NAN;
    if (!(den > 0.0)) { seterr(err, E_SINGULAR); return NAN; }
    double f = ba64n_div_up(N, den, err);
    double s = ba64n_add_up(ba64n_add_up(r_bound, eps_b, err), ba64n_mul_up(eps_A, xnorm, err), err);
    return ba64n_mul_up(f, s, err);
}
