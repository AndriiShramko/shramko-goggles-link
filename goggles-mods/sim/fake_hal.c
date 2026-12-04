// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * fake_hal.c — a stand-in for the goggles' DJI HAL, so eyepiece_bridge runs on
 * a PC (x86-64 Linux / WSL2) with the timing of the real decoder and display.
 * Test tool only: it is never built into the goggles binary.
 *
 * The bridge sources are compiled with -Ddlopen=fake_dlopen -Ddlsym=fake_dlsym
 * -Ddlerror=fake_dlerror (see build_sim.sh): every library the bridge opens at
 * run time comes from here. libduml_hal / libduml_vcodec are simulated; the
 * DJI framework (head tracking) and libavcodec are "missing", so the bridge
 * takes its own fail-soft paths for them.
 *
 * Simulated, with the numbers measured on Goggles 3 (docs/wip/train-2-g8.md,
 * t2-s-live.md):
 *   decoder  one stream at a time, SIM_DECODE_US per picture (default 2900),
 *            strm_empty when the stream is consumed, frame_full with the pts;
 *   display  FIFO of 6 frames (push_frame -1001 when full), latch every
 *            SIM_REFRESH_US (default 10000), the previous frame comes back
 *            through the frame-cycle callback SIM_POP_DELAY_US after the
 *            latch (default 200: interrupt -> HAL thread).
 * At exit (SIGTERM/SIGINT through the bridge's own shutdown) nothing is
 * printed here; the bridge's EP_LATCH reports carry the display timing to
 * the PC, and SIM_TRACE=path writes one line per latch:
 *   t_latch_us pts_us t_push_us queue_depth_after luma_offset uv_offset width height stride
 *
 * push_frame checks every descriptor like a careful display driver would:
 * NV12 with two planes, stride a multiple of 256, both planes (with the
 * offsets of a -X window) inside the buffer the decoder wrote, chroma below
 * luma, the luma start a multiple of SIM_X_ALIGN bytes (default 2). A bad
 * descriptor is refused (-1) and reported on stderr; SIM_STRICT=1 aborts.
 */
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static uint64_t mono_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000u + (uint64_t)ts.tv_nsec / 1000u;
}

static void sleep_until(uint64_t t) {
    for (;;) {
        uint64_t n = mono_us();
        if (n >= t) return;
        uint64_t d = t - n;
        struct timespec ts = { (time_t)(d / 1000000u), (long)(d % 1000000u) * 1000 };
        nanosleep(&ts, NULL);
    }
}

static unsigned env_u(const char *name, unsigned def) {
    const char *v = getenv(name);
    return v && *v ? (unsigned)strtoul(v, NULL, 10) : def;
}

#define U32(p, o) (*(uint32_t *)((uint8_t *)(p) + (o)))
#define U64(p, o) (*(uint64_t *)((uint8_t *)(p) + (o)))
#define PTR(p, o) (*(void **)((uint8_t *)(p) + (o)))

/* ---- memory -------------------------------------------------------------- */
typedef struct { void *va; uint32_t size; } fake_mem_t;

static int f_mem_alloc(void *ion, void **mem, uint32_t size, uint32_t align, uint32_t a5, uint32_t a6) {
    (void)ion; (void)align; (void)a5; (void)a6;
    fake_mem_t *m = calloc(1, sizeof(*m));
    if (!m) return -1;
    m->va = calloc(1, size);
    m->size = size;
    if (!m->va) { free(m); return -1; }
    *mem = m;
    return 0;
}
static int f_mem_map(void *mem, void **va) { *va = ((fake_mem_t *)mem)->va; return 0; }
static int f_mem_sync(void *mem, uint32_t dir) { (void)mem; (void)dir; return 0; }
static int f_mem_free(void *mem) { fake_mem_t *m = mem; if (m) { free(m->va); free(m); } return 0; }

/* ---- decoder ------------------------------------------------------------- */
typedef int (*cb2_t)(void *user, void *desc);
typedef int (*cb3_t)(void *user, void *desc, uint32_t ev);

typedef struct __attribute__((packed)) {
    uint32_t codec, one;
    void *strm_empty_cb, *frame_start_cb, *frame_full_cb, *error_cb;
    void *user[4];
} vdec_open_cfg_t;

typedef struct { void **frames, **strms; uint32_t nframes, nstrm; } vdec_pool_t;
typedef struct __attribute__((packed)) {
    uint64_t z0, z1;
    vdec_pool_t *pool;
} vdec_start_cfg_t;

#define STRM_LEN 0x40
#define STRM_PTS 0x1c0
#define FRM_MEM 0x20
#define FRM_FMT 0x28
#define FRM_PTS 0x30
#define FRM_W 0x38
#define FRM_H 0x3c
#define FRM_STRIDE 0x40
#define FRM_LUMA_OFF 0x44
#define FRM_LUMA_H 0x4c
#define FRM_VALID_A 0x50
#define FRM_UV_STRIDE 0x5c
#define FRM_UV_OFF 0x60
#define FRM_UV_H 0x68
#define FRM_VALID_B 0x6c
#define FRM_PLANES 0xb0

#define QMAX 64
typedef struct {
    int kind;                       /* 1 = vdec, 2 = ion, 3 = display device */
    vdec_open_cfg_t cfg;
    pthread_mutex_t mu;
    pthread_cond_t cv;
    void *strm_q[QMAX]; int strm_n;     /* streams waiting, in order       */
    void *free_f[QMAX]; int free_n;     /* frames given to the decoder     */
    int running;
    uint32_t decode_us;
    uint64_t decoded;
} fake_dev_t;

static void *vdec_thread(void *arg) {
    fake_dev_t *d = arg;
    for (;;) {
        pthread_mutex_lock(&d->mu);
        while (d->running && (!d->strm_n || !d->free_n)) pthread_cond_wait(&d->cv, &d->mu);
        if (!d->running) { pthread_mutex_unlock(&d->mu); break; }
        void *s = d->strm_q[0];
        memmove(d->strm_q, d->strm_q + 1, (size_t)(--d->strm_n) * sizeof(void *));
        void *f = d->free_f[--d->free_n];
        pthread_mutex_unlock(&d->mu);
        uint64_t pts = U64(s, STRM_PTS);
        uint64_t t_end = mono_us() + d->decode_us;
        ((cb2_t)d->cfg.frame_start_cb)(d->cfg.user[0], f);
        sleep_until(t_end);
        ((cb2_t)d->cfg.strm_empty_cb)(d->cfg.user[0], s);
        U64(f, FRM_PTS) = pts;
        U32(f, FRM_VALID_A) = U32(f, FRM_STRIDE) * U32(f, FRM_H);
        U32(f, FRM_VALID_B) = U32(f, FRM_VALID_A) / 2;
        d->decoded++;
        ((cb2_t)d->cfg.frame_full_cb)(d->cfg.user[0], f);
    }
    return NULL;
}

/* ---- display ------------------------------------------------------------- */
typedef int (*pop_cb_t)(void *inst, int8_t plane, void *fb, void *user);
#define DISP_Q 6
typedef struct {
    pthread_mutex_t mu;
    void *q[DISP_Q]; uint64_t q_push[DISP_Q]; int qn;
    void *shown;
    pop_cb_t cb; void *cb_user; int8_t plane;
    uint32_t refresh_us, pop_delay_us;
    FILE *trace;
    int running;
} fake_disp_t;

static void *disp_thread(void *arg) {
    fake_disp_t *p = arg;
    uint64_t t = mono_us();
    while (p->running) {
        t += p->refresh_us;
        sleep_until(t);
        void *old = NULL, *now_fb = NULL;
        uint64_t t_push = 0;
        int depth;
        pthread_mutex_lock(&p->mu);
        if (p->qn) {
            now_fb = p->q[0]; t_push = p->q_push[0];
            memmove(p->q, p->q + 1, (size_t)(p->qn - 1) * sizeof(void *));
            memmove(p->q_push, p->q_push + 1, (size_t)(p->qn - 1) * sizeof(uint64_t));
            p->qn--;
            old = p->shown;
            p->shown = now_fb;
        }
        depth = p->qn;
        pthread_mutex_unlock(&p->mu);
        if (now_fb && p->trace)
            fprintf(p->trace, "%llu %llu %llu %d %u %u %u %u %u\n", (unsigned long long)t,
                    (unsigned long long)U64(now_fb, FRM_PTS), (unsigned long long)t_push, depth,
                    U32(now_fb, FRM_LUMA_OFF), U32(now_fb, FRM_UV_OFF), U32(now_fb, FRM_W),
                    U32(now_fb, FRM_H), U32(now_fb, FRM_STRIDE));
        if (old && p->cb) {
            if (p->pop_delay_us) sleep_until(t + p->pop_delay_us);
            p->cb(p, p->plane, old, p->cb_user);
        }
    }
    return NULL;
}

static fake_disp_t g_disp = { .mu = PTHREAD_MUTEX_INITIALIZER };

static int f_display_open(void *dev, void **disp, uint8_t vop) {
    (void)dev;
    if (vop != 0) return -1;                         /* one VOP drives both eyes */
    *disp = &g_disp;
    return 0;
}
static int f_display_close(void *disp) { (void)disp; return 0; }
static int f_aquire_plane(void *disp, uint8_t mode, int8_t *plane) { (void)disp; (void)mode; (void)plane; return 0; }
static int f_release_plane(void *disp, int8_t plane) { (void)disp; (void)plane; return 0; }
static int f_blending_set(void *disp, int8_t plane, void *cfg) { (void)disp; (void)plane; (void)cfg; return 0; }
static int f_register_cb(void *disp, int8_t plane, pop_cb_t cb, void *user) {
    fake_disp_t *p = disp;
    pthread_mutex_lock(&p->mu);
    p->cb = cb; p->cb_user = user; p->plane = plane;
    if (!p->running) {
        p->refresh_us = env_u("SIM_REFRESH_US", 10000);
        p->pop_delay_us = env_u("SIM_POP_DELAY_US", 200);
        const char *tr = getenv("SIM_TRACE");
        if (tr && *tr) { p->trace = fopen(tr, "w"); if (p->trace) setvbuf(p->trace, NULL, _IOLBF, 0); }
        p->running = 1;
        pthread_t t;
        pthread_create(&t, NULL, disp_thread, p);
        pthread_detach(t);
    }
    pthread_mutex_unlock(&p->mu);
    return 0;
}
/* NULL = the descriptor is fine, else what is wrong with it */
static const char *check_desc(void *fb) {
    static unsigned align;
    if (!align) { align = env_u("SIM_X_ALIGN", 2); if (!align) align = 1; }
    fake_mem_t *m = PTR(fb, FRM_MEM);
    if (!m || !m->va) return "no buffer";
    uint64_t w = U32(fb, FRM_W), h = U32(fb, FRM_H), s = U32(fb, FRM_STRIDE), us = U32(fb, FRM_UV_STRIDE);
    uint64_t lo = U32(fb, FRM_LUMA_OFF), uo = U32(fb, FRM_UV_OFF);
    if (U32(fb, FRM_FMT) != 2 || U32(fb, FRM_PLANES) != 2) return "not NV12 / 2 planes";
    if (!w || !h || (w & 1) || (h & 1)) return "odd or zero size";
    if (s % 256 || us % 256) return "stride not a multiple of 256";
    if (w > s || w > us) return "width beyond the stride";
    if (U32(fb, FRM_LUMA_H) != h || U32(fb, FRM_UV_H) != h / 2) return "plane heights";
    if (lo % align) return "luma start not aligned (SIM_X_ALIGN)";
    if (lo + s * (h - 1) + w > m->size) return "luma outside the buffer";
    if (uo < lo + s * (h - 1) + w) return "chroma overlaps luma";
    if (uo + us * (h / 2 - 1) + w > m->size) return "chroma outside the buffer";
    if ((uo - lo) % 2) return "chroma not on a pixel pair";
    return NULL;
}

static int f_push_frame(void *disp, int8_t plane, void *fb) {
    (void)plane;
    fake_disp_t *p = disp;
    /* the bridge may pass a descriptor of a smaller window inside a bigger
     * buffer (-X): check the window stays inside what the decoder wrote   */
    const char *bad = check_desc(fb);
    if (bad) {
        static unsigned n;
        if (n++ < 20)
            fprintf(stderr, "fake_hal: push_frame refused: %s (w %u h %u stride %u luma +%u uv +%u)\n", bad,
                    U32(fb, FRM_W), U32(fb, FRM_H), U32(fb, FRM_STRIDE), U32(fb, FRM_LUMA_OFF), U32(fb, FRM_UV_OFF));
        if (getenv("SIM_STRICT") && atoi(getenv("SIM_STRICT"))) abort();
        return -1;
    }
    pthread_mutex_lock(&p->mu);
    if (p->qn == DISP_Q) { pthread_mutex_unlock(&p->mu); return -1001; }
    p->q[p->qn] = fb; p->q_push[p->qn] = mono_us(); p->qn++;
    pthread_mutex_unlock(&p->mu);
    return 0;
}

/* ---- device table / HAL entry points ------------------------------------- */
static int f_initialize(void *tbl) { (void)tbl; return 0; }

static int f_device_open(const char *name, void *cfg, void **h) {
    fake_dev_t *d = calloc(1, sizeof(*d));
    if (!d) return -1;
    pthread_mutex_init(&d->mu, NULL);
    pthread_cond_init(&d->cv, NULL);
    if (!strcmp(name, "/dev/vdec0")) { d->kind = 1; memcpy(&d->cfg, cfg, sizeof(d->cfg)); }
    else if (!strcmp(name, "/dev/ion0")) d->kind = 2;
    else if (!strcmp(name, "/dev/dji_display")) d->kind = 3;
    else { free(d); return -1; }
    *h = d;
    return 0;
}
static int f_device_start(void *h, void *cfg) {
    fake_dev_t *d = h;
    if (d->kind != 1) return 0;
    vdec_start_cfg_t *sc = cfg;
    (void)sc;
    d->decode_us = env_u("SIM_DECODE_US", 2900);
    d->running = 1;
    pthread_t t;
    pthread_create(&t, NULL, vdec_thread, d);
    pthread_detach(t);
    return 0;
}
static int f_device_stop(void *h) {
    fake_dev_t *d = h;
    pthread_mutex_lock(&d->mu); d->running = 0; pthread_cond_broadcast(&d->cv); pthread_mutex_unlock(&d->mu);
    return 0;
}
static int f_device_close(void *h) { (void)h; return 0; }

static int f_decstrm(void *vdec, void *req) {
    fake_dev_t *d = vdec;
    void **r = req;
    pthread_mutex_lock(&d->mu);
    if (r[0]) { if (d->free_n < QMAX) d->free_f[d->free_n++] = r[0]; }
    if (r[1]) { if (d->strm_n == QMAX) { pthread_mutex_unlock(&d->mu); return -1; } d->strm_q[d->strm_n++] = r[1]; }
    pthread_cond_signal(&d->cv);
    pthread_mutex_unlock(&d->mu);
    return 0;
}

static int f_dummy(void) { return 0; }

/* ---- dl* replacements ------------------------------------------------------ */
static const char *g_dlerr = "fake_hal: library not simulated";
static int H_HAL, H_VCODEC;

void *fake_dlopen(const char *name, int flags) {
    (void)flags;
    if (name && !strcmp(name, "libduml_hal.so")) return &H_HAL;
    if (name && !strcmp(name, "libduml_vcodec.so")) return &H_VCODEC;
    return NULL;                    /* framework, libavcodec, …: "not on this PC" */
}

char *fake_dlerror(void) { return (char *)g_dlerr; }

void *fake_dlsym(void *h, const char *n) {
    (void)h;
    static const struct { const char *n; void *f; } tab[] = {
        { "duss_hal_initialize", (void *)f_initialize },
        { "duss_hal_device_open", (void *)f_device_open },
        { "duss_hal_device_start", (void *)f_device_start },
        { "duss_hal_device_stop", (void *)f_device_stop },
        { "duss_hal_device_close", (void *)f_device_close },
        { "duss_hal_mem_alloc", (void *)f_mem_alloc },
        { "duss_hal_mem_map", (void *)f_mem_map },
        { "duss_hal_mem_sync", (void *)f_mem_sync },
        { "duss_hal_mem_free", (void *)f_mem_free },
        { "duss_hal_vdec_decstrm", (void *)f_decstrm },
        { "duss_hal_attach_vdec", (void *)f_dummy },
        { "duss_hal_detach_vdec", (void *)f_dummy },
        { "duss_hal_attach_ion_mem", (void *)f_dummy },
        { "duss_hal_detach_ion_mem", (void *)f_dummy },
        { "duss_hal_attach_disp", (void *)f_dummy },
        { "duss_hal_detach_disp", (void *)f_dummy },
        { "duss_hal_display_open", (void *)f_display_open },
        { "duss_hal_display_close", (void *)f_display_close },
        { "duss_hal_display_aquire_plane", (void *)f_aquire_plane },
        { "duss_hal_display_release_plane", (void *)f_release_plane },
        { "duss_hal_display_register_frame_cycle_callback", (void *)f_register_cb },
        { "duss_hal_display_push_frame", (void *)f_push_frame },
        { "duss_hal_display_plane_blending_set", (void *)f_blending_set },
    };
    for (size_t i = 0; i < sizeof(tab) / sizeof(tab[0]); i++)
        if (!strcmp(tab[i].n, n)) return tab[i].f;
    return NULL;                    /* e.g. duss_hal_display_qsync_set: optional */
}
