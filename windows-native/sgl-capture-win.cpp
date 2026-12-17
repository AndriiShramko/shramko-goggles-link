// SPDX-License-Identifier: AGPL-3.0-or-later
//
// sgl-capture-win — native Windows screen capture + H.264 encode helper for Shramko Goggles Link.
// The Windows counterpart of macos-native/sgl-capture.swift: same options, same output records.
//
//   DXGI Desktop Duplication (event driven: a picture is made when the desktop changed, newest wins,
//   at most --fps a second; LastPresentTime is the capture time)
//   -> cursor drawn on a copy (and, in pan mode, a crop window with margin and optional shear)
//   -> D3D11 video processor: scale + letterbox to the output size (only when the sizes differ)
//   -> a shader writes NV12, BT.709 limited range. --chroma-shift X,Y: for a display that draws the
//      colour X pixels left and Y pixels up of the brightness, each colour sample is taken from
//      where it will be drawn (0,0 = the 4:2:0 position of H.264: left, between the two rows)
//      --red-knee K,C (off unless given): Cr above K is pressed linearly into K..C, so that strong red stays
//      under the red clip of a display that boosts colour (Goggles 3, #199); --blue-knee K,C: the same for Cb
//      --convert vp, and --convert auto on an adapter that gives no views of an NV12 picture's planes:
//      the video processor scales and writes NV12 itself (BT.709 limited range; no --chroma-shift, no knee)
//   -> NVENC on the same D3D11 device (no copy to the CPU), or a Media Foundation hardware H.264 MFT
//   -> stdout records, one per access unit:
//        "SGLF"  u32 length (LE)  u8 flags (bit0 = keyframe, bit1 = non-reference picture)
//                u64 capture time in microseconds (LE, QueryPerformanceCounter: the clock of Python's
//                time.perf_counter on Windows)  <length bytes: one Annex-B access unit = AUD,
//                SPS/PPS on keyframes, slices>
//        "SGLV"  u32 16  u8 0  u64 capture time  f32 yaw f32 pitch f32 px_per_deg_x f32 px_per_deg_y
//                (pan mode only, just before the SGLF record it belongs to: the head pose the picture
//                was made for, for the goggles' EP_VIEW)
//
// Usage: sgl-capture-win --fps 100 --bitrate 40000000 --adapter 0 --output 0 --keyint 100
//                        [--width 1920 --height 1080] [--frames N] [--seconds S] [--probe]
//                        [--encoder auto|nvenc|mf] [--ref-every N] [--repeat-ms MS] [--vbv-frames N]
//                        [--chroma-shift X,Y] [--convert auto|shader|vp] [--red-knee K,C] [--blue-knee K,C]
//                        [--control] [--pan PPD --margin WxH [--pan-invert-yaw] [--pan-invert-pitch]
//                         [--pan-shear-ms MS]] [--stats-ms MS] [--check-options] [--no-screen-rate]
//                        [--key-bytes N] [--key-ms MS]
//        sgl-capture-win --synthetic --fps 60 --bitrate 40000000 --frames 1380 --trace run.jsonl > run.sglf
//
// --synthetic: no screen capture. The pictures are the "moving" workload of macos-native/vtbench.swift
//   (the same texture, pan, moving rectangle and 40-block slot marker), made on the CPU as NV12 and given
//   to the encoder on a fixed clock: slot k is due at start + k / fps. A slot whose time has passed before
//   it could be given to the encoder is a miss and is not encoded later. --trace FILE writes one JSON line
//   per slot (slot, scheduled, submit and bitstream-ready times, bytes) and a summary with the SHA-256 of
//   the access units; windows-native/synth_check.py reads it back against the records. 1920x1080 only.
//   Not with the options a synthetic run would not use: --control, --pan, --margin (no screen to steer),
//   --chroma-shift, --convert (no conversion: the pictures are made as NV12) and --stats-ms (the times
//   go to --trace).
//
// --control: commands on stdin, one per line:
//   idr | bitrate BPS | fps N | budget N | budget off | pose YAW PITCH | recenter | quit
//   budget N: the helper encodes a picture only while it has written fewer than N pictures in total
//   (credit flow control, the caller adds the receiver's window to what it has consumed); a capture
//   that has no credit is skipped, an encoded picture is never dropped here.
// --stats-ms MS: every MS a line on stderr with the counters since the start, for the program that
//   started the helper:  STAT t=US out=N screen=N repeats=N skipped=N busy=US
//   t: time since the start; out: pictures written; screen: new desktop frames taken; repeats:
//   pictures made without a change; skipped: desktop frames replaced for want of credit; busy: time
//   spent making pictures, from the start of a compose to its records written (US = microseconds).
//   busy / t near 1 means the helper cannot make more pictures than it does. A quiet screen keeps it
//   low, whatever `out` is.
// --key-bytes N (NVENC with --vbv-frames 1): a key picture may take up to about N bytes (lowDelayKeyFrameScale,
//   1..15 ordinary pictures); every other picture keeps the one-picture VBV. 0 = a key picture is as small as
//   any picture. --key-ms MS: an IDR when MS have passed since the last one (with --keyint 0: IDRs on request
//   and this one by time). 0 = never by time.
// The --fps cap is a fixed grid: picture k may go at start + k / fps, so a late wake-up does not delay
//   every picture after it.
// The screen's refresh rate (EnumDisplaySettings of the captured output), when it is below --fps: the rate
//   control counts with it, and at most one picture goes out per refresh of the screen (a change that comes
//   sooner than 0.9 refresh periods after the last picture goes out with the next change, or one period
//   after the last picture). Not in pan mode. --no-screen-rate switches both off. The start line names it;
//   after a mode change during the stream the helper reads the rate again ("screen now N Hz").
//
// Part of Shramko Goggles Link (AGPL-3.0-or-later).
// NVENC is compiled in only with SGL_NVENC=1 (build.ps1 -Headers <folder with nvEncodeAPI.h>): nvEncodeAPI.h
// (MIT, NVIDIA) from FFmpeg's nv-codec-headers n12.1.14.0, which nothing in this repository downloads.
// Without it the helper encodes with a Media Foundation hardware encoder only.

#define WIN32_LEAN_AND_MEAN
#define _CRT_SECURE_NO_WARNINGS
#define NOMINMAX
#include <windows.h>
#include <d3d11_1.h>
#include <dxgi1_2.h>
#include <d3dcompiler.h>
#include <initguid.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mftransform.h>
#include <mferror.h>
#include <codecapi.h>
#include <strmif.h>
#include <fcntl.h>
#include <io.h>
#include <mmsystem.h>
#include <bcrypt.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#ifndef SGL_NVENC
#define SGL_NVENC 0
#endif
#if SGL_NVENC
#include "nvEncodeAPI.h"
#endif

#pragma comment(lib, "d3d11.lib")
#pragma comment(lib, "dxgi.lib")
#pragma comment(lib, "d3dcompiler.lib")
#pragma comment(lib, "mfplat.lib")
#pragma comment(lib, "mfuuid.lib")
#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "oleaut32.lib")
#pragma comment(lib, "winmm.lib")
#pragma comment(lib, "bcrypt.lib")
#pragma comment(lib, "user32.lib")   // EnumDisplaySettingsW (the screen's refresh rate)

// ------------------------------------------------------------------------------------------ utils
template <class T> struct Com {          // minimal COM pointer
    T *p = nullptr;
    Com() = default;
    Com(const Com &) = delete;
    Com &operator=(const Com &) = delete;
    ~Com() { reset(); }
    void reset() { if (p) { p->Release(); p = nullptr; } }
    T **put() { reset(); return &p; }
    T *operator->() const { return p; }
    operator T *() const { return p; }
};

static std::mutex g_log_mu;
static void logf(const char *fmt, ...) {
    std::lock_guard<std::mutex> lk(g_log_mu);
    va_list ap;
    va_start(ap, fmt);
    fputs("sgl-capture-win: ", stderr);
    vfprintf(stderr, fmt, ap);
    fputc('\n', stderr);
    fflush(stderr);
    va_end(ap);
}

// --stats-ms: the counters since the start (see the top of the file). No prefix: the reader looks for "STAT ".
static void stat_line(uint64_t t_us, uint64_t out, uint64_t screen, uint64_t repeats, uint64_t skipped, uint64_t busy_us) {
    std::lock_guard<std::mutex> lk(g_log_mu);
    fprintf(stderr, "STAT t=%llu out=%llu screen=%llu repeats=%llu skipped=%llu busy=%llu\n",
            (unsigned long long)t_us, (unsigned long long)out, (unsigned long long)screen,
            (unsigned long long)repeats, (unsigned long long)skipped, (unsigned long long)busy_us);
    fflush(stderr);
}

[[noreturn]] static void die(const char *what, HRESULT hr = S_OK) {
    if (hr != S_OK) logf("%s (0x%08lx)", what, (unsigned long)hr);
    else logf("%s", what);
    exit(1);
}
#define CHECK(x, what) do { HRESULT hr_ = (x); if (FAILED(hr_)) die(what, hr_); } while (0)

static int64_t g_qpf;
static int64_t qpc() { LARGE_INTEGER t; QueryPerformanceCounter(&t); return t.QuadPart; }
static uint64_t qpc_us(int64_t t) { return (uint64_t)((double)t * 1e6 / (double)g_qpf); }
static uint64_t now_us() { return qpc_us(qpc()); }

// ---------------------------------------------------------------------------------------- options
struct Options {
    int fps = 100;
    int bitrate = 40000000;
    int adapter = 0, output = 0;
    int keyint = 0;                  // frames between IDRs (0 = only on request / at start)
    int key_ms = 0;                  // an IDR when this long has passed since the last one (0 = never by time)
    int width = 1920, height = 1080;
    int frames = 0;
    double seconds = 0;
    bool probe = false, control = false, check_only = false;
    std::string encoder = "auto";
    float chroma_dx = 0, chroma_dy = 0;   // --chroma-shift: the display draws colour this far left / up (pixels)
    float knee_k = 0, knee_c = 0;         // --red-knee: Cr above K is pressed into K..C (0,0 = off)
    float bknee_k = 0, bknee_c = 0;       // --blue-knee: Cb above K is pressed into K..C (0,0 = off)
    std::string convert = "auto";         // who writes NV12: the shader, the video processor, or the first that can
    int ref_every = 1;               // 1 = every picture is a reference; N = one in N, the rest disposable
    int repeat_ms = 100;             // re-send the last picture when nothing changed for this long (0 = never)
    int vbv_frames = 2;              // VBV size in frames of the average size (bounds the largest picture)
    int screen_rate = 1;             // 1 = at most one picture per refresh of the screen; the rate control counts with it
    int key_bytes = 0;               // NVENC, VBV of 1 picture: a key picture may take up to this many bytes (0 = as any)
    double pan_ppd = 0;              // pan mode: screen pixels per degree of head movement (0 = off)
    int margin_w = 0, margin_h = 0;  // pan mode: picture larger than the window (goggles -X)
    bool pan_invert_yaw = false, pan_invert_pitch = false;
    double pan_shear_ms = 0;         // pan mode: horizontal pre-shear for the rolling scan (0 = off)
    int stats_ms = 0;                // a STAT line on stderr every this many ms (0 = none)
    std::string label;
    bool synthetic = false;          // generated pictures on a fixed clock instead of the screen
    std::string trace;               // --synthetic: JSON lines, one per slot, and a summary
    int warmup_slots = 0;            // --synthetic: slots at the start that are not measured (the trace names it)
};

static void usage() {
    fprintf(stderr,
            "usage: sgl-capture-win --fps 100 --bitrate 40000000 --adapter 0 --output 0 --keyint 100\n"
            "       [--width 1920 --height 1080] [--frames N] [--seconds S] [--probe]\n"
            "       [--encoder auto|nvenc|mf] [--ref-every N] [--repeat-ms MS] [--vbv-frames N]\n"
            "       [--chroma-shift X,Y] [--convert auto|shader|vp] [--red-knee K,C] [--blue-knee K,C]\n"
            "       [--control] [--pan PPD [--margin WxH] [--pan-invert-yaw] [--pan-invert-pitch]\n"
            "        [--pan-shear-ms MS]] [--stats-ms MS] [--check-options] [--label TEXT] [--no-screen-rate]\n"
            "       [--key-bytes N] [--key-ms MS]\n"
            "       sgl-capture-win --synthetic --fps 60 --bitrate 40000000 [--frames N | --seconds S]\n"
            "       [--trace FILE] [--warmup-slots N] [--encoder auto|nvenc|mf] [--keyint N] [--ref-every N]\n"
            "       [--vbv-frames N]\n");
}

static bool parse_options(int argc, char **argv, Options &o) {
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        auto next = [&](const char *name) -> const char * {
            if (i + 1 >= argc) { logf("%s needs a value", name); return nullptr; }
            return argv[++i];
        };
        const char *v = nullptr;
        if (a == "--probe") o.probe = true;
        else if (a == "--control") o.control = true;
        else if (a == "--check-options") o.check_only = true;
        else if (a == "--pan-invert-yaw") o.pan_invert_yaw = true;
        else if (a == "--pan-invert-pitch") o.pan_invert_pitch = true;
        else if (a == "--no-repeat") o.repeat_ms = 0;
        else if (a == "--no-screen-rate") o.screen_rate = 0;
        else if (a == "--synthetic") o.synthetic = true;
        else if (a == "--trace" && (v = next("--trace"))) o.trace = v;
        else if (a == "--warmup-slots" && (v = next("--warmup-slots"))) o.warmup_slots = atoi(v);
        else if (a == "--fps" && (v = next("--fps"))) o.fps = atoi(v);
        else if (a == "--bitrate" && (v = next("--bitrate"))) o.bitrate = atoi(v);
        else if (a == "--adapter" && (v = next("--adapter"))) o.adapter = atoi(v);
        else if ((a == "--output" || a == "--display") && (v = next("--output"))) o.output = atoi(v);
        else if (a == "--keyint" && (v = next("--keyint"))) o.keyint = atoi(v);
        else if (a == "--key-ms" && (v = next("--key-ms"))) o.key_ms = atoi(v);
        else if (a == "--key-bytes" && (v = next("--key-bytes"))) o.key_bytes = atoi(v);
        else if (a == "--width" && (v = next("--width"))) o.width = atoi(v);
        else if (a == "--height" && (v = next("--height"))) o.height = atoi(v);
        else if (a == "--frames" && (v = next("--frames"))) o.frames = atoi(v);
        else if (a == "--seconds" && (v = next("--seconds"))) o.seconds = atof(v);
        else if (a == "--encoder" && (v = next("--encoder"))) o.encoder = v;
        else if (a == "--convert" && (v = next("--convert"))) o.convert = v;
        else if (a == "--chroma-shift" && (v = next("--chroma-shift"))) {
            if (sscanf(v, "%f,%f", &o.chroma_dx, &o.chroma_dy) != 2) { logf("--chroma-shift wants X,Y"); return false; }
        }
        else if (a == "--red-knee" && (v = next("--red-knee"))) {
            if (sscanf(v, "%f,%f", &o.knee_k, &o.knee_c) != 2) { logf("--red-knee wants K,C"); return false; }
        }
        else if (a == "--blue-knee" && (v = next("--blue-knee"))) {
            if (sscanf(v, "%f,%f", &o.bknee_k, &o.bknee_c) != 2) { logf("--blue-knee wants K,C"); return false; }
        }
        else if (a == "--ref-every" && (v = next("--ref-every"))) o.ref_every = atoi(v);
        else if (a == "--repeat-ms" && (v = next("--repeat-ms"))) o.repeat_ms = atoi(v);
        else if (a == "--vbv-frames" && (v = next("--vbv-frames"))) o.vbv_frames = atoi(v);
        else if (a == "--pan" && (v = next("--pan"))) o.pan_ppd = atof(v);
        else if (a == "--margin" && (v = next("--margin"))) {
            if (sscanf(v, "%dx%d", &o.margin_w, &o.margin_h) != 2) { logf("--margin wants WxH"); return false; }
        }
        else if (a == "--pan-shear-ms" && (v = next("--pan-shear-ms"))) o.pan_shear_ms = atof(v);
        else if (a == "--stats-ms" && (v = next("--stats-ms"))) o.stats_ms = atoi(v);
        else if (a == "--label" && (v = next("--label"))) o.label = v;
        else if (a == "-h" || a == "--help") { usage(); exit(0); }
        else { logf("unknown option %s", a.c_str()); return false; }
        if (!v && (a == "--fps" || a == "--bitrate")) return false;
    }
    bool ok = true;
    if (o.fps < 1 || o.fps > 500) { logf("--fps must be 1..500"); ok = false; }
    if (o.bitrate < 100000) { logf("--bitrate is in bits/s (e.g. 40000000)"); ok = false; }
    if (o.width < 64 || o.height < 64 || (o.width & 1) || (o.height & 1)) { logf("bad --width/--height"); ok = false; }
    if (o.ref_every < 1 || o.ref_every > 16) { logf("--ref-every must be 1..16"); ok = false; }
    if (o.vbv_frames < 1 || o.vbv_frames > 30) { logf("--vbv-frames must be 1..30"); ok = false; }
    if (o.key_bytes < 0 || o.key_bytes > (1 << 20)) { logf("--key-bytes must be 0..1048576"); ok = false; }
    if (o.encoder != "auto" && o.encoder != "nvenc" && o.encoder != "mf") { logf("--encoder auto|nvenc|mf"); ok = false; }
    if (!(fabs(o.chroma_dx) <= 8 && fabs(o.chroma_dy) <= 8)) { logf("--chroma-shift X,Y: each within -8..8 pixels"); ok = false; }
    if ((o.knee_k != 0 || o.knee_c != 0) && !(o.knee_k > 0 && o.knee_k < o.knee_c && o.knee_c <= 0.5f)) {
        logf("--red-knee K,C: 0 < K < C <= 0.5"); ok = false;
    }
    if (o.synthetic && (o.knee_k != 0 || o.knee_c != 0)) {   // its pictures are made as NV12: no conversion to change
        logf("--synthetic takes no --red-knee"); ok = false;
    }
    if ((o.bknee_k != 0 || o.bknee_c != 0) && !(o.bknee_k > 0 && o.bknee_k < o.bknee_c && o.bknee_c <= 0.5f)) {
        logf("--blue-knee K,C: 0 < K < C <= 0.5"); ok = false;
    }
    if (o.synthetic && (o.bknee_k != 0 || o.bknee_c != 0)) {
        logf("--synthetic takes no --blue-knee"); ok = false;
    }
    if (o.convert != "auto" && o.convert != "shader" && o.convert != "vp") { logf("--convert auto|shader|vp"); ok = false; }
    if (o.margin_w || o.margin_h) {
        if (o.pan_ppd <= 0) { logf("--margin needs --pan"); ok = false; }
        if (o.margin_w < o.width || o.margin_h < o.height || (o.margin_w & 1) || (o.margin_h & 1)) {
            logf("--margin must be even and at least --width x --height"); ok = false;
        }
    }
    if (o.pan_ppd < 0 || o.pan_ppd > 500) { logf("--pan PPD must be 0..500"); ok = false; }
    if (o.synthetic && !o.screen_rate) { logf("--synthetic takes no --no-screen-rate (it has no screen)"); ok = false; }
    if (o.frames < 0 || o.keyint < 0 || o.repeat_ms < 0 || o.key_ms < 0) { logf("negative counts"); ok = false; }
    if (o.stats_ms && (o.stats_ms < 100 || o.stats_ms > 60000)) { logf("--stats-ms must be 0 or 100..60000"); ok = false; }
    if (o.synthetic) {
        if (o.chroma_dx != 0 || o.chroma_dy != 0 || o.convert != "auto" || o.stats_ms) {
            logf("--synthetic takes no --chroma-shift, --convert or --stats-ms"); ok = false;
        }
        if (o.width != 1920 || o.height != 1080) { logf("--synthetic pictures are 1920x1080"); ok = false; }
        if (o.control || o.pan_ppd > 0 || o.margin_w || o.margin_h) {
            logf("--synthetic takes no --control, --pan or --margin"); ok = false;
        }
        if (o.key_ms) { logf("--synthetic takes no --key-ms (its key pictures come by --keyint)"); ok = false; }
    } else if (!o.trace.empty() || o.warmup_slots) {
        logf("--trace and --warmup-slots need --synthetic"); ok = false;
    }
    if (o.probe && !o.frames) o.frames = 10;
    if (o.synthetic && ok) {
        const double planned = o.frames ? (double)o.frames : o.seconds > 0 ? ceil(o.seconds * o.fps) : 0;
        if (o.warmup_slots < 0 || (planned > 0 && o.warmup_slots >= planned)) {
            logf("--warmup-slots must be 0 or more, and less than the slots of the run"); ok = false;
        }
    }
    return ok;
}

// ------------------------------------------------------------------------------------------ output
static HANDLE g_out;
static bool g_out_null;          // --probe: nothing on stdout

static bool write_all(const void *p, size_t n) {
    if (g_out_null) return true;
    const uint8_t *b = (const uint8_t *)p;
    while (n) {
        DWORD w = 0;
        if (!WriteFile(g_out, b, (DWORD)std::min<size_t>(n, 1 << 24), &w, nullptr) || !w) return false;
        b += w; n -= w;
    }
    return true;
}

#pragma pack(push, 1)
struct RecHdr { char magic[4]; uint32_t len; uint8_t flags; uint64_t t_us; };
#pragma pack(pop)
static_assert(sizeof(RecHdr) == 17, "SGLF header is 17 bytes (struct '<4sIBQ')");

static bool write_record(const char *magic, uint8_t flags, uint64_t t_us, const void *data, uint32_t len) {
    RecHdr h;
    memcpy(h.magic, magic, 4);
    h.len = len; h.flags = flags; h.t_us = t_us;
    // one write per record: the reader never sees half a header for long
    std::vector<uint8_t> buf(sizeof(h) + len);
    memcpy(buf.data(), &h, sizeof(h));
    if (len) memcpy(buf.data() + sizeof(h), data, len);
    return write_all(buf.data(), buf.size());
}

// ------------------------------------------------------------------------------- Annex-B helpers
static const uint8_t AUD[] = { 0, 0, 0, 1, 0x09, 0xf0 };

struct Nal { size_t off, len; uint8_t type; };
static std::vector<Nal> split_nals(const uint8_t *p, size_t n) {
    std::vector<Nal> out;
    size_t i = 0, start = SIZE_MAX;
    while (i + 3 <= n) {
        if (p[i] == 0 && p[i + 1] == 0 && p[i + 2] == 1) {
            if (start != SIZE_MAX) {
                size_t end = i;
                while (end > start && p[end - 1] == 0) end--;          // trailing zeros / 4-byte code
                out.push_back({ start, end - start, (uint8_t)(p[start] & 0x1f) });
            }
            start = i + 3;
            i += 3;
            continue;
        }
        i++;
    }
    if (start != SIZE_MAX && start < n) out.push_back({ start, n - start, (uint8_t)(p[start] & 0x1f) });
    return out;
}

// Normalise one encoder access unit: AUD first, SPS/PPS before IDR slices (from `params` when the
// encoder left them out), no filler (type 12) and no encoder AUDs. Returns false without a slice.
static bool make_au(const uint8_t *p, size_t n, std::vector<uint8_t> &params, std::vector<uint8_t> &au,
                    bool *idr, bool *nonref) {
    auto nals = split_nals(p, n);
    std::vector<uint8_t> sps_pps, body;
    bool has_slice = false, has_params = false;
    *idr = false; *nonref = false;
    for (auto &x : nals) {
        if (!x.len) continue;
        if (x.type == 9 || x.type == 12) continue;
        std::vector<uint8_t> &dst = (x.type == 7 || x.type == 8) ? sps_pps : body;
        if (x.type == 7 || x.type == 8) has_params = true;
        if (x.type == 1 || x.type == 5) {
            if (!has_slice) *nonref = ((p[x.off] >> 5) & 3) == 0 && x.type == 1;
            has_slice = true;
            if (x.type == 5) *idr = true;
        }
        static const uint8_t sc[] = { 0, 0, 0, 1 };
        dst.insert(dst.end(), sc, sc + 4);
        dst.insert(dst.end(), p + x.off, p + x.off + x.len);
    }
    if (!has_slice) return false;
    if (has_params) params = sps_pps;
    au.clear();
    au.insert(au.end(), AUD, AUD + sizeof(AUD));
    if (*idr) au.insert(au.end(), params.begin(), params.end());
    au.insert(au.end(), body.begin(), body.end());
    return true;
}

// The SPS fields this helper relies on (H.264 7.3.2.1.1), read from the encoder's own output.
struct SpsInfo { bool ok = false; int profile = 0, level = 0, frame_num_bits = 0, poc_type = -1, max_refs = -1; };
struct BitReader {
    std::vector<uint8_t> b;
    size_t pos = 0;
    bool bad = false;
    uint32_t u(int n) {
        uint32_t v = 0;
        while (n-- > 0) {
            if (pos >= b.size() * 8) { bad = true; return 0; }
            v = (v << 1) | ((b[pos >> 3] >> (7 - (pos & 7))) & 1u);
            pos++;
        }
        return v;
    }
    uint32_t ue() {
        int z = 0;
        while (!u(1)) if (bad || ++z > 31) { bad = true; return 0; }
        return z ? (1u << z) - 1 + u(z) : 0;
    }
    void se() { ue(); }
};
static SpsInfo parse_sps(const std::vector<uint8_t> &params) {
    SpsInfo s;
    for (auto &x : split_nals(params.data(), params.size())) {
        if (x.type != 7) continue;
        BitReader r;
        size_t zeros = 0;
        for (size_t i = 1; i < x.len; i++) {                 // RBSP: without emulation-prevention bytes
            uint8_t c = params[x.off + i];
            if (zeros >= 2 && c == 3) { zeros = 0; continue; }
            zeros = c ? 0 : zeros + 1;
            r.b.push_back(c);
        }
        s.profile = (int)r.u(8);
        r.u(8);
        s.level = (int)r.u(8);
        r.ue();                                              // seq_parameter_set_id
        static const int high[] = { 100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135 };
        for (int h : high) {
            if (s.profile != h) continue;
            if (r.ue() == 3) r.u(1);                         // chroma_format_idc, separate_colour_plane
            r.ue(); r.ue(); r.u(1);                          // bit depths, qpprime_y_zero_transform_bypass
            if (r.u(1)) return s;                            // scaling matrices: not read here (ok = false)
        }
        s.frame_num_bits = (int)r.ue() + 4;
        s.poc_type = (int)r.ue();
        if (s.poc_type == 0) r.ue();
        else if (s.poc_type == 1) {
            r.u(1); r.se(); r.se();
            uint32_t n = r.ue();
            for (uint32_t i = 0; i < n && !r.bad; i++) r.se();
        }
        s.max_refs = (int)r.ue();
        s.ok = !r.bad;
        return s;
    }
    return s;
}

// --------------------------------------------------------------------------------------- encoders
struct EncodedAU {
    std::vector<uint8_t> data;
    bool key = false, nonref = false;
    // For --synthetic's trace (the session does not read these). input: which encode() call of this
    // encoder the picture came from, counted from 0 (-1 = not known: t_submit is then not set).
    // t_submit: QPC microseconds right before the picture was given to the encoder. t_ready: when its
    // bitstream was in our hands.
    int64_t input = -1;
    uint64_t t_submit = 0, t_ready = 0;
};

struct Encoder {
    virtual ~Encoder() = default;
    virtual const char *name() const = 0;
    // Encode the NV12 texture. idr forces an IDR; ref = false makes a non-reference picture where
    // supports_nonref(). Appends the access units that came out (NVENC: exactly this picture; a
    // Media Foundation encoder may hand one out later). false = the encoder failed.
    virtual bool encode(ID3D11Texture2D *nv12, bool idr, bool ref, std::vector<EncodedAU> &outs) = 0;
    virtual void reconfigure(int fps, int bitrate) = 0;
    virtual bool supports_nonref() const = 0;
    const std::vector<uint8_t> &params() const { return params_; }    // newest SPS + PPS (Annex-B)
    // The two below are for --synthetic's trace; a session calls neither.
    // Did the encoder's input call take the picture of the last encode()? Also true when that call then
    // gave no access unit, or failed after it.
    bool accepted() const { return accepted_; }
    // The end of the input: appends the access units the encoder still holds. true = the encoder
    // confirmed that it holds nothing more. No encode() after it.
    virtual bool finish(std::vector<EncodedAU> &outs) = 0;
protected:
    std::vector<uint8_t> params_;
    bool accepted_ = false;
};

#if SGL_NVENC
// ---- NVENC ----
// enablePTD = 0: this helper decides every picture's type (IDR or P) and whether it is a reference.
// NVENC then needs pictureType, refPicFlag and displayPOCSyntax per picture (nvEncodeAPI.h,
// NvEncEncodePicture). One reference frame, one slice, no B-frames, no reordering.
class NvencEncoder : public Encoder {
public:
    bool open(ID3D11Device *dev, int w, int h, int fps, int bitrate, int vbv_frames, int key_bytes) {
        key_bytes_ = key_bytes;
        // only the driver's copy in System32: never one from the application or current folder or PATH
        lib_ = LoadLibraryExW(L"nvEncodeAPI64.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (!lib_) { logf("nvenc: nvEncodeAPI64.dll not in System32 (no NVIDIA driver)"); return false; }
        auto get_max = (NVENCSTATUS(NVENCAPI *)(uint32_t *))GetProcAddress(lib_, "NvEncodeAPIGetMaxSupportedVersion");
        auto create = (NVENCSTATUS(NVENCAPI *)(NV_ENCODE_API_FUNCTION_LIST *))GetProcAddress(lib_, "NvEncodeAPICreateInstance");
        if (!get_max || !create) { logf("nvenc: entry points missing"); return false; }
        uint32_t maxv = 0;
        get_max(&maxv);
        uint32_t need = (NVENCAPI_MAJOR_VERSION << 4) | NVENCAPI_MINOR_VERSION;
        if (maxv < need) {
            logf("nvenc: the driver supports API %u.%u, this helper needs %u.%u: update the NVIDIA driver",
                 maxv >> 4, maxv & 15, need >> 4, need & 15);
            return false;
        }
        nv_.version = NV_ENCODE_API_FUNCTION_LIST_VER;
        if (create(&nv_) != NV_ENC_SUCCESS) { logf("nvenc: NvEncodeAPICreateInstance failed"); return false; }
        NV_ENC_OPEN_ENCODE_SESSION_EX_PARAMS op = {};
        op.version = NV_ENC_OPEN_ENCODE_SESSION_EX_PARAMS_VER;
        op.device = dev;
        op.deviceType = NV_ENC_DEVICE_TYPE_DIRECTX;
        op.apiVersion = NVENCAPI_VERSION;
        NVENCSTATUS st = nv_.nvEncOpenEncodeSessionEx(&op, &enc_);
        if (st != NV_ENC_SUCCESS) { logf("nvenc: open session on this adapter: %d", (int)st); enc_ = nullptr; return false; }
        w_ = w; h_ = h;
        NV_ENC_PRESET_CONFIG pc = {};
        pc.version = NV_ENC_PRESET_CONFIG_VER;
        pc.presetCfg.version = NV_ENC_CONFIG_VER;
        st = nv_.nvEncGetEncodePresetConfigEx(enc_, NV_ENC_CODEC_H264_GUID, NV_ENC_PRESET_P1_GUID,
                                              NV_ENC_TUNING_INFO_ULTRA_LOW_LATENCY, &pc);
        if (st != NV_ENC_SUCCESS) { logf("nvenc: preset P1/ULL: %d", (int)st); return false; }
        cfg_ = pc.presetCfg;
        cfg_.version = NV_ENC_CONFIG_VER;
        cfg_.profileGUID = NV_ENC_H264_PROFILE_HIGH_GUID;
        cfg_.gopLength = NVENC_INFINITE_GOPLENGTH;               // IDRs come from this helper
        cfg_.frameIntervalP = 1;                                  // no B-frames
        set_rate(fps, bitrate, vbv_frames);
        NV_ENC_CONFIG_H264 &hc = cfg_.encodeCodecConfig.h264Config;
        hc.idrPeriod = NVENC_INFINITE_GOPLENGTH;
        hc.outputAUD = 1;
        hc.repeatSPSPPS = 1;
        hc.maxNumRefFrames = 1;                                   // the goggles' decoder: 1 reference
        hc.numRefL0 = NV_ENC_NUM_REF_FRAMES_1;
        hc.sliceMode = 0; hc.sliceModeData = 0;                   // one slice
        hc.enableFillerDataInsertion = 0;
        hc.h264VUIParameters.videoSignalTypePresentFlag = 1;
        hc.h264VUIParameters.videoFormat = NV_ENC_VUI_VIDEO_FORMAT_UNSPECIFIED;
        hc.h264VUIParameters.videoFullRangeFlag = 0;
        hc.h264VUIParameters.colourDescriptionPresentFlag = 1;
        hc.h264VUIParameters.colourPrimaries = NV_ENC_VUI_COLOR_PRIMARIES_BT709;
        hc.h264VUIParameters.transferCharacteristics = NV_ENC_VUI_TRANSFER_CHARACTERISTIC_BT709;
        hc.h264VUIParameters.colourMatrix = NV_ENC_VUI_MATRIX_COEFFS_BT709;
        ip_ = {};
        ip_.version = NV_ENC_INITIALIZE_PARAMS_VER;
        ip_.encodeGUID = NV_ENC_CODEC_H264_GUID;
        ip_.presetGUID = NV_ENC_PRESET_P1_GUID;
        ip_.tuningInfo = NV_ENC_TUNING_INFO_ULTRA_LOW_LATENCY;
        ip_.encodeWidth = ip_.darWidth = ip_.maxEncodeWidth = (uint32_t)w;
        ip_.encodeHeight = ip_.darHeight = ip_.maxEncodeHeight = (uint32_t)h;
        ip_.frameRateNum = (uint32_t)fps; ip_.frameRateDen = 1;
        ip_.enablePTD = 0;
        ip_.enableEncodeAsync = 0;
        ip_.encodeConfig = &cfg_;
        st = nv_.nvEncInitializeEncoder(enc_, &ip_);
        if (st != NV_ENC_SUCCESS) { logf("nvenc: initialize: %d", (int)st); return false; }
        NV_ENC_CREATE_BITSTREAM_BUFFER bb = {};
        bb.version = NV_ENC_CREATE_BITSTREAM_BUFFER_VER;
        if (nv_.nvEncCreateBitstreamBuffer(enc_, &bb) != NV_ENC_SUCCESS) { logf("nvenc: bitstream buffer"); return false; }
        bs_ = bb.bitstreamBuffer;
        return true;
    }
    ~NvencEncoder() override {
        if (enc_) {
            for (auto &r : regs_) nv_.nvEncUnregisterResource(enc_, r.second);
            if (bs_) nv_.nvEncDestroyBitstreamBuffer(enc_, bs_);
            nv_.nvEncDestroyEncoder(enc_);
        }
        if (lib_) FreeLibrary(lib_);     // last: nv_ points into it; also after a failed open (Media Foundation then)
    }
    const char *name() const override { return "nvenc"; }
    bool supports_nonref() const override { return true; }

    bool encode(ID3D11Texture2D *tex, bool idr, bool ref, std::vector<EncodedAU> &outs) override {
        const int64_t input = inputs_++;                     // this call's index, also when it fails below
        accepted_ = false;
        NV_ENC_REGISTERED_PTR reg = nullptr;
        for (auto &r : regs_) if (r.first == tex) reg = r.second;
        if (!reg) {
            NV_ENC_REGISTER_RESOURCE rr = {};
            rr.version = NV_ENC_REGISTER_RESOURCE_VER;
            rr.resourceType = NV_ENC_INPUT_RESOURCE_TYPE_DIRECTX;
            rr.width = (uint32_t)w_; rr.height = (uint32_t)h_;
            rr.resourceToRegister = tex;
            rr.bufferFormat = NV_ENC_BUFFER_FORMAT_NV12;
            rr.bufferUsage = NV_ENC_INPUT_IMAGE;
            NVENCSTATUS rs = nv_.nvEncRegisterResource(enc_, &rr);
            if (rs != NV_ENC_SUCCESS) { logf("nvenc: register texture: %d", (int)rs); return false; }
            reg = rr.registeredResource;
            regs_.push_back({ tex, reg });
        }
        NV_ENC_MAP_INPUT_RESOURCE mp = {};
        mp.version = NV_ENC_MAP_INPUT_RESOURCE_VER;
        mp.registeredResource = reg;
        if (nv_.nvEncMapInputResource(enc_, &mp) != NV_ENC_SUCCESS) { logf("nvenc: map input"); return false; }
        if (idr) poc_ = 0;
        NV_ENC_PIC_PARAMS pp = {};
        pp.version = NV_ENC_PIC_PARAMS_VER;
        pp.inputWidth = (uint32_t)w_; pp.inputHeight = (uint32_t)h_; pp.inputPitch = 0;
        pp.inputBuffer = mp.mappedResource;
        pp.bufferFmt = mp.mappedBufferFmt;
        pp.outputBitstream = bs_;
        pp.pictureStruct = NV_ENC_PIC_STRUCT_FRAME;
        pp.inputTimeStamp = frame_++;
        pp.pictureType = idr ? NV_ENC_PIC_TYPE_IDR : NV_ENC_PIC_TYPE_P;
        if (idr) pp.encodePicFlags = NV_ENC_PIC_FLAG_OUTPUT_SPSPPS;    // FORCEIDR is for enablePTD = 1 only
        pp.codecPicParams.h264PicParams.refPicFlag = (idr || ref) ? 1 : 0;
        pp.codecPicParams.h264PicParams.displayPOCSyntax = 2 * poc_++;
        uint64_t t_submit = now_us();
        NVENCSTATUS st = nv_.nvEncEncodePicture(enc_, &pp);
        bool ok = false;
        // NEED_MORE_INPUT: the picture was taken and is held back. This set-up (no B-frames, picture types
        // from this helper) should never give it; such a picture is not collected, and finish() says so.
        if (st == NV_ENC_ERR_NEED_MORE_INPUT) held_ = true;
        accepted_ = st == NV_ENC_SUCCESS || st == NV_ENC_ERR_NEED_MORE_INPUT;
        if (st == NV_ENC_SUCCESS) {
            NV_ENC_LOCK_BITSTREAM lb = {};
            lb.version = NV_ENC_LOCK_BITSTREAM_VER;
            lb.outputBitstream = bs_;
            if (nv_.nvEncLockBitstream(enc_, &lb) == NV_ENC_SUCCESS) {
                EncodedAU au;
                au.t_ready = now_us();
                au.t_submit = t_submit;
                au.input = input;
                ok = make_au((const uint8_t *)lb.bitstreamBufferPtr, lb.bitstreamSizeInBytes, params_, au.data,
                             &au.key, &au.nonref);
                nv_.nvEncUnlockBitstream(enc_, bs_);
                if (ok) outs.push_back(std::move(au));
            }
        } else if (errors_++ < 10) {
            logf("nvenc: encode picture: %d", (int)st);
        }
        nv_.nvEncUnmapInputResource(enc_, mp.mappedResource);
        return ok;
    }

    // Synchronous encoding without B-frames: the bitstream of every picture was locked in that picture's
    // own encode() call, so the end of the stream has nothing to hand out. The encoder confirms the end
    // by taking the end-of-stream notice (nvEncodeAPI.h: NV_ENC_PIC_FLAG_EOS, all other members 0).
    bool finish(std::vector<EncodedAU> &) override {
        NV_ENC_PIC_PARAMS pp = {};
        pp.version = NV_ENC_PIC_PARAMS_VER;
        pp.encodePicFlags = NV_ENC_PIC_FLAG_EOS;
        NVENCSTATUS st = nv_.nvEncEncodePicture(enc_, &pp);
        if (st != NV_ENC_SUCCESS) logf("nvenc: end of stream: %d", (int)st);
        return st == NV_ENC_SUCCESS && !held_;
    }

    void reconfigure(int fps, int bitrate) override {
        NV_ENC_CONFIG keep = cfg_;
        set_rate(fps, bitrate, vbv_frames_);
        NV_ENC_INITIALIZE_PARAMS ip = ip_;
        ip.frameRateNum = (uint32_t)fps;
        NV_ENC_RECONFIGURE_PARAMS rp = {};
        rp.version = NV_ENC_RECONFIGURE_PARAMS_VER;
        rp.reInitEncodeParams = ip;
        rp.resetEncoder = 0;
        rp.forceIDR = 0;
        NVENCSTATUS st = nv_.nvEncReconfigureEncoder(enc_, &rp);
        if (st == NV_ENC_SUCCESS) ip_ = ip;
        else cfg_ = keep;                                   // the encoder keeps its old settings
        logf("nvenc: reconfigure %d fps %d bit/s: %s", fps, bitrate, st == NV_ENC_SUCCESS ? "ok" : "refused");
    }

private:
    void set_rate(int fps, int bitrate, int vbv_frames) {
        vbv_frames_ = vbv_frames;
        // Capped VBR, not CBR: no filler bytes on the wire, and a VBV of a few average pictures
        // bounds every picture (IDRs included), which bounds the time one picture takes on the link.
        cfg_.rcParams.rateControlMode = NV_ENC_PARAMS_RC_VBR;
        cfg_.rcParams.averageBitRate = (uint32_t)bitrate;
        cfg_.rcParams.maxBitRate = (uint32_t)bitrate;
        uint32_t vbv = (uint32_t)((double)bitrate / fps * vbv_frames);
        cfg_.rcParams.vbvBufferSize = vbv;
        cfg_.rcParams.vbvInitialDelay = vbv;
        cfg_.rcParams.zeroReorderDelay = 1;
        // The key picture budget (--key-bytes). lowDelayKeyFrameScale is the ratio of a key picture's bytes to an
        // ordinary picture's with a one-picture VBV; the ultra-low-latency tuning sets it to 1, so a key picture is
        // as small as any picture and looks coarser than the pictures before it on a still screen (a twitch in
        // the goggles at each key picture). The driver ignores a ratio above 15 (ffmpeg's -ldkfs: 16 had no effect).
        if (key_bytes_ > 0 && vbv_frames == 1) {
            double pic = (double)bitrate / 8.0 / fps;
            cfg_.rcParams.lowDelayKeyFrameScale = (uint8_t)std::max(1, std::min(15, (int)(key_bytes_ / pic + 0.5)));
        }
    }
    HMODULE lib_ = nullptr;              // nvEncodeAPI64.dll, freed by the destructor
    NV_ENCODE_API_FUNCTION_LIST nv_ = {};
    void *enc_ = nullptr;
    NV_ENC_OUTPUT_PTR bs_ = nullptr;
    NV_ENC_CONFIG cfg_ = {};
    NV_ENC_INITIALIZE_PARAMS ip_ = {};
    std::vector<std::pair<ID3D11Texture2D *, NV_ENC_REGISTERED_PTR>> regs_;
    int w_ = 0, h_ = 0, vbv_frames_ = 2;
    int key_bytes_ = 0;                  // --key-bytes (0 = the driver's ratio)
    uint32_t poc_ = 0, errors_ = 0;
    uint64_t frame_ = 0;
    int64_t inputs_ = 0;                 // encode() calls so far (EncodedAU::input)
    bool held_ = false;                  // the encoder held a picture back once (see encode())
};
#endif  // SGL_NVENC

// ---- Media Foundation hardware MFT (AMD, Intel; NVIDIA has one too) ----
// Hardware encoder MFTs are asynchronous: input only after METransformNeedInput, output after
// METransformHaveOutput. The events arrive on a Media Foundation thread (BeginGetEvent) and are
// counted here; encode() waits on a Win32 event, never polls.
class MfEvents : public IMFAsyncCallback {
public:
    explicit MfEvents(IMFMediaEventGenerator *g) : gen_(g) {
        gen_->AddRef();
        ev_ = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    }
    bool begin() { return SUCCEEDED(gen_->BeginGetEvent(this, nullptr)); }
    void stop() { stopping_ = true; }
    // take one HaveOutput event, waiting until the deadline (GetTickCount64 ms)
    bool take_have(uint64_t deadline) { return take(have_, deadline); }
    bool failed() { std::lock_guard<std::mutex> lk(mu_); return failed_; }
    // Before an input: 2 = an output is ready (it is taken first), 1 = the encoder asks for input,
    // 0 = neither by the deadline, or the encoder failed.
    int take_have_or_need(uint64_t deadline) {
        for (;;) {
            {
                std::lock_guard<std::mutex> lk(mu_);
                if (have_ > 0) { have_--; return 2; }
                if (need_ > 0) { need_--; return 1; }
                if (failed_) return 0;
            }
            uint64_t now = GetTickCount64();
            if (now >= deadline) return 0;
            WaitForSingleObject(ev_, (DWORD)(deadline - now));
        }
    }
    // After the drain command: 1 = an output is ready, 2 = the drain is complete, 0 = neither by the
    // deadline, or the encoder failed. The events come one after the other, so every output before the
    // end of the drain has been counted when 2 is returned.
    int take_have_or_drained(uint64_t deadline) {
        for (;;) {
            {
                std::lock_guard<std::mutex> lk(mu_);
                if (have_ > 0) { have_--; return 1; }
                if (drained_) return 2;
                if (failed_) return 0;
            }
            uint64_t now = GetTickCount64();
            if (now >= deadline) return 0;
            WaitForSingleObject(ev_, (DWORD)(deadline - now));
        }
    }

    STDMETHODIMP QueryInterface(REFIID iid, void **pv) override {
        if (iid == __uuidof(IUnknown) || iid == __uuidof(IMFAsyncCallback)) {
            *pv = static_cast<IMFAsyncCallback *>(this);
            AddRef();
            return S_OK;
        }
        *pv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ++refs_; }
    STDMETHODIMP_(ULONG) Release() override {
        ULONG r = --refs_;
        if (!r) delete this;
        return r;
    }
    STDMETHODIMP GetParameters(DWORD *, DWORD *) override { return E_NOTIMPL; }
    STDMETHODIMP Invoke(IMFAsyncResult *res) override {
        Com<IMFMediaEvent> e;
        bool again = false;
        {
            std::lock_guard<std::mutex> lk(mu_);
            if (SUCCEEDED(gen_->EndGetEvent(res, e.put())) && e.p) {
                MediaEventType t = MEUnknown;
                HRESULT st = S_OK;
                e->GetType(&t);
                e->GetStatus(&st);
                if (t == METransformNeedInput) need_++;
                else if (t == METransformHaveOutput) have_++;
                else if (t == METransformDrainComplete && SUCCEEDED(st)) drained_ = true;
                else if (t == MEError || FAILED(st)) failed_ = true;
                again = !stopping_;
            } else {
                failed_ = true;                         // shut down, or the encoder broke
            }
        }
        SetEvent(ev_);
        if (again && FAILED(gen_->BeginGetEvent(this, nullptr))) {
            std::lock_guard<std::mutex> lk(mu_);
            failed_ = true;
        }
        return S_OK;
    }

private:
    ~MfEvents() { gen_->Release(); CloseHandle(ev_); }
    bool take(int &counter, uint64_t deadline) {
        for (;;) {
            {
                std::lock_guard<std::mutex> lk(mu_);
                if (counter > 0) { counter--; return true; }
                if (failed_) return false;
            }
            uint64_t now = GetTickCount64();
            if (now >= deadline) return false;
            WaitForSingleObject(ev_, (DWORD)(deadline - now));   // auto-reset: set after each count
        }
    }
    IMFMediaEventGenerator *gen_;
    HANDLE ev_;
    std::mutex mu_;
    std::atomic<ULONG> refs_{ 1 };
    std::atomic<bool> stopping_{ false };
    int need_ = 0, have_ = 0;
    bool failed_ = false, drained_ = false;
};

class MfEncoder : public Encoder {
public:
    bool open(ID3D11Device *dev, IDXGIAdapter1 *adapter, int w, int h, int fps, int bitrate, int vbv_frames) {
        if (FAILED(MFStartup(MF_VERSION, MFSTARTUP_NOSOCKET))) { logf("mf: MFStartup failed"); return false; }
        started_ = true;
        DXGI_ADAPTER_DESC1 ad = {};
        adapter->GetDesc1(&ad);
        Com<IMFAttributes> ea;
        MFCreateAttributes(ea.put(), 1);
        ea->SetBlob(MFT_ENUM_ADAPTER_LUID, (const UINT8 *)&ad.AdapterLuid, sizeof(ad.AdapterLuid));
        MFT_REGISTER_TYPE_INFO in = { MFMediaType_Video, MFVideoFormat_NV12 };
        MFT_REGISTER_TYPE_INFO outt = { MFMediaType_Video, MFVideoFormat_H264 };
        IMFActivate **acts = nullptr;
        UINT32 n = 0;
        HRESULT hr = MFTEnum2(MFT_CATEGORY_VIDEO_ENCODER, MFT_ENUM_FLAG_HARDWARE | MFT_ENUM_FLAG_SORTANDFILTER,
                              &in, &outt, ea, &acts, &n);
        if (FAILED(hr) || !n) { logf("mf: no hardware H.264 encoder on this adapter"); return false; }
        for (UINT32 i = 0; i < n && !mft_.p; i++) {
            WCHAR fn[128] = L"?";
            acts[i]->GetString(MFT_FRIENDLY_NAME_Attribute, fn, 128, nullptr);
            if (SUCCEEDED(acts[i]->ActivateObject(IID_PPV_ARGS(mft_.put()))))
                WideCharToMultiByte(CP_UTF8, 0, fn, -1, name_, sizeof(name_) - 1, nullptr, nullptr);
        }
        for (UINT32 i = 0; i < n; i++) acts[i]->Release();
        CoTaskMemFree(acts);
        if (!mft_.p) { logf("mf: cannot start the encoder"); return false; }
        Com<IMFAttributes> at;
        if (SUCCEEDED(mft_->GetAttributes(at.put())) && at.p) {
            UINT32 async = 0;
            at->GetUINT32(MF_TRANSFORM_ASYNC, &async);
            if (async) at->SetUINT32(MF_TRANSFORM_ASYNC_UNLOCK, TRUE);
            async_ = async != 0;
            at->SetUINT32(MF_LOW_LATENCY, TRUE);
        }
        UINT token = 0;
        if (FAILED(MFCreateDXGIDeviceManager(&token, mgr_.put())) || FAILED(mgr_->ResetDevice(dev, token))) {
            logf("mf: DXGI device manager"); return false;
        }
        if (FAILED(mft_->ProcessMessage(MFT_MESSAGE_SET_D3D_MANAGER, (ULONG_PTR)mgr_.p))) {
            logf("mf: %s does not take D3D11 surfaces", name_); return false;
        }
        mft_->QueryInterface(IID_PPV_ARGS(codec_.put()));
        if (codec_.p) {
            set_codec(CODECAPI_AVLowLatencyMode, VT_BOOL, 1, "AVLowLatencyMode");
            set_codec(CODECAPI_AVEncCommonRateControlMode, VT_UI4, eAVEncCommonRateControlMode_PeakConstrainedVBR, "AVEncCommonRateControlMode");
            set_codec(CODECAPI_AVEncCommonMeanBitRate, VT_UI4, (ULONG)bitrate, "AVEncCommonMeanBitRate");
            set_codec(CODECAPI_AVEncCommonMaxBitRate, VT_UI4, (ULONG)bitrate, "AVEncCommonMaxBitRate");
            set_codec(CODECAPI_AVEncCommonBufferSize, VT_UI4, (ULONG)((double)bitrate / fps * vbv_frames), "AVEncCommonBufferSize");
            set_codec(CODECAPI_AVEncMPVDefaultBPictureCount, VT_UI4, 0, "AVEncMPVDefaultBPictureCount");
            set_codec(CODECAPI_AVEncMPVGOPSize, VT_UI4, 0, "AVEncMPVGOPSize");         // IDRs come from this helper
            set_codec(CODECAPI_AVEncVideoMaxNumRefFrame, VT_UI4, 1, "AVEncVideoMaxNumRefFrame");
        }
        Com<IMFMediaType> ot;
        MFCreateMediaType(ot.put());
        ot->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
        ot->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_H264);
        ot->SetUINT32(MF_MT_AVG_BITRATE, (UINT32)bitrate);
        MFSetAttributeSize(ot, MF_MT_FRAME_SIZE, (UINT32)w, (UINT32)h);
        MFSetAttributeRatio(ot, MF_MT_FRAME_RATE, (UINT32)fps, 1);
        MFSetAttributeRatio(ot, MF_MT_PIXEL_ASPECT_RATIO, 1, 1);
        ot->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive);
        ot->SetUINT32(MF_MT_MPEG2_PROFILE, eAVEncH264VProfile_High);
        ot->SetUINT32(MF_MT_VIDEO_NOMINAL_RANGE, MFNominalRange_16_235);
        ot->SetUINT32(MF_MT_YUV_MATRIX, MFVideoTransferMatrix_BT709);
        ot->SetUINT32(MF_MT_VIDEO_PRIMARIES, MFVideoPrimaries_BT709);
        ot->SetUINT32(MF_MT_TRANSFER_FUNCTION, MFVideoTransFunc_709);
        if (FAILED(hr = mft_->SetOutputType(0, ot, 0))) { logf("mf: output type (0x%08lx)", (unsigned long)hr); return false; }
        Com<IMFMediaType> it;
        MFCreateMediaType(it.put());
        it->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
        it->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_NV12);
        MFSetAttributeSize(it, MF_MT_FRAME_SIZE, (UINT32)w, (UINT32)h);
        MFSetAttributeRatio(it, MF_MT_FRAME_RATE, (UINT32)fps, 1);
        it->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive);
        it->SetUINT32(MF_MT_VIDEO_NOMINAL_RANGE, MFNominalRange_16_235);
        it->SetUINT32(MF_MT_YUV_MATRIX, MFVideoTransferMatrix_BT709);
        if (FAILED(hr = mft_->SetInputType(0, it, 0))) { logf("mf: input type (0x%08lx)", (unsigned long)hr); return false; }
        Com<IMFMediaType> cur;
        if (SUCCEEDED(mft_->GetOutputCurrentType(0, cur.put()))) seed_params(cur);
        if (async_) {
            Com<IMFMediaEventGenerator> gen;
            if (FAILED(mft_->QueryInterface(IID_PPV_ARGS(gen.put())))) { logf("mf: no event generator"); return false; }
            events_ = new MfEvents(gen);
            if (!events_->begin()) { logf("mf: BeginGetEvent failed"); return false; }
        }
        mft_->ProcessMessage(MFT_MESSAGE_COMMAND_FLUSH, 0);
        mft_->ProcessMessage(MFT_MESSAGE_NOTIFY_BEGIN_STREAMING, 0);
        mft_->ProcessMessage(MFT_MESSAGE_NOTIFY_START_OF_STREAM, 0);
        period_100ns_ = 10000000LL / fps;
        logf("mf: %s (%s)", name_, async_ ? "async" : "sync");
        return true;
    }
    ~MfEncoder() override {
        if (events_) events_->stop();
        if (mft_.p) {
            mft_->ProcessMessage(MFT_MESSAGE_NOTIFY_END_STREAMING, 0);
            Com<IMFShutdown> sd;
            if (SUCCEEDED(mft_->QueryInterface(IID_PPV_ARGS(sd.put())))) sd->Shutdown();   // ends BeginGetEvent
        }
        if (events_) events_->Release();
        codec_.reset(); mft_.reset(); mgr_.reset();
        if (started_) MFShutdown();
    }
    const char *name() const override { return "mf"; }
    bool supports_nonref() const override { return false; }

    bool encode(ID3D11Texture2D *tex, bool idr, bool ref, std::vector<EncodedAU> &outs) override {
        (void)ref;
        const int64_t input = inputs_++;                     // this call's index, also when it fails below
        accepted_ = false;
        if (idr && codec_.p) set_codec(CODECAPI_AVEncVideoForceKeyFrame, VT_UI4, 1);
        Com<IMFMediaBuffer> buf;
        if (FAILED(MFCreateDXGISurfaceBuffer(__uuidof(ID3D11Texture2D), tex, 0, FALSE, buf.put()))) return false;
        Com<IMFSample> s;
        MFCreateSample(s.put());
        s->AddBuffer(buf);
        LONGLONG sample_time = frame_ * period_100ns_;      // also pairs an output with its input (pair_submit)
        s->SetSampleTime(sample_time);
        s->SetSampleDuration(period_100ns_);
        frame_++;
        uint64_t deadline = GetTickCount64() + 500;
        // An output that came after its own call had returned (a picture that took longer than the wait
        // below) is collected here, before the input: an encoder that takes one picture at a time asks
        // for the next input only after its output was taken, and nothing else would take it.
        for (int e = 0; async_ && e != 1;) {
            e = events_->take_have_or_need(deadline);
            if (e == 0) {
                logf("mf: the encoder asked for no input within 500 ms%s", events_->failed() ? " (it failed)" : "");
                return false;
            }
            if (e == 2 && pull(outs) < 0) return false;
        }
        uint64_t t_submit = now_us();
        HRESULT hr = mft_->ProcessInput(0, s, 0);
        if (hr == MF_E_NOTACCEPTING && !async_) {            // sync MFT: collect what it has, then retry
            if (!drain(outs)) return false;
            t_submit = now_us();
            hr = mft_->ProcessInput(0, s, 0);
        }
        if (FAILED(hr)) { if (errors_++ < 10) logf("mf: ProcessInput 0x%08lx", (unsigned long)hr); return false; }
        accepted_ = true;
        submits_.push_back({ sample_time, input, t_submit });
        // A session never reads the list, so an encoder that swallows pictures must not make it grow
        // without end. --synthetic stops its run at 256 waiting pictures, long before this.
        while (submits_.size() > 1024) submits_.pop_front();
        if (!async_) return drain(outs);
        // Low-latency mode hands out one picture per input. An encoder that holds one back would
        // stall every picture here, so after the first such wait the picture is collected later.
        size_t before = outs.size();
        bool first = !lagging_;
        while (events_->take_have(first ? GetTickCount64() + 250 : 0)) {
            first = false;
            int r = pull(outs);
            if (r < 0) return false;
        }
        if (outs.size() > before) misses_ = 0;
        else if (!lagging_ && ++misses_ >= 3) {
            lagging_ = true;
            logf("mf: %s holds back a picture: one picture of extra latency", name_);
        }
        return !events_->failed();
    }

    // The drain of an MFT: the end-of-stream notice and the drain command, then every output it still
    // holds. An asynchronous MFT says METransformDrainComplete after its last output; a synchronous one
    // answers MF_E_TRANSFORM_NEED_MORE_INPUT. An encoder that says neither leaves the drain unconfirmed.
    bool finish(std::vector<EncodedAU> &outs) override {
        mft_->ProcessMessage(MFT_MESSAGE_NOTIFY_END_OF_STREAM, 0);
        HRESULT hr = mft_->ProcessMessage(MFT_MESSAGE_COMMAND_DRAIN, 0);
        if (FAILED(hr)) { logf("mf: drain command 0x%08lx", (unsigned long)hr); return false; }
        for (int i = 0; i < 4096; i++) {                     // far more outputs than an encoder can hold
            if (async_) {
                int e = events_->take_have_or_drained(GetTickCount64() + 2000);
                if (e == 2) return true;
                if (e == 0) {
                    logf("mf: %s did not end its drain within 2 s%s", name_, events_->failed() ? " (it failed)" : "");
                    return false;
                }
                if (pull(outs) < 0) return false;
            } else {
                bool need_more = false;
                if (pull(outs, &need_more) < 0) return false;
                if (need_more) return true;
            }
        }
        return false;
    }

    void reconfigure(int fps, int bitrate) override {
        if (codec_.p) {
            set_codec(CODECAPI_AVEncCommonMeanBitRate, VT_UI4, (ULONG)bitrate);
            set_codec(CODECAPI_AVEncCommonMaxBitRate, VT_UI4, (ULONG)bitrate);
        }
        period_100ns_ = 10000000LL / fps;
        logf("mf: reconfigure %d fps %d bit/s", fps, bitrate);
    }

private:
    void set_codec(const GUID &g, VARTYPE vt, ULONG v, const char *what = nullptr) {
        VARIANT var;
        VariantInit(&var);
        var.vt = vt;
        if (vt == VT_BOOL) var.boolVal = v ? VARIANT_TRUE : VARIANT_FALSE;
        else var.ulVal = v;
        HRESULT hr = codec_->SetValue(&g, &var);
        if (FAILED(hr) && what) logf("mf: %s refuses %s (0x%08lx)", name_, what, (unsigned long)hr);
    }
    // SPS/PPS of an encoder that keeps them in the media type, not in the stream
    void seed_params(IMFMediaType *t) {
        UINT32 n = 0;
        if (FAILED(t->GetBlobSize(MF_MT_MPEG_SEQUENCE_HEADER, &n)) || !n) return;
        std::vector<uint8_t> b(n), ps;
        if (FAILED(t->GetBlob(MF_MT_MPEG_SEQUENCE_HEADER, b.data(), n, nullptr))) return;
        static const uint8_t sc[] = { 0, 0, 0, 1 };
        for (auto &x : split_nals(b.data(), b.size())) {
            if (x.type != 7 && x.type != 8) continue;
            ps.insert(ps.end(), sc, sc + 4);
            ps.insert(ps.end(), b.data() + x.off, b.data() + x.off + x.len);
        }
        if (!ps.empty()) params_ = ps;
    }
    bool drain(std::vector<EncodedAU> &outs) {          // sync MFT: everything it has now
        for (int i = 0; i < 8; i++) {
            int r = pull(outs);
            if (r < 0) return false;
            if (r == 0) return true;
        }
        return true;
    }
    // 1 = an access unit appended, 0 = nothing (more input needed), -1 = error. need_more: set when the
    // encoder said that it needs more input (0 is also returned after a change of the output type).
    int pull(std::vector<EncodedAU> &outs, bool *need_more = nullptr) {
        MFT_OUTPUT_STREAM_INFO si = {};
        mft_->GetOutputStreamInfo(0, &si);
        MFT_OUTPUT_DATA_BUFFER ob = {};
        Com<IMFSample> own;
        if (!(si.dwFlags & (MFT_OUTPUT_STREAM_PROVIDES_SAMPLES | MFT_OUTPUT_STREAM_CAN_PROVIDE_SAMPLES))) {
            Com<IMFMediaBuffer> b;
            if (FAILED(MFCreateMemoryBuffer(std::max<DWORD>(si.cbSize, 8u << 20), b.put()))) return -1;
            MFCreateSample(own.put());
            own->AddBuffer(b);
            ob.pSample = own;
        }
        DWORD status = 0;
        HRESULT hr = mft_->ProcessOutput(0, 1, &ob, &status);
        if (ob.pEvents) ob.pEvents->Release();
        IMFSample *got = ob.pSample;
        bool theirs = got && got != own.p;                   // the MFT's own sample: ours to release
        if (hr == MF_E_TRANSFORM_NEED_MORE_INPUT) {
            if (theirs) got->Release();
            if (need_more) *need_more = true;
            return 0;
        }
        if (hr == MF_E_TRANSFORM_STREAM_CHANGE) {
            if (theirs) got->Release();
            Com<IMFMediaType> t;
            if (SUCCEEDED(mft_->GetOutputAvailableType(0, 0, t.put())) && SUCCEEDED(mft_->SetOutputType(0, t, 0)))
                seed_params(t);
            return 0;
        }
        if (FAILED(hr) || !got) {
            if (theirs) got->Release();
            if (errors_++ < 10) logf("mf: ProcessOutput 0x%08lx", (unsigned long)hr);
            return -1;
        }
        uint64_t t_ready = now_us();
        Com<IMFMediaBuffer> cb;
        int r = -1;
        if (SUCCEEDED(got->ConvertToContiguousBuffer(cb.put()))) {
            BYTE *p = nullptr;
            DWORD len = 0;
            if (SUCCEEDED(cb->Lock(&p, nullptr, &len))) {
                EncodedAU au;
                au.t_ready = t_ready;
                pair_submit(got, au);
                r = make_au(p, len, params_, au.data, &au.key, &au.nonref) ? 1 : 0;
                cb->Unlock();
                if (r == 1) outs.push_back(std::move(au));
            }
        }
        if (theirs) got->Release();
        return r;
    }
    // The input an output sample came from: the waiting input with exactly the sample's time. Only that
    // one leaves the list: an older input may still come out later. A sample without a time, or with a
    // time that no waiting input has, leaves the access unit's input unknown; nothing is guessed.
    void pair_submit(IMFSample *got, EncodedAU &au) {
        LONGLONG st = 0;
        if (FAILED(got->GetSampleTime(&st))) return;
        for (size_t at = 0; at < submits_.size(); at++) {
            if (submits_[at].sample_time != st) continue;
            au.input = submits_[at].input;
            au.t_submit = submits_[at].t_submit;
            submits_.erase(submits_.begin() + (std::ptrdiff_t)at);
            return;
        }
    }
    struct Submit { LONGLONG sample_time; int64_t input; uint64_t t_submit; };
    std::deque<Submit> submits_;
    int64_t inputs_ = 0;                 // encode() calls so far (EncodedAU::input)
    Com<IMFTransform> mft_;
    Com<IMFDXGIDeviceManager> mgr_;
    Com<ICodecAPI> codec_;
    MfEvents *events_ = nullptr;
    char name_[128] = "?";
    bool started_ = false, async_ = false, lagging_ = false;
    int misses_ = 0;
    int64_t frame_ = 0, period_100ns_ = 100000;
    uint32_t errors_ = 0;
};

// ------------------------------------------------------------------------------------ compositing
static const char *kShaders = R"(
Texture2D src : register(t0);
SamplerState smp : register(s0);
cbuffer Desk : register(b0) {
    float2 origin;    // top-left of the window in desktop pixels
    float2 desk;      // desktop size
    float2 outsz;     // target size
    float shear;      // pixels of horizontal shift from the middle row to the bottom row
    float pad;
};
cbuffer Quad : register(b1) { float4 rect; };   // x0 y0 x1 y1 in clip space
SamplerState lin : register(s1);
cbuffer Csc : register(b2) {
    float2 srcsz;     // size of the BGRA picture
    float2 coff;      // the display draws a colour sample this far left (x) and up (y) of its place, in pixels
    float2 knee;      // --red-knee K,C: Cr above K is pressed into K..C, so Cr 0.5 (pure red) goes out as C; K = 0.5: off
    float2 bknee;     // --blue-knee K,C: the same for Cb (pure blue: Cb 0.5); K = 0.5: off
};
struct V { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
V vs_full(uint id : SV_VertexID) {
    V o; float2 p = float2((id << 1) & 2, id & 2);
    o.pos = float4(p * float2(2, -2) + float2(-1, 1), 0, 1); o.uv = p; return o;
}
float4 ps_window(V i) : SV_Target {
    float2 px = floor(i.uv * outsz);
    px.x += round(shear * 2.0 * (px.y / outsz.y - 0.5));
    float2 s = origin + px;
    if (s.x < 0 || s.y < 0 || s.x >= desk.x || s.y >= desk.y) return float4(0, 0, 0, 1);
    return src.Load(int3(s, 0));
}
V vs_quad(uint id : SV_VertexID) {
    V o; float2 p = float2(id & 1, id >> 1);
    o.pos = float4(lerp(rect.x, rect.z, p.x), lerp(rect.y, rect.w, p.y), 0, 1); o.uv = p; return o;
}
float4 ps_quad(V i) : SV_Target { return src.Sample(smp, i.uv); }
// BGRA -> NV12, BT.709, limited range (the values stay gamma-encoded, as in every video chain)
float ps_luma(V i) : SV_Target {
    float3 c = src.Load(int3(i.pos.xy, 0)).rgb;
    return (16.0 + 219.0 * dot(c, float3(0.2126, 0.7152, 0.0722))) / 255.0;
}
// Pixel n covers [n, n+1). H.264 puts colour sample (cx, cy) at x = 2cx + 0.5, y = 2cy + 1 (on the left pixel,
// between the two rows); a display that shifts it shows it coff further left and up. The sample gets the
// picture's colour around that point: a 2 x 2 pixel footprint, as four bilinear taps.
float2 ps_chroma(V i) : SV_Target {
    float2 m = float2(2.0 * floor(i.pos.x) + 0.5, 2.0 * floor(i.pos.y) + 1.0) - coff;
    float3 c = 0.25 * (src.SampleLevel(lin, (m + float2(-0.5, -0.5)) / srcsz, 0).rgb
                     + src.SampleLevel(lin, (m + float2(0.5, -0.5)) / srcsz, 0).rgb
                     + src.SampleLevel(lin, (m + float2(-0.5, 0.5)) / srcsz, 0).rgb
                     + src.SampleLevel(lin, (m + float2(0.5, 0.5)) / srcsz, 0).rgb);
    float y = dot(c, float3(0.2126, 0.7152, 0.0722));
    float2 cbcr = float2((c.b - y) / 1.8556, (c.r - y) / 1.5748);
    if (knee.x < 0.5 && cbcr.y > knee.x) cbcr.y = knee.x + (cbcr.y - knee.x) * (knee.y - knee.x) / (0.5 - knee.x);
    if (bknee.x < 0.5 && cbcr.x > bknee.x) cbcr.x = bknee.x + (cbcr.x - bknee.x) * (bknee.y - bknee.x) / (0.5 - bknee.x);
    return (128.0 + 224.0 * cbcr) / 255.0;
}
)";

struct Compositor {
    ID3D11Device *dev = nullptr;
    ID3D11DeviceContext *ctx = nullptr;
    Com<ID3D11VertexShader> vs_full, vs_quad;
    Com<ID3D11PixelShader> ps_window, ps_quad, ps_luma, ps_chroma;
    Com<ID3D11Buffer> cb_desk, cb_quad, cb_csc;
    Com<ID3D11SamplerState> smp, lin;
    struct Planes { ID3D11Texture2D *tex; ID3D11RenderTargetView *y, *uv; };
    std::vector<Planes> planes;                 // the luma and colour views of each NV12 picture
    Com<ID3D11BlendState> blend;
    Com<ID3D11RasterizerState> rs;

    void init(ID3D11Device *d, ID3D11DeviceContext *c) {
        dev = d; ctx = c;
        auto compile = [&](const char *entry, const char *target) {
            Com<ID3DBlob> code, err;
            HRESULT hr = D3DCompile(kShaders, strlen(kShaders), "sgl", nullptr, nullptr, entry, target,
                                    D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, code.put(), err.put());
            if (FAILED(hr)) die(err.p ? (const char *)err->GetBufferPointer() : "shader compile", hr);
            ID3DBlob *b = code.p; code.p = nullptr;
            return b;
        };
        ID3DBlob *b;
        b = compile("vs_full", "vs_4_0"); CHECK(dev->CreateVertexShader(b->GetBufferPointer(), b->GetBufferSize(), nullptr, vs_full.put()), "vs_full"); b->Release();
        b = compile("vs_quad", "vs_4_0"); CHECK(dev->CreateVertexShader(b->GetBufferPointer(), b->GetBufferSize(), nullptr, vs_quad.put()), "vs_quad"); b->Release();
        b = compile("ps_window", "ps_4_0"); CHECK(dev->CreatePixelShader(b->GetBufferPointer(), b->GetBufferSize(), nullptr, ps_window.put()), "ps_window"); b->Release();
        b = compile("ps_quad", "ps_4_0"); CHECK(dev->CreatePixelShader(b->GetBufferPointer(), b->GetBufferSize(), nullptr, ps_quad.put()), "ps_quad"); b->Release();
        b = compile("ps_luma", "ps_4_0"); CHECK(dev->CreatePixelShader(b->GetBufferPointer(), b->GetBufferSize(), nullptr, ps_luma.put()), "ps_luma"); b->Release();
        b = compile("ps_chroma", "ps_4_0"); CHECK(dev->CreatePixelShader(b->GetBufferPointer(), b->GetBufferSize(), nullptr, ps_chroma.put()), "ps_chroma"); b->Release();
        D3D11_BUFFER_DESC bd = { 32, D3D11_USAGE_DEFAULT, D3D11_BIND_CONSTANT_BUFFER, 0, 0, 0 };
        CHECK(dev->CreateBuffer(&bd, nullptr, cb_desk.put()), "cb");
        bd.ByteWidth = 16;
        CHECK(dev->CreateBuffer(&bd, nullptr, cb_quad.put()), "cb");
        bd.ByteWidth = 32;
        CHECK(dev->CreateBuffer(&bd, nullptr, cb_csc.put()), "cb");
        D3D11_SAMPLER_DESC sd = {};
        sd.Filter = D3D11_FILTER_MIN_MAG_MIP_POINT;
        sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
        CHECK(dev->CreateSamplerState(&sd, smp.put()), "sampler");
        sd.Filter = D3D11_FILTER_MIN_MAG_LINEAR_MIP_POINT;
        CHECK(dev->CreateSamplerState(&sd, lin.put()), "sampler");
        D3D11_BLEND_DESC bl = {};
        bl.RenderTarget[0].BlendEnable = TRUE;                   // premultiplied alpha (cursor)
        bl.RenderTarget[0].SrcBlend = D3D11_BLEND_ONE;
        bl.RenderTarget[0].DestBlend = D3D11_BLEND_INV_SRC_ALPHA;
        bl.RenderTarget[0].BlendOp = D3D11_BLEND_OP_ADD;
        bl.RenderTarget[0].SrcBlendAlpha = D3D11_BLEND_ONE;
        bl.RenderTarget[0].DestBlendAlpha = D3D11_BLEND_INV_SRC_ALPHA;
        bl.RenderTarget[0].BlendOpAlpha = D3D11_BLEND_OP_ADD;
        bl.RenderTarget[0].RenderTargetWriteMask = D3D11_COLOR_WRITE_ENABLE_ALL;
        CHECK(dev->CreateBlendState(&bl, blend.put()), "blend");
        D3D11_RASTERIZER_DESC rd = {};
        rd.FillMode = D3D11_FILL_SOLID; rd.CullMode = D3D11_CULL_NONE;
        CHECK(dev->CreateRasterizerState(&rd, rs.put()), "raster");
    }

    void target(ID3D11RenderTargetView *rtv, int w, int h) {
        D3D11_VIEWPORT vp = { 0, 0, (float)w, (float)h, 0, 1 };
        ctx->RSSetViewports(1, &vp);
        ctx->RSSetState(rs);
        ctx->OMSetRenderTargets(1, &rtv, nullptr);
        ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP);
        ctx->IASetInputLayout(nullptr);
    }

    // pan mode: a w x h window of the desktop at (ox, oy), sheared
    void window(ID3D11RenderTargetView *rtv, int w, int h, ID3D11ShaderResourceView *desk, int dw, int dh,
                float ox, float oy, float shear) {
        target(rtv, w, h);
        float c[8] = { ox, oy, (float)dw, (float)dh, (float)w, (float)h, shear, 0 };
        ctx->UpdateSubresource(cb_desk, 0, nullptr, c, 0, 0);
        ctx->OMSetBlendState(nullptr, nullptr, 0xffffffff);
        ctx->VSSetShader(vs_full, nullptr, 0);
        ctx->PSSetShader(ps_window, nullptr, 0);
        ctx->PSSetConstantBuffers(0, 1, &cb_desk.p);
        ctx->PSSetShaderResources(0, 1, &desk);
        ctx->Draw(3, 0);
        ID3D11ShaderResourceView *none = nullptr;
        ctx->PSSetShaderResources(0, 1, &none);
    }

    ~Compositor() { for (auto &pl : planes) { pl.y->Release(); pl.uv->Release(); } }

    // BGRA picture (w x h, the encoder's size) -> the NV12 texture: BT.709 limited range. dx, dy: the display
    // draws the colour that many pixels left and up of the brightness (0, 0 = the 4:2:0 position of H.264).
    // The views of an NV12 picture's two planes, made once per picture. false: this adapter gives none.
    bool views(ID3D11Texture2D *out) {
        for (auto &q : planes) if (q.tex == out) return true;
        Planes q = { out, nullptr, nullptr };
        D3D11_RENDER_TARGET_VIEW_DESC rd = {};
        rd.ViewDimension = D3D11_RTV_DIMENSION_TEXTURE2D;
        rd.Format = DXGI_FORMAT_R8_UNORM;                        // the luma plane of an NV12 texture
        if (FAILED(dev->CreateRenderTargetView(out, &rd, &q.y))) return false;
        rd.Format = DXGI_FORMAT_R8G8_UNORM;                      // its colour plane, half the size
        if (FAILED(dev->CreateRenderTargetView(out, &rd, &q.uv))) { q.y->Release(); return false; }
        planes.push_back(q);
        return true;
    }

    // knee_k, knee_c: --red-knee, bknee_k, bknee_c: --blue-knee, 0 < K < C <= 0.5 (parse_options); K = 0: off
    bool nv12(ID3D11Texture2D *out, ID3D11ShaderResourceView *bgra, int w, int h, float dx, float dy,
              float knee_k, float knee_c, float bknee_k, float bknee_c) {
        if (!views(out)) return false;
        Planes *pl = nullptr;
        for (auto &q : planes) if (q.tex == out) pl = &q;
        bool knee = knee_k > 0, bknee = bknee_k > 0;
        float c[8] = { (float)w, (float)h, dx, dy, knee ? knee_k : 0.5f, knee ? knee_c : 0.5f,
                       bknee ? bknee_k : 0.5f, bknee ? bknee_c : 0.5f };
        ctx->UpdateSubresource(cb_csc, 0, nullptr, c, 0, 0);
        ctx->OMSetBlendState(nullptr, nullptr, 0xffffffff);
        ctx->VSSetShader(vs_full, nullptr, 0);
        ctx->PSSetConstantBuffers(2, 1, &cb_csc.p);
        target(pl->y, w, h);                         // first: the picture may still be the render target of
        ctx->PSSetShaderResources(0, 1, &bgra);      // the cursor draw, and D3D11 does not read what it writes to
        ctx->PSSetSamplers(1, 1, &lin.p);
        ctx->PSSetShader(ps_luma, nullptr, 0);
        ctx->Draw(3, 0);
        target(pl->uv, w / 2, h / 2);
        ctx->PSSetShader(ps_chroma, nullptr, 0);
        ctx->Draw(3, 0);
        ID3D11ShaderResourceView *none = nullptr;
        ID3D11RenderTargetView *no_rt = nullptr;
        ctx->PSSetShaderResources(0, 1, &none);
        ctx->OMSetRenderTargets(1, &no_rt, nullptr);             // the encoder reads the texture next
        return true;
    }

    // cursor (premultiplied BGRA) at (x, y) pixels of a w x h target
    void cursor(ID3D11RenderTargetView *rtv, int w, int h, ID3D11ShaderResourceView *cur, int cw, int ch, float x, float y) {
        target(rtv, w, h);
        float r[4] = { x / w * 2 - 1, 1 - y / h * 2, (x + cw) / w * 2 - 1, 1 - (y + ch) / h * 2 };
        ctx->UpdateSubresource(cb_quad, 0, nullptr, r, 0, 0);
        ctx->OMSetBlendState(blend, nullptr, 0xffffffff);
        ctx->VSSetShader(vs_quad, nullptr, 0);
        ctx->VSSetConstantBuffers(1, 1, &cb_quad.p);
        ctx->PSSetShader(ps_quad, nullptr, 0);
        ctx->PSSetShaderResources(0, 1, &cur);
        ctx->PSSetSamplers(0, 1, &smp.p);
        ctx->Draw(4, 0);
        ID3D11ShaderResourceView *none = nullptr;
        ctx->PSSetShaderResources(0, 1, &none);
    }
};

// ------------------------------------------------------------------------------- video processor
struct Converter {             // BGRA (any size) -> encoder size, letterboxed. BGRA out: the colours stay as they
                               // are (the shader converts). NV12 out: BT.709 limited range (without the shader)
    Com<ID3D11VideoDevice> vdev;
    Com<ID3D11VideoContext> vctx;
    Com<ID3D11VideoProcessorEnumerator> en;
    Com<ID3D11VideoProcessor> vp;
    Com<ID3D11VideoProcessorInputView> in_view;
    std::vector<std::pair<ID3D11Texture2D *, ID3D11VideoProcessorOutputView *>> outs;
    int in_w = 0, in_h = 0, out_w = 0, out_h = 0;
    RECT dst = {};

    void init(ID3D11Device *dev, ID3D11DeviceContext *ctx, ID3D11Texture2D *src, int iw, int ih, int ow, int oh,
              bool nv12_out) {
        CHECK(dev->QueryInterface(IID_PPV_ARGS(vdev.put())), "video device");
        CHECK(ctx->QueryInterface(IID_PPV_ARGS(vctx.put())), "video context");
        in_w = iw; in_h = ih; out_w = ow; out_h = oh;
        D3D11_VIDEO_PROCESSOR_CONTENT_DESC cd = {};
        cd.InputFrameFormat = D3D11_VIDEO_FRAME_FORMAT_PROGRESSIVE;
        cd.InputWidth = (UINT)iw; cd.InputHeight = (UINT)ih;
        cd.OutputWidth = (UINT)ow; cd.OutputHeight = (UINT)oh;
        cd.InputFrameRate = { 60, 1 }; cd.OutputFrameRate = { 60, 1 };
        cd.Usage = D3D11_VIDEO_USAGE_OPTIMAL_SPEED;
        CHECK(vdev->CreateVideoProcessorEnumerator(&cd, en.put()), "video processor enumerator");
        UINT f = 0;
        DXGI_FORMAT out_fmt = nv12_out ? DXGI_FORMAT_NV12 : DXGI_FORMAT_B8G8R8A8_UNORM;
        if (FAILED(en->CheckVideoProcessorFormat(out_fmt, &f)) || !(f & D3D11_VIDEO_PROCESSOR_FORMAT_SUPPORT_OUTPUT))
            die(nv12_out ? "the video processor cannot write NV12 on this adapter"
                         : "the video processor cannot write BGRA on this adapter");
        CHECK(vdev->CreateVideoProcessor(en, 0, vp.put()), "video processor");
        D3D11_VIDEO_PROCESSOR_INPUT_VIEW_DESC ivd = {};
        ivd.ViewDimension = D3D11_VPIV_DIMENSION_TEXTURE2D;
        CHECK(vdev->CreateVideoProcessorInputView(src, en, &ivd, in_view.put()), "video processor input view");
        // letterbox: the source keeps its aspect inside the output (no stretch)
        double s = std::min((double)ow / iw, (double)oh / ih);
        int w = std::min(ow, (int)std::lround(iw * s)) & ~1, h = std::min(oh, (int)std::lround(ih * s)) & ~1;
        dst = { (ow - w) / 2 & ~1, (oh - h) / 2 & ~1, 0, 0 };
        dst.right = dst.left + w; dst.bottom = dst.top + h;
        RECT srect = { 0, 0, iw, ih };
        vctx->VideoProcessorSetStreamSourceRect(vp, 0, TRUE, &srect);
        vctx->VideoProcessorSetStreamDestRect(vp, 0, TRUE, &dst);
        RECT full = { 0, 0, ow, oh };
        vctx->VideoProcessorSetOutputTargetRect(vp, TRUE, &full);
        D3D11_VIDEO_COLOR bg = {};
        if (nv12_out) bg.YCbCr = { 16.f / 255, 128.f / 255, 128.f / 255, 1.f };
        else bg.RGBA = { 0.f, 0.f, 0.f, 1.f };
        vctx->VideoProcessorSetOutputBackgroundColor(vp, nv12_out ? TRUE : FALSE, &bg);
        vctx->VideoProcessorSetStreamAutoProcessingMode(vp, 0, FALSE);
        vctx->VideoProcessorSetStreamFrameFormat(vp, 0, D3D11_VIDEO_FRAME_FORMAT_PROGRESSIVE);
        Com<ID3D11VideoContext1> v1;
        if (SUCCEEDED(vctx->QueryInterface(IID_PPV_ARGS(v1.put())))) {
            v1->VideoProcessorSetStreamColorSpace1(vp, 0, DXGI_COLOR_SPACE_RGB_FULL_G22_NONE_P709);
            v1->VideoProcessorSetOutputColorSpace1(vp, nv12_out ? DXGI_COLOR_SPACE_YCBCR_STUDIO_G22_LEFT_P709
                                                                : DXGI_COLOR_SPACE_RGB_FULL_G22_NONE_P709);
        } else {
            D3D11_VIDEO_PROCESSOR_COLOR_SPACE in_cs = {}, out_cs = {};
            in_cs.RGB_Range = 0;                                 // 0-255 in
            out_cs.RGB_Range = 0;                                // and out, when the output is BGRA
            if (nv12_out) {
                out_cs.YCbCr_Matrix = 1;                         // BT.709
                out_cs.Nominal_Range = D3D11_VIDEO_PROCESSOR_NOMINAL_RANGE_16_235;
            }
            vctx->VideoProcessorSetStreamColorSpace(vp, 0, &in_cs);
            vctx->VideoProcessorSetOutputColorSpace(vp, &out_cs);
        }
    }
    ~Converter() { for (auto &o : outs) o.second->Release(); }

    bool convert(ID3D11Texture2D *to) {
        ID3D11VideoProcessorOutputView *ov = nullptr;
        for (auto &o : outs) if (o.first == to) ov = o.second;
        if (!ov) {
            D3D11_VIDEO_PROCESSOR_OUTPUT_VIEW_DESC od = {};
            od.ViewDimension = D3D11_VPOV_DIMENSION_TEXTURE2D;
            if (FAILED(vdev->CreateVideoProcessorOutputView(to, en, &od, &ov))) return false;
            outs.push_back({ to, ov });
        }
        D3D11_VIDEO_PROCESSOR_STREAM st = {};
        st.Enable = TRUE;
        st.pInputSurface = in_view;
        return SUCCEEDED(vctx->VideoProcessorBlt(vp, ov, 0, 1, &st));
    }
};

// ------------------------------------------------------------------------------------------ cursor
struct Cursor {
    bool visible = false;
    int x = 0, y = 0;                      // desktop pixels (top-left of the shape)
    int w = 0, h = 0;
    Com<ID3D11Texture2D> tex;
    Com<ID3D11ShaderResourceView> srv;

    // DXGI pointer shape -> premultiplied BGRA texture. XOR pixels (masked / monochrome "invert") have
    // no blend equivalent here: drawn as black with a white ring would need two passes, so they are
    // drawn black, which reads on light and is a thin outline on dark backgrounds.
    void set_shape(ID3D11Device *dev, const DXGI_OUTDUPL_POINTER_SHAPE_INFO &si, const std::vector<uint8_t> &buf) {
        int sw = (int)si.Width, sh = (int)si.Height;
        if (si.Type == DXGI_OUTDUPL_POINTER_SHAPE_TYPE_MONOCHROME) sh /= 2;
        if (sw <= 0 || sh <= 0) return;
        size_t row = si.Type == DXGI_OUTDUPL_POINTER_SHAPE_TYPE_MONOCHROME ? ((size_t)sw + 7) / 8 : (size_t)sw * 4;
        if (si.Pitch < row || (size_t)si.Pitch * si.Height > buf.size()) return;   // not what DXGI filled
        std::vector<uint32_t> px((size_t)sw * sh, 0);
        for (int yy = 0; yy < sh; yy++) {
            for (int xx = 0; xx < sw; xx++) {
                uint32_t out = 0;
                if (si.Type == DXGI_OUTDUPL_POINTER_SHAPE_TYPE_COLOR) {
                    uint32_t c = *(const uint32_t *)&buf[(size_t)yy * si.Pitch + xx * 4];
                    uint32_t a = c >> 24;
                    uint32_t r = ((c >> 16) & 0xff) * a / 255, g = ((c >> 8) & 0xff) * a / 255, b = (c & 0xff) * a / 255;
                    out = (a << 24) | (r << 16) | (g << 8) | b;
                } else if (si.Type == DXGI_OUTDUPL_POINTER_SHAPE_TYPE_MASKED_COLOR) {
                    uint32_t c = *(const uint32_t *)&buf[(size_t)yy * si.Pitch + xx * 4];
                    if ((c >> 24) == 0) out = 0xff000000u | (c & 0xffffff);          // replace
                    else if (c & 0xffffff) out = 0xff000000u;                         // XOR: approximated
                } else {                                                              // monochrome
                    uint8_t andm = buf[(size_t)yy * si.Pitch + xx / 8] & (0x80 >> (xx % 8));
                    uint8_t xorm = buf[(size_t)(yy + sh) * si.Pitch + xx / 8] & (0x80 >> (xx % 8));
                    if (!andm) out = xorm ? 0xffffffffu : 0xff000000u;
                    else if (xorm) out = 0xff000000u;                                 // invert: black
                }
                px[(size_t)yy * sw + xx] = out;
            }
        }
        D3D11_TEXTURE2D_DESC td = {};
        td.Width = (UINT)sw; td.Height = (UINT)sh; td.MipLevels = 1; td.ArraySize = 1;
        td.Format = DXGI_FORMAT_B8G8R8A8_UNORM; td.SampleDesc.Count = 1;
        td.Usage = D3D11_USAGE_IMMUTABLE; td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        D3D11_SUBRESOURCE_DATA sd = { px.data(), (UINT)sw * 4, 0 };
        tex.reset(); srv.reset();
        if (FAILED(dev->CreateTexture2D(&td, &sd, tex.put()))) return;
        dev->CreateShaderResourceView(tex, nullptr, srv.put());
        w = sw; h = sh;
    }
};

// ---------------------------------------------------------------------------------- stdin control
struct Control {
    std::mutex mu;
    std::deque<std::string> lines;
    std::atomic<bool> eof{ false };
    HANDLE wake = nullptr;
    void start() {
        wake = CreateEventW(nullptr, FALSE, FALSE, nullptr);
        std::thread([this] {
            char line[512];
            while (fgets(line, sizeof(line), stdin)) {
                size_t n = strlen(line);
                while (n && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = 0;
                { std::lock_guard<std::mutex> lk(mu); lines.push_back(line); }
                SetEvent(wake);
            }
            eof = true;
            SetEvent(wake);
        }).detach();
    }
    bool pop(std::string &out) {
        std::lock_guard<std::mutex> lk(mu);
        if (lines.empty()) return false;
        out = lines.front(); lines.pop_front();
        return true;
    }
};

// -------------------------------------------------------------------------------------------- main
static std::atomic<bool> g_stop{ false };
static BOOL WINAPI on_ctrl(DWORD) { g_stop = true; return TRUE; }

struct Pan {                      // head-tracked crop window (pan mode), like the Linux PanController
    bool have_pose = false, have_centre = false;
    double cy = 0, cp = 0;        // centre pose
    double yaw = 0, pitch = 0;    // newest pose
    double rate_yaw = 0;          // deg/s, smoothed (pre-shear)
    uint64_t t_pose = 0;
    uint64_t seq = 0, sent = 0;   // pose changes received / the one the newest picture was made for
};

// One place opens the encoder for the session and for --synthetic: NVENC first, then Media Foundation.
// fps: the rate the rate control counts with (the screen's refresh rate when that is lower, see main)
static std::unique_ptr<Encoder> open_encoder(const Options &o, ID3D11Device *dev, IDXGIAdapter1 *adapter, int w, int h,
                                             int fps) {
    std::unique_ptr<Encoder> enc;
    if (o.encoder == "auto" || o.encoder == "nvenc") {
#if SGL_NVENC
        auto e = std::make_unique<NvencEncoder>();
        if (e->open(dev, w, h, fps, o.bitrate, o.vbv_frames, o.key_bytes)) enc = std::move(e);
#else
        logf("nvenc: not in this build (build.ps1 without -Headers)");
#endif
    }
    if (!enc && (o.encoder == "auto" || o.encoder == "mf")) {
        auto e = std::make_unique<MfEncoder>();
        if (e->open(dev, adapter, w, h, fps, o.bitrate, o.vbv_frames)) enc = std::move(e);
    }
    return enc;
}

// ------------------------------------------------------------------------------- synthetic input
// The "moving" workload of macos-native/vtbench.swift, written out again here: the same texture (seeded
// value noise and a grid), pan, moving rectangle and slot marker, as NV12 in BT.709 limited range. One
// check can then read both helpers' output (macos-native/bench-vt.py verify_markers, and
// windows-native/synth_check.py). Changing a number here breaks that match.
namespace synth {
const int W = 1920, H = 1080, MARGIN_X = 512, MARGIN_Y = 288, TW = W + MARGIN_X, TH = H + MARGIN_Y;
// Marker: 40 blocks of 32x32 luma at (0,16): 4 sync bits 1010, the slot as 32 bits (MSB first), 0101.
const int MARK_X = 0, MARK_Y = 16, MARK_B = 32, MARK_N = 40;

static uint8_t clamp8(double v, double lo, double hi) { return (uint8_t)std::max(lo, std::min(hi, v)); }

struct Texture {
    std::vector<uint8_t> y, uv;          // TW x TH luma; TW bytes per chroma row (TW / 2 CbCr pairs)
    void make() {
        y.assign((size_t)TW * TH, 0);
        uv.assign((size_t)TW * (TH / 2), 128);
        uint64_t state = 0x5EED10E000010000ull;
        auto rnd = [&state]() -> double {                    // xorshift64*
            state ^= state >> 12; state ^= state << 25; state ^= state >> 27;
            return (double)((state * 2685821657736338717ull) >> 11) / 9007199254740992.0;
        };
        static const struct { int cell; double amp; } octaves[] = { { 160, 0.50 }, { 40, 0.30 }, { 10, 0.20 } };
        std::vector<double> acc((size_t)TW * TH, 0.0);
        for (const auto &oc : octaves) {
            const int cell = oc.cell, gw = TW / cell + 2, gh = TH / cell + 2;
            std::vector<double> g((size_t)gw * gh);
            for (double &v : g) v = rnd();
            for (int py = 0; py < TH; py++) {
                const int gy = py / cell;
                const double fy = (double)(py % cell) / (double)cell, sy = fy * fy * (3 - 2 * fy);
                for (int px = 0; px < TW; px++) {
                    const int gx = px / cell;
                    const double fx = (double)(px % cell) / (double)cell, sx = fx * fx * (3 - 2 * fx);
                    const double a = g[(size_t)gy * gw + gx], b = g[(size_t)gy * gw + gx + 1];
                    const double c = g[(size_t)(gy + 1) * gw + gx], d = g[(size_t)(gy + 1) * gw + gx + 1];
                    acc[(size_t)py * TW + px] += oc.amp * ((a + (b - a) * sx) * (1 - sy) + (c + (d - c) * sx) * sy);
                }
            }
        }
        for (int py = 0; py < TH; py++) {
            for (int px = 0; px < TW; px++) {
                double v = 24.0 + 200.0 * acc[(size_t)py * TW + px];
                if (px % 96 < 2 || py % 96 < 2) v = 230;     // hard edges, like a user interface
                y[(size_t)py * TW + px] = clamp8(v, 16, 235);
            }
        }
        for (int py = 0; py < TH / 2; py++) {
            for (int px = 0; px < TW / 2; px++) {
                const double cb = 128.0 + 40.0 * sin((double)px / 97.0) * cos((double)py / 61.0);
                const double cr = 128.0 + 40.0 * cos((double)px / 53.0 + (double)py / 113.0);
                uv[(size_t)py * TW + 2 * px] = clamp8(cb, 16, 240);
                uv[(size_t)py * TW + 2 * px + 1] = clamp8(cr, 16, 240);
            }
        }
    }
};

// Picture `slot` into an NV12 buffer: luma rows of `ys` bytes at `yb`, chroma rows of `cs` bytes at `cb`.
static void picture(const Texture &t, uint64_t slot, uint8_t *yb, size_t ys, uint8_t *cb, size_t cs) {
    // pan: 8 px a picture across, 2 px down (even, so the chroma stays aligned)
    const int ox = (int)((slot * 8) % (uint64_t)MARGIN_X), oy = (int)((slot * 2) % (uint64_t)MARGIN_Y);
    for (int row = 0; row < H; row++)
        memcpy(yb + (size_t)row * ys, t.y.data() + (size_t)(row + oy) * TW + ox, (size_t)W);
    for (int row = 0; row < H / 2; row++)
        memcpy(cb + (size_t)row * cs, t.uv.data() + (size_t)(row + oy / 2) * TW + ox, (size_t)W);
    // a solid rectangle that moves: high-contrast motion
    const int rx = (int)((slot * 13) % (uint64_t)(W - 240));
    const int ry = 200 + (int)(300 * (1 + sin((double)slot / 23.0)) / 2);
    for (int row = ry; row < ry + 200; row++) memset(yb + (size_t)row * ys + rx, 235, 240);
    for (int row = ry / 2; row < (ry + 200) / 2; row++) {
        uint8_t *r = cb + (size_t)row * cs + rx;
        for (int x = 0; x < 240; x += 2) { r[x] = 90; r[x + 1] = 200; }
    }
    // the slot marker
    const uint32_t index = (uint32_t)slot;
    for (int k = 0; k < MARK_N; k++) {
        bool bit;
        if (k < 4) bit = (k % 2) == 0;                       // 1010
        else if (k < 36) bit = ((index >> (35 - k)) & 1u) != 0;
        else bit = (k % 2) == 1;                             // 0101
        for (int row = MARK_Y; row < MARK_Y + MARK_B; row++)
            memset(yb + (size_t)row * ys + MARK_X + k * MARK_B, bit ? 235 : 16, (size_t)MARK_B);
        for (int row = MARK_Y / 2; row < (MARK_Y + MARK_B) / 2; row++)
            memset(cb + (size_t)row * cs + MARK_X + k * MARK_B, 128, (size_t)MARK_B);
    }
}
}  // namespace synth

struct Sha256 {                          // of the access units, for the trace summary (Windows CNG)
    BCRYPT_ALG_HANDLE alg = nullptr;
    BCRYPT_HASH_HANDLE hash = nullptr;
    bool ok = false;
    Sha256() {
        ok = BCRYPT_SUCCESS(BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0))
             && BCRYPT_SUCCESS(BCryptCreateHash(alg, &hash, nullptr, 0, nullptr, 0, 0));
    }
    Sha256(const Sha256 &) = delete;
    Sha256 &operator=(const Sha256 &) = delete;
    ~Sha256() {
        if (hash) BCryptDestroyHash(hash);
        if (alg) BCryptCloseAlgorithmProvider(alg, 0);
    }
    void update(const uint8_t *p, size_t n) {
        if (ok && n) ok = BCRYPT_SUCCESS(BCryptHashData(hash, (PUCHAR)p, (ULONG)n, 0));
    }
    std::string hex() {                  // once, at the end; "" when the hash is not available
        uint8_t d[32];
        if (!ok || !BCRYPT_SUCCESS(BCryptFinishHash(hash, d, sizeof(d), 0))) return "";
        char out[65];
        for (int i = 0; i < 32; i++) snprintf(out + 2 * i, 3, "%02x", d[i]);
        return out;
    }
};

static std::string json_text(const char *s) {              // the inside of a JSON string
    std::string out;
    for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
        if (*p == '"' || *p == '\\') { out += '\\'; out += (char)*p; }
        else if (*p < 0x20) { char b[8]; snprintf(b, sizeof(b), "\\u%04x", *p); out += b; }
        else out += (char)*p;
    }
    return out;
}

// Waits for a QPC time. Sleep() can oversleep by more than a slot when Windows does not honour this
// process's 1 ms timer period (a console program in the background), so a high-resolution timer is
// used where there is one (Windows 10 1803 and later); the last part is spun.
#ifndef CREATE_WAITABLE_TIMER_HIGH_RESOLUTION
#define CREATE_WAITABLE_TIMER_HIGH_RESOLUTION 0x00000002
#endif
struct SlotClock {
    HANDLE timer = CreateWaitableTimerExW(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
    SlotClock() = default;
    SlotClock(const SlotClock &) = delete;
    SlotClock &operator=(const SlotClock &) = delete;
    ~SlotClock() { if (timer) CloseHandle(timer); }
    void wait_until(uint64_t t_us) const {
        for (;;) {
            uint64_t now = now_us();
            if (now >= t_us || g_stop) return;
            uint64_t left = t_us - now;
            if (left <= 1200) { YieldProcessor(); continue; }
            LARGE_INTEGER rel;
            rel.QuadPart = -(LONGLONG)(left - 700) * 10;     // relative, in 100 ns
            if (timer && SetWaitableTimer(timer, &rel, 0, nullptr, nullptr, FALSE)) WaitForSingleObject(timer, 200);
            else Sleep((DWORD)((left - 700) / 1000));
        }
    }
};

// --synthetic: generated pictures on a fixed clock -> encoder -> SGLF records, and a trace line per slot.
// Slot k is due at start + k / fps. Its picture is made ready before that time and given to the encoder
// at it; a slot whose time has passed before that (the next slot is already due) is a miss: counted, not
// encoded. The record's time is the picture's submit time. At the end of the input the encoder is drained
// (Encoder::finish); only a confirmed drain says of a picture that it never came out.
static int run_synthetic(const Options &o, ID3D11Device *dev, ID3D11DeviceContext *ctx, IDXGIAdapter1 *adapter,
                         const char *aname) {
    std::unique_ptr<Encoder> enc = open_encoder(o, dev, adapter, synth::W, synth::H, o.fps);
    if (!enc) die("no hardware H.264 encoder on this adapter");
    int ref_every = o.ref_every;
    if (ref_every > 1 && !enc->supports_nonref()) {
        logf("%s cannot make non-reference pictures: --ref-every %d ignored", enc->name(), ref_every);
        ref_every = 1;
    }
    const bool nvenc = strcmp(enc->name(), "nvenc") == 0;

    synth::Texture tex;
    tex.make();
    D3D11_TEXTURE2D_DESC td = {};
    td.Width = (UINT)synth::W; td.Height = (UINT)synth::H; td.MipLevels = 1; td.ArraySize = 1;
    td.Format = DXGI_FORMAT_NV12; td.SampleDesc.Count = 1;
    td.Usage = D3D11_USAGE_STAGING; td.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    Com<ID3D11Texture2D> stage;                              // written on the CPU, copied to the encoder's input
    CHECK(dev->CreateTexture2D(&td, nullptr, stage.put()), "synthetic staging texture");
    td.Usage = D3D11_USAGE_DEFAULT; td.CPUAccessFlags = 0; td.BindFlags = D3D11_BIND_RENDER_TARGET;
    Com<ID3D11Texture2D> pic[2];                             // as the session: two inputs in turn
    for (auto &t : pic) CHECK(dev->CreateTexture2D(&td, nullptr, t.put()), "synthetic picture texture");

    const uint64_t total = o.frames ? (uint64_t)o.frames : o.seconds > 0 ? (uint64_t)ceil(o.seconds * o.fps) : 0;
    const uint64_t warmup = (uint64_t)o.warmup_slots;
    FILE *trace = nullptr;
    if (!o.trace.empty()) {
        trace = fopen(o.trace.c_str(), "wb");
        if (!trace) die("cannot write the --trace file");
        char planned[32] = "null";                           // no planned end: the run goes on until Ctrl+C
        if (total) snprintf(planned, sizeof(planned), "%llu", (unsigned long long)total);
        fprintf(trace, "{\"sgl_synthetic_trace\":2,\"helper\":\"sgl-capture-win\",\"workload\":\"moving\","
                       "\"width\":%d,\"height\":%d,\"fps\":%d,\"bitrate\":%d,\"keyint\":%d,\"ref_every\":%d,"
                       "\"vbv_frames\":%d,\"warmup_slots\":%llu,\"scheduled_slots\":%s,"
                       "\"encoder\":\"%s\",\"adapter\":\"%s\","
                       "\"clock\":\"QueryPerformanceCounter, microseconds\",\"submit\":\"%s\",\"ready\":\"%s\","
                       "\"drain\":\"%s\"}\n",
                synth::W, synth::H, o.fps, o.bitrate, o.keyint, ref_every, o.vbv_frames,
                (unsigned long long)warmup, planned, json_text(enc->name()).c_str(), json_text(aname).c_str(),
                nvenc ? "right before nvEncEncodePicture" : "right before the ProcessInput call that was accepted",
                nvenc ? "nvEncLockBitstream returned" : "ProcessOutput returned the sample",
                nvenc ? "NV_ENC_PIC_FLAG_EOS was taken; synchronous encoding, so every access unit was locked in "
                        "its own encode call"
                      : "MFT_MESSAGE_COMMAND_DRAIN, then every output until METransformDrainComplete (a "
                        "synchronous MFT: until MF_E_TRANSFORM_NEED_MORE_INPUT)");
    }
    logf("%s%ssynthetic moving %dx%d on %s, %s, slot clock %d fps, %.1f Mbit/s, keyint %d, ref every %d",
         o.label.c_str(), o.label.empty() ? "" : ": ", synth::W, synth::H, aname, enc->name(), o.fps,
         o.bitrate / 1e6, o.keyint, ref_every);

    // The accepted pictures whose access unit is not written yet, oldest first. One leaves the list with
    // its access unit, or at the end of the run: nothing is decided about it before that. The run stops
    // when more than WAIT_BOUND of them wait, so a run of any length uses the same memory.
    struct Waiting { int64_t input; uint64_t slot, due, t_call; };
    std::deque<Waiting> waiting;
    const size_t WAIT_BOUND = 256;
    std::vector<EncodedAU> outs;
    const size_t HIST_STEPS = 100000;                        // submit -> ready in 10 us steps; the last: 1 s and more
    std::vector<uint32_t> hist(HIST_STEPS + 1, 0);           // of the measured slots (those after the warm-up)
    uint64_t hist_n = 0, lat_max_us = 0, measured_bytes = 0;
    Sha256 sha;
    uint64_t scheduled = 0, submitted = 0, encoded = 0, unpaired = 0, missed = 0, failed = 0, bytes = 0;
    uint64_t since_idr = 0, au_index = 0;
    int64_t calls = 0;                                       // encode() calls: the encoder counts them the same way
    bool want_idr = true, write_failed = false, sps_checked = false, bound_hit = false;
    int fails = 0, nv_i = 0;

    // Writes the access units the encoder handed out, each with its trace line. An access unit belongs to
    // the waiting picture that the encoder named (EncodedAU::input). One that it could not name is
    // written too, without a slot: nothing is guessed. false = the reader closed the pipe.
    auto write_units = [&](std::vector<EncodedAU> &units, bool during_drain) -> bool {
        for (auto &a : units) {
            size_t at = 0;
            while (at < waiting.size() && waiting[at].input != a.input) at++;
            const bool paired = at < waiting.size();
            const uint8_t flags = (uint8_t)((a.key ? 1 : 0) | (a.nonref ? 2 : 0));
            // the record's time: the picture's submit time; of an access unit without a slot, its ready time
            if (!write_record("SGLF", flags, paired ? a.t_submit : a.t_ready, a.data.data(), (uint32_t)a.data.size()))
                return false;
            sha.update(a.data.data(), a.data.size());
            bytes += a.data.size();
            const uint64_t index = au_index++;               // counted after the whole record is written
            if (!paired) {
                unpaired++;
                if (trace) fprintf(trace, "{\"slot\":null,\"au_index\":%llu,\"ready_us\":%llu,\"bytes\":%llu,"
                                          "\"idr\":%s,\"nonref\":%s,\"during_drain\":%s}\n",
                                   (unsigned long long)index, (unsigned long long)a.t_ready,
                                   (unsigned long long)a.data.size(), a.key ? "true" : "false",
                                   a.nonref ? "true" : "false", during_drain ? "true" : "false");
                continue;
            }
            const Waiting w = waiting[at];
            waiting.erase(waiting.begin() + (std::ptrdiff_t)at);
            encoded++;
            if (w.slot >= warmup) {
                const uint64_t lat = a.t_ready > a.t_submit ? a.t_ready - a.t_submit : 0;
                hist[(size_t)std::min<uint64_t>(lat / 10, HIST_STEPS)]++;
                hist_n++;
                lat_max_us = std::max(lat_max_us, lat);
                measured_bytes += a.data.size();
            }
            if (trace) fprintf(trace, "{\"slot\":%llu,\"scheduled_us\":%llu,\"accepted\":true,\"au_index\":%llu,"
                                      "\"submit_us\":%llu,\"ready_us\":%llu,\"bytes\":%llu,\"idr\":%s,\"nonref\":%s,"
                                      "\"during_drain\":%s}\n",
                               (unsigned long long)w.slot, (unsigned long long)w.due, (unsigned long long)index,
                               (unsigned long long)a.t_submit, (unsigned long long)a.t_ready,
                               (unsigned long long)a.data.size(), a.key ? "true" : "false",
                               a.nonref ? "true" : "false", during_drain ? "true" : "false");
        }
        return true;
    };
    SlotClock clock;
    const uint64_t t0 = now_us() + 50000;                    // slot 0: the first picture is ready by then
    auto due_at = [&](uint64_t k) { return t0 + (uint64_t)llround((double)k * 1e6 / (double)o.fps); };

    for (uint64_t slot = 0; !g_stop && !write_failed && (!total || slot < total); slot++) {
        // The miss rule of vtbench.swift: a slot is missed when the next one is already due. A slot that
        // is that late before its picture is made gets none, so an overloaded run catches up.
        const uint64_t due = due_at(slot), next_due = due_at(slot + 1);
        bool miss = now_us() >= next_due;
        ID3D11Texture2D *target = pic[nv_i];
        if (!miss) {
            // ---- the picture, ready before its time
            D3D11_MAPPED_SUBRESOURCE m = {};
            CHECK(ctx->Map(stage, 0, D3D11_MAP_WRITE, 0, &m), "map the synthetic staging texture");
            uint8_t *yb = (uint8_t *)m.pData;                // NV12: the chroma rows follow the luma rows
            synth::picture(tex, slot, yb, m.RowPitch, yb + (size_t)m.RowPitch * synth::H, m.RowPitch);
            ctx->Unmap(stage, 0);
            nv_i ^= 1;
            ctx->CopyResource(target, stage);
            // ---- its time
            clock.wait_until(due);
            if (g_stop) break;
            miss = now_us() >= next_due;
        }
        scheduled++;
        if (miss) {
            missed++;
            if (trace) fprintf(trace, "{\"slot\":%llu,\"scheduled_us\":%llu,\"accepted\":false,\"missed\":true}\n",
                               (unsigned long long)slot, (unsigned long long)due);
            continue;
        }
        // ---- encode
        bool idr = want_idr || (o.keyint > 0 && since_idr >= (uint64_t)o.keyint);
        bool ref = idr || ref_every <= 1 || (since_idr % (uint64_t)ref_every) == 0;
        const int64_t input = calls++;
        const uint64_t t_call = now_us();
        outs.clear();
        const bool ok = enc->encode(target, idr, ref, outs);
        if (enc->accepted()) {                               // the encoder has the picture, whatever comes of it
            submitted++;
            waiting.push_back({ input, slot, due, t_call });
        } else {
            failed++;
            if (trace) fprintf(trace, "{\"slot\":%llu,\"scheduled_us\":%llu,\"accepted\":false,\"failed\":true}\n",
                               (unsigned long long)slot, (unsigned long long)due);
        }
        // Also after a failed call: what the encoder handed out is in the stream and in the trace. (A
        // session drops the access units of a failed call; here every one must be accounted for.)
        if (!write_units(outs, false)) { write_failed = true; break; }
        if (waiting.size() > WAIT_BOUND) {
            bound_hit = true;
            logf("more than %d pictures that %s accepted wait for their access unit: the run ends here",
                 (int)WAIT_BOUND, enc->name());
            break;
        }
        if (!ok) {
            if (g_stop) break;
            logf("%s produced no picture for slot %llu: the next one is an IDR", enc->name(), (unsigned long long)slot);
            want_idr = true;
            if (++fails > 50) die("the encoder keeps failing");
            continue;
        }
        fails = 0;
        if (idr) { since_idr = 1; want_idr = false; } else since_idr++;
        if (!sps_checked && !enc->params().empty()) {        // the session's rule for --ref-every above 2
            sps_checked = true;
            SpsInfo si = parse_sps(enc->params());
            if (ref_every > 2 && (!si.ok || si.poc_type == 2)) {
                logf("--ref-every %d needs pic_order_cnt_type 0 or 1; this stream has %d: using 2", ref_every, si.poc_type);
                ref_every = 2;
            }
        }
    }
    const char *stop_reason = write_failed ? "write_error" : bound_hit ? "waiting_bound"
                              : (total && scheduled >= total) ? "planned_end" : "interrupted";

    // ---- the end of the input: the encoder hands out what it still holds
    bool drain_complete = false;
    if (!write_failed) {
        outs.clear();
        drain_complete = enc->finish(outs);
        if (!write_units(outs, true)) { write_failed = true; drain_complete = false; }
    }
    // A picture that still waits never came out only when the drain is confirmed and every access unit
    // was paired with its picture. Otherwise it stays undecided (pending).
    const bool settled = drain_complete && unpaired == 0;
    const uint64_t no_output = settled ? (uint64_t)waiting.size() : 0;
    const uint64_t pending = settled ? 0 : (uint64_t)waiting.size();
    if (trace) {
        for (const auto &w : waiting)
            fprintf(trace, "{\"slot\":%llu,\"scheduled_us\":%llu,\"accepted\":true,\"encode_call_us\":%llu%s}\n",
                    (unsigned long long)w.slot, (unsigned long long)w.due, (unsigned long long)w.t_call,
                    settled ? ",\"no_output\":true" : "");
        fprintf(trace, "{\"summary\":{\"scheduled\":%llu,\"submitted\":%llu,\"encoded\":%llu,\"missed\":%llu,"
                       "\"failed\":%llu,\"no_output\":%llu,\"pending\":%llu,\"unpaired\":%llu,"
                       "\"drain_complete\":%s,\"stop_reason\":\"%s\",\"stream_bytes\":%llu,\"stream_sha256\":\"%s\"}}\n",
                (unsigned long long)scheduled, (unsigned long long)submitted, (unsigned long long)encoded,
                (unsigned long long)missed, (unsigned long long)failed, (unsigned long long)no_output,
                (unsigned long long)pending, (unsigned long long)unpaired, drain_complete ? "true" : "false",
                stop_reason, (unsigned long long)bytes, sha.hex().c_str());
        if (fclose(trace) != 0) logf("the --trace file may be incomplete");
    }
    auto pct = [&](double q) -> double {                     // ms, from the histogram: to 0.01 ms
        if (!hist_n) return 0.0;
        uint64_t rank = std::min<uint64_t>(hist_n - 1, (uint64_t)(q * (double)hist_n)), seen = 0;
        for (size_t i = 0; i <= HIST_STEPS; i++) {
            seen += hist[i];
            if (seen > rank) return (double)i / 100.0;
        }
        return (double)HIST_STEPS / 100.0;
    };
    const uint64_t measured_slots = scheduled > warmup ? scheduled - warmup : 0;
    fprintf(stderr, "RESULT %s%ssynthetic slots %llu | submitted %llu | encoded %llu | missed %llu | failed %llu | "
                    "no output %llu | pending %llu | unpaired %llu | drain %s | end: %s | after %llu warm-up slots: "
                    "submit->ready p50 %.2f p95 %.2f max %.2f ms | %.2f Mbit/s | encoder %s\n",
            o.label.c_str(), o.label.empty() ? "" : " ", (unsigned long long)scheduled, (unsigned long long)submitted,
            (unsigned long long)encoded, (unsigned long long)missed, (unsigned long long)failed,
            (unsigned long long)no_output, (unsigned long long)pending, (unsigned long long)unpaired,
            drain_complete ? "complete" : "not confirmed", stop_reason, (unsigned long long)warmup,
            pct(0.50), pct(0.95), (double)lat_max_us / 1000.0,
            measured_slots ? (double)measured_bytes * 8.0 * o.fps / (double)measured_slots / 1e6 : 0.0, enc->name());
    fflush(stderr);
    return encoded && !write_failed ? 0 : 1;
}

struct PicMeta {                  // what a picture was made from, for its records
    uint64_t t_cap = 0;
    bool view = false;
    float v[4] = {};              // yaw, pitch, px/deg x, px/deg y
};

int main(int argc, char **argv) {
    Options o;
    if (!parse_options(argc, argv, o)) { usage(); return 2; }
    if (o.check_only) { fprintf(stderr, "options ok\n"); return 0; }
    LARGE_INTEGER f;
    QueryPerformanceFrequency(&f);
    g_qpf = f.QuadPart;
    // records go out with WriteFile on the handle; the CRT stream is set to binary too, in case
    int out_fd = _fileno(stdout);
    if (out_fd >= 0 && _setmode(out_fd, _O_BINARY) == -1) logf("stdout: binary mode not set");
    g_out = GetStdHandle(STD_OUTPUT_HANDLE);
    g_out_null = o.probe;
    SetConsoleCtrlHandler(on_ctrl, TRUE);
    CHECK(CoInitializeEx(nullptr, COINIT_MULTITHREADED), "COM");
    timeBeginPeriod(1);

    // ---- device on the requested adapter, duplication of the requested output
    // --adapter/--output count like IDXGIFactory1::EnumAdapters1 / IDXGIAdapter::EnumOutputs, the
    // numbering ffmpeg's ddagrab uses (eyepiece-pc/autotune.py ddagrab_target).
    Com<IDXGIFactory1> fac;
    CHECK(CreateDXGIFactory1(IID_PPV_ARGS(fac.put())), "DXGI factory");
    Com<IDXGIAdapter1> adapter;
    if (FAILED(fac->EnumAdapters1((UINT)o.adapter, adapter.put()))) die("no such --adapter");
    DXGI_ADAPTER_DESC1 ad = {};
    adapter->GetDesc1(&ad);
    char aname[128] = {};
    WideCharToMultiByte(CP_UTF8, 0, ad.Description, -1, aname, sizeof(aname) - 1, nullptr, nullptr);
    Com<IDXGIOutput> out0;
    Com<IDXGIOutput1> out1;
    if (!o.synthetic) {                    // --synthetic needs no screen
        if (FAILED(adapter->EnumOutputs((UINT)o.output, out0.put()))) die("no such --output on this adapter");
        CHECK(out0->QueryInterface(IID_PPV_ARGS(out1.put())), "IDXGIOutput1");
    }
    // The refresh rate of the captured screen (0 = unknown). The screen cannot give more desktop pictures
    // a second than this; what comes on top are pointer moves between two desktop pictures. Read again after
    // a mode change (the duplication is lost then): a game can change the refresh rate during a stream.
    auto read_screen_hz = [&]() -> int {
        DXGI_OUTPUT_DESC od = {};
        DEVMODEW dm = {};
        dm.dmSize = sizeof(dm);
        if (o.screen_rate && out0.p && SUCCEEDED(out0->GetDesc(&od)) &&
            EnumDisplaySettingsW(od.DeviceName, ENUM_CURRENT_SETTINGS, &dm) &&
            dm.dmDisplayFrequency >= 20 && dm.dmDisplayFrequency <= 1000)
            return (int)dm.dmDisplayFrequency;
        return 0;
    };
    int screen_hz = read_screen_hz();
    // the rate the rate control counts with: a picture gets the bytes of the rate the screen can really give.
    // Not in pan mode: its pictures follow the head, up to --fps on any screen
    auto rc_fps = [&](int want) { return (screen_hz && screen_hz < want && !(o.pan_ppd > 0)) ? screen_hz : want; };

    Com<ID3D11Device> dev;
    Com<ID3D11DeviceContext> ctx;
    D3D_FEATURE_LEVEL fl[] = { D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0 };
    CHECK(D3D11CreateDevice(adapter, D3D_DRIVER_TYPE_UNKNOWN, nullptr,
                            D3D11_CREATE_DEVICE_BGRA_SUPPORT | D3D11_CREATE_DEVICE_VIDEO_SUPPORT,
                            fl, 2, D3D11_SDK_VERSION, dev.put(), nullptr, ctx.put()), "D3D11 device");
    Com<ID3D10Multithread> mt;
    if (SUCCEEDED(ctx->QueryInterface(IID_PPV_ARGS(mt.put())))) mt->SetMultithreadProtected(TRUE);   // MF uses the device too

    if (o.synthetic) {                     // generated pictures on a fixed clock: no duplication, no compositor
        int rc = run_synthetic(o, dev, ctx, adapter, aname);
        timeEndPeriod(1);
        CoUninitialize();
        return rc;
    }

    Com<IDXGIOutputDuplication> dup;
    int dw = 0, dh = 0;                    // the duplicated image (the scan-out mode, not rotated)
    auto duplicate = [&]() -> bool {
        dup.reset();
        for (int i = 0; i < 50 && !g_stop; i++) {
            HRESULT hr = out1->DuplicateOutput(dev, dup.put());
            if (SUCCEEDED(hr)) {
                DXGI_OUTDUPL_DESC dd = {};
                dup->GetDesc(&dd);
                int w = (int)dd.ModeDesc.Width, h = (int)dd.ModeDesc.Height;
                if (dw && (w != dw || h != dh)) {
                    logf("the desktop changed size (%dx%d -> %dx%d): exiting so the sender restarts", dw, dh, w, h);
                    exit(3);
                }
                if (!dw && dd.Rotation != DXGI_MODE_ROTATION_IDENTITY && dd.Rotation != DXGI_MODE_ROTATION_UNSPECIFIED)
                    logf("rotated monitor: the picture is sent as the adapter scans it out (sideways)");
                dw = w; dh = h;
                return true;
            }
            if (hr == E_ACCESSDENIED || hr == DXGI_ERROR_UNSUPPORTED || hr == DXGI_ERROR_SESSION_DISCONNECTED) Sleep(100);
            else if (hr == DXGI_ERROR_NOT_CURRENTLY_AVAILABLE) die("too many desktop duplications on this output", hr);
            else die("DuplicateOutput", hr);
        }
        return false;
    };
    if (!duplicate()) die("desktop duplication not available (secure desktop or session switch?)");

    // ---- textures
    bool pan = o.pan_ppd > 0;
    int pic_w = pan && o.margin_w ? o.margin_w : o.width;          // encoded picture
    int pic_h = pan && o.margin_h ? o.margin_h : o.height;
    int comp_w = pan ? pic_w : dw, comp_h = pan ? pic_h : dh;       // composed BGRA (before the converter)
    auto make_tex = [&](int w, int h, DXGI_FORMAT fmt, UINT bind, ID3D11Texture2D **t) {
        D3D11_TEXTURE2D_DESC td = {};
        td.Width = (UINT)w; td.Height = (UINT)h; td.MipLevels = 1; td.ArraySize = 1; td.Format = fmt;
        td.SampleDesc.Count = 1; td.Usage = D3D11_USAGE_DEFAULT; td.BindFlags = bind;
        CHECK(dev->CreateTexture2D(&td, nullptr, t), "texture");
    };
    Com<ID3D11Texture2D> desk, comp, fit, nv12[2];   // fit: comp scaled to the encoder's size, when it differs
    make_tex(dw, dh, DXGI_FORMAT_B8G8R8A8_UNORM, D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_RENDER_TARGET, desk.put());
    make_tex(comp_w, comp_h, DXGI_FORMAT_B8G8R8A8_UNORM, D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_RENDER_TARGET, comp.put());
    for (auto &t : nv12) make_tex(pic_w, pic_h, DXGI_FORMAT_NV12, D3D11_BIND_RENDER_TARGET, t.put());
    Com<ID3D11ShaderResourceView> desk_srv;
    Com<ID3D11RenderTargetView> comp_rtv;
    CHECK(dev->CreateShaderResourceView(desk, nullptr, desk_srv.put()), "desktop view");
    CHECK(dev->CreateRenderTargetView(comp, nullptr, comp_rtv.put()), "compose view");
    Compositor cmp;
    cmp.init(dev, ctx);
    // comp -> (video processor: scale and letterbox, only when the sizes differ) -> shader: NV12, BT.709.
    // Without the shader (--convert vp, or an adapter that gives no views of the NV12 planes): the route of
    // before, comp -> video processor: scale, letterbox and NV12 in one step, BT.709, no --chroma-shift.
    bool shader = o.convert != "vp";
    if (shader && !(cmp.views(nv12[0]) && cmp.views(nv12[1]))) {
        if (o.convert == "shader") die("this adapter gives no views of an NV12 picture's planes (--convert shader)");
        logf("this adapter gives no views of an NV12 picture's planes: the video processor converts");
        shader = false;
    }
    if (!shader && (o.chroma_dx != 0 || o.chroma_dy != 0))
        logf("--chroma-shift %g,%g is not applied: the video processor cannot place a colour sample", o.chroma_dx, o.chroma_dy);
    if (!shader && o.knee_k > 0)
        logf("--red-knee %g,%g is not applied: the video processor converts the colours", o.knee_k, o.knee_c);
    if (!shader && o.bknee_k > 0)
        logf("--blue-knee %g,%g is not applied: the video processor converts the colours", o.bknee_k, o.bknee_c);
    bool scale = shader && (comp_w != pic_w || comp_h != pic_h);
    Converter cvt;
    Com<ID3D11ShaderResourceView> pic_srv;           // the BGRA picture the shader reads
    if (!shader) {
        cvt.init(dev, ctx, comp, comp_w, comp_h, pic_w, pic_h, true);
    } else {
        if (scale) {
            make_tex(pic_w, pic_h, DXGI_FORMAT_B8G8R8A8_UNORM, D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_RENDER_TARGET, fit.put());
            cvt.init(dev, ctx, comp, comp_w, comp_h, pic_w, pic_h, false);
        }
        CHECK(dev->CreateShaderResourceView(scale ? fit : comp, nullptr, pic_srv.put()), "picture view");
    }

    // ---- encoder
    std::unique_ptr<Encoder> enc = open_encoder(o, dev, adapter, pic_w, pic_h, rc_fps(o.fps));
    if (!enc) die("no hardware H.264 encoder on this adapter (leave out --capture native to use ffmpeg)");
    int ref_every = o.ref_every;
    if (ref_every > 1 && !enc->supports_nonref()) {
        logf("%s cannot make non-reference pictures: --ref-every %d ignored", enc->name(), ref_every);
        ref_every = 1;
    }
    char shift[128] = "";
    if (!shader) snprintf(shift, sizeof shift, ", colours by the video processor");
    else {
        int n = 0;
        if (o.chroma_dx != 0 || o.chroma_dy != 0)
            n = snprintf(shift, sizeof shift, ", colour shift %g,%g", o.chroma_dx, o.chroma_dy);
        if (o.knee_k > 0) n += snprintf(shift + n, sizeof shift - n, ", red knee %g,%g", o.knee_k, o.knee_c);
        if (o.bknee_k > 0) snprintf(shift + n, sizeof shift - n, ", blue knee %g,%g", o.bknee_k, o.bknee_c);
    }
    // the key pictures: by --keyint, and by time and their budget when asked (--key-ms, --key-bytes)
    char keys[96] = "";
    int kn = 0;
    if (o.key_ms) kn = snprintf(keys, sizeof keys, ", a key picture at least every %.0f s", o.key_ms / 1000.0);
    if (o.key_bytes && o.vbv_frames == 1 && strcmp(enc->name(), "nvenc") == 0)
        snprintf(keys + kn, sizeof keys - kn, ", key pictures up to %d bytes", o.key_bytes);
    logf("%s%scapture output %d of %s, %dx%d -> %dx%d%s, %s, %d fps cap, %.1f Mbit/s, keyint %d%s, ref every %d, "
         "screen %d Hz%s",
         o.label.c_str(), o.label.empty() ? "" : ": ", o.output, aname, dw, dh, pic_w, pic_h,
         pan ? " (pan)" : "", enc->name(), o.fps, o.bitrate / 1e6, o.keyint, keys, ref_every, screen_hz, shift);

    Control &control = *new Control;         // never freed: its stdin reader thread outlives main()
    if (o.control) control.start();

    // ---- state
    Cursor cur;
    Pan pn;
    std::vector<uint8_t> shape_buf;
    DXGI_OUTDUPL_POINTER_SHAPE_INFO shape_info = {};
    bool have_desk = false, dirty = false, want_idr = true;
    uint64_t t_content = 0;                  // capture time of the newest desktop content (QPC us)
    uint64_t last_emit = 0, emitted = 0, captured = 0, skipped_credit = 0, repeats = 0, encoded = 0;
    uint64_t due_at = 0;                     // when the next picture may go on the --fps grid (0 = no grid yet)
    uint64_t t_change = 0;                   // when the newest change of the screen or pointer came in
    uint64_t budget = UINT64_MAX;            // --control budget N (credit flow control)
    int fps = o.fps, bitrate = o.bitrate;
    uint64_t since_idr = 0;                  // pictures since the last IDR (the IDR counts as 1)
    uint64_t t_idr = 0;                      // when the last IDR was made (for --key-ms)
    double enc_ms_sum = 0, lat_ms_sum = 0, lat_ms_max = 0;   // compose+encode; capture time -> record out
    uint64_t last_t_cap = 0;
    uint64_t t_start = now_us();
    uint64_t bytes = 0;
    uint64_t busy_us = 0;                    // time spent making pictures: compose start -> records written
    uint64_t next_stat = t_start + (uint64_t)o.stats_ms * 1000;      // --stats-ms
    std::vector<EncodedAU> outs;
    std::deque<PicMeta> pending;             // pictures given to the encoder, not yet out of it
    int nv_i = 0;
    int fails = 0;                           // encoder failures in a row
    bool sps_checked = false;

    auto handle_command = [&](const std::string &line) {
        char cmd[32] = {};
        double a = 0, b = 0;
        int n = sscanf(line.c_str(), "%31s %lf %lf", cmd, &a, &b);
        std::string c = cmd;
        if (n < 1) return;
        if (c == "idr") want_idr = true;
        else if (c == "quit") g_stop = true;
        else if (c == "budget" && line.find("off") != std::string::npos) budget = UINT64_MAX;
        else if (c == "budget" && n >= 2 && a >= 0 && a < 1.8e19) budget = (uint64_t)a;
        else if (c == "bitrate" && n >= 2 && a >= 100000 && a <= 2e9) { bitrate = (int)a; enc->reconfigure(rc_fps(fps), bitrate); }
        else if (c == "fps" && n >= 2 && a >= 1 && a <= 500) { fps = (int)a; enc->reconfigure(rc_fps(fps), bitrate); }
        else if (c == "pose" && n >= 3 && std::isfinite(a) && std::isfinite(b)) {
            uint64_t t = now_us();
            if (pn.have_pose && t > pn.t_pose) {
                double dy = std::remainder(a - pn.yaw, 360.0);
                double r = dy * 1e6 / (double)(t - pn.t_pose);
                pn.rate_yaw += (r - pn.rate_yaw) * 0.3;        // smoothed angular rate for the shear
            }
            if (!pn.have_pose || a != pn.yaw || b != pn.pitch) pn.seq++;
            pn.yaw = a; pn.pitch = b; pn.t_pose = t; pn.have_pose = true;
            if (!pn.have_centre) { pn.cy = a; pn.cp = b; pn.have_centre = true; }
        }
        else if (c == "recenter") { pn.have_centre = false; pn.seq++; }
        else logf("unknown command: %s", line.c_str());
    };

    // ---- loop: capture (newest wins) -> compose -> convert -> encode -> records
    while (!g_stop) {
        if (o.control) {
            std::string line;
            while (control.pop(line)) handle_command(line);
            if (control.eof) break;                    // the sender went away
        }
        uint64_t now = now_us();
        if (o.stats_ms && now >= next_stat) {
            stat_line(now - t_start, emitted, captured, repeats, skipped_credit, busy_us);
            next_stat += (uint64_t)o.stats_ms * 1000;
            if (next_stat <= now) next_stat = now + (uint64_t)o.stats_ms * 1000;   // after a long picture: no burst
        }
        uint64_t interval = 1000000ull / (uint64_t)fps;
        // The fps cap on a fixed grid: `due_at` moves by whole intervals, so a late wake-up does not delay every
        // picture after it. Counted from the last picture's own start, the cap gave 48.2-49.3 pictures a second
        // at --fps 50 on a 60 Hz screen (measured 2026-12-06); on the grid 50.00.
        uint64_t next = (due_at ? due_at : last_emit + interval) - std::min<uint64_t>(interval / 20, 500);   // wake-up slack
        // One picture per screen refresh. Windows reports more changes a second than the screen shows (pointer
        // moves, overlay planes: 69-79 a second on a 60 Hz screen with a game and a video, measured 2026-12-06), at
        // uneven times. A change that comes sooner than 0.9 screen periods after the last picture waits: it goes
        // out with the next change that comes after that, or one full period after the last picture. So the
        // pictures follow the screen's own rhythm. Not with --pan (its pictures follow the head) or
        // --no-screen-rate. The wait is not in `busy`: the helper is idle then.
        bool screen_rule = screen_hz && screen_hz < fps && !pan;
        if (screen_rule) {
            uint64_t period = 1000000ull / (uint64_t)screen_hz;
            uint64_t gap_min = period * 9 / 10;
            bool late_change = dirty && t_change >= last_emit + gap_min;
            next = last_emit + ((late_change || want_idr) ? gap_min : period - std::min<uint64_t>(period / 20, 500));
        }
        bool credit = emitted < budget;
        bool due = now >= next;
        bool repeat_due = have_desk && o.repeat_ms && now >= last_emit + (uint64_t)o.repeat_ms * 1000;
        bool pan_moved = pan && pn.have_pose && pn.seq != pn.sent;
        if (have_desk && credit && due && (dirty || repeat_due || pan_moved || want_idr)) {
            // ---- compose
            uint64_t t0 = now_us();
            PicMeta meta;
            meta.t_cap = dirty ? t_content : t0;       // a repeat or a pan move shows the desktop as of now
            // Content presented just before a repeat was composed would get an earlier time than
            // that repeat: the times stay in order (they differ by microseconds then).
            meta.t_cap = std::max(meta.t_cap, last_t_cap);
            last_t_cap = meta.t_cap;
            float ox = 0, oy = 0, shear = 0;
            if (pan) {
                double dyaw = pn.have_centre ? std::remainder(pn.yaw - pn.cy, 360.0) : 0;
                double dpitch = pn.have_centre ? pn.pitch - pn.cp : 0;
                double sy = o.pan_invert_yaw ? -1 : 1, sp = o.pan_invert_pitch ? -1 : 1;
                double cx = (dw - pic_w) / 2.0 + sy * dyaw * o.pan_ppd;
                double cyy = (dh - pic_h) / 2.0 - sp * dpitch * o.pan_ppd;
                ox = (float)std::lround(cx); oy = (float)std::lround(cyy);
                if (o.pan_shear_ms > 0)        // middle row exact, bottom row ahead by half the scan
                    shear = (float)(sy * pn.rate_yaw * o.pan_shear_ms / 1000.0 * o.pan_ppd / 2.0);
                cmp.window(comp_rtv, comp_w, comp_h, desk_srv, dw, dh, ox, oy, shear);
                // the view this picture was made for, with the px/deg of its own mapping (sign
                // included), for the goggles' EP_VIEW (bridge -X steers the window from it)
                meta.view = pn.have_pose;
                meta.v[0] = (float)pn.yaw; meta.v[1] = (float)pn.pitch;
                meta.v[2] = (float)(sy * o.pan_ppd); meta.v[3] = (float)(sp * o.pan_ppd);
                pn.sent = pn.seq;
            } else {
                ctx->CopyResource(comp, desk);
            }
            if (cur.visible && cur.srv.p)
                cmp.cursor(comp_rtv, comp_w, comp_h, cur.srv, cur.w, cur.h, (float)cur.x - ox, (float)cur.y - oy);
            ID3D11Texture2D *target = nv12[nv_i];
            nv_i ^= 1;
            if (!shader) {
                if (!cvt.convert(target)) die("video processor blt failed");
            } else {
                if (scale && !cvt.convert(fit)) die("video processor blt failed");
                if (!cmp.nv12(target, pic_srv, pic_w, pic_h, o.chroma_dx, o.chroma_dy, o.knee_k, o.knee_c,
                                     o.bknee_k, o.bknee_c)) die("NV12 views of the picture");
            }
            // ---- encode
            bool idr = want_idr || (o.keyint > 0 && since_idr >= (uint64_t)o.keyint) ||
                       (o.key_ms > 0 && t_idr && t0 - t_idr >= (uint64_t)o.key_ms * 1000);
            bool ref = idr || ref_every <= 1 || (since_idr % (uint64_t)ref_every) == 0;
            pending.push_back(meta);
            outs.clear();
            bool ok = enc->encode(target, idr, ref, outs);
            uint64_t t1 = now_us();
            last_emit = t0;                            // the repeat timer counts from picture start to start
            due_at = (due_at && t0 < due_at + interval) ? due_at + interval : t0 + interval;   // after a pause: anew
            if (!dirty) repeats++;
            dirty = false;
            if (!ok) {
                busy_us += t1 - t0;
                if (g_stop) break;
                logf("%s produced no picture: the next one is an IDR", enc->name());
                pending.clear();
                want_idr = true;
                if (++fails > 50) die("the encoder keeps failing");
                continue;
            }
            fails = 0;
            encoded++;
            enc_ms_sum += (t1 - t0) / 1000.0;
            if (idr) { since_idr = 1; want_idr = false; t_idr = t0; } else since_idr++;
            bool write_failed = false;
            for (auto &a : outs) {
                PicMeta m;
                if (!pending.empty()) { m = pending.front(); pending.pop_front(); }
                else m.t_cap = t0;
                if (m.view && !write_record("SGLV", 0, m.t_cap, m.v, sizeof(m.v))) { write_failed = true; break; }
                uint8_t flags = (a.key ? 1 : 0) | (a.nonref ? 2 : 0);
                if (!write_record("SGLF", flags, m.t_cap, a.data.data(), (uint32_t)a.data.size())) { write_failed = true; break; }
                bytes += a.data.size();
                emitted++;
                double lat = ((double)now_us() - (double)m.t_cap) / 1000.0;
                lat_ms_sum += lat;
                lat_ms_max = std::max(lat_ms_max, lat);
            }
            busy_us += now_us() - t0;                  // a reader that is slow to take the records counts too
            if (write_failed) break;                   // the reader closed the pipe
            if (!sps_checked && !enc->params().empty()) {
                // With pic_order_cnt_type 2 the order count comes from frame_num, so two non-reference
                // pictures in a row would get the same one: H.264 7.4.2.1.1 forbids that. NVENC has no
                // setting for the type, so it is read from the stream.
                sps_checked = true;
                SpsInfo si = parse_sps(enc->params());
                if (si.ok)
                    logf("stream: H.264 profile %d level %d.%d, %d-bit frame_num, POC type %d, %d reference frame%s",
                         si.profile, si.level / 10, si.level % 10, si.frame_num_bits, si.poc_type, si.max_refs,
                         si.max_refs == 1 ? "" : "s");
                else
                    logf("stream: SPS not readable here");
                if (ref_every > 2 && (!si.ok || si.poc_type == 2)) {
                    logf("--ref-every %d needs pic_order_cnt_type 0 or 1; this stream has %d: using 2 (one "
                         "non-reference picture between references)", ref_every, si.poc_type);
                    ref_every = 2;
                }
            }
            while (pending.size() > 8) pending.pop_front();   // an encoder that drops pictures
            if (o.frames && emitted >= (uint64_t)o.frames) break;
            if (o.seconds > 0 && (t1 - t_start) / 1e6 >= o.seconds) break;
            continue;
        }
        if (o.seconds > 0 && (now - t_start) / 1e6 >= o.seconds) break;

        // ---- wait for the desktop: until the next picture may go, at most 50 ms. Commands on
        // stdin cannot wake AcquireNextFrame, so with --control the wait is short (pan: 1 ms).
        uint64_t wait_us = 50000;
        if (have_desk && credit) {
            if (dirty || want_idr || pan_moved) wait_us = next > now ? next - now : 0;
            else if (o.repeat_ms) {
                uint64_t r = last_emit + (uint64_t)o.repeat_ms * 1000;
                wait_us = std::min<uint64_t>(wait_us, r > now ? r - now : 0);
            }
        }
        if (o.control) wait_us = std::min<uint64_t>(wait_us, pan || !credit ? 1000 : 4000);
        UINT timeout_ms = (UINT)((wait_us + 999) / 1000);
        DXGI_OUTDUPL_FRAME_INFO fi = {};
        Com<IDXGIResource> res;
        HRESULT hr = dup->AcquireNextFrame(timeout_ms, &fi, res.put());
        if (hr == DXGI_ERROR_WAIT_TIMEOUT) continue;
        if (hr == DXGI_ERROR_ACCESS_LOST || hr == DXGI_ERROR_INVALID_CALL) {
            logf("desktop duplication lost (mode change, UAC, full-screen switch): duplicating again");
            if (!duplicate()) break;
            want_idr = true;
            int hz = read_screen_hz();                 // the screen rule and the rate control follow a new rate
            if (hz != screen_hz) {
                logf("screen now %d Hz (was %d Hz)", hz, screen_hz);
                screen_hz = hz;
                enc->reconfigure(rc_fps(fps), bitrate);
            }
            continue;
        }
        if (FAILED(hr)) die("AcquireNextFrame", hr);
        // The first frame after DuplicateOutput carries the whole desktop even if LastPresentTime is 0.
        if (fi.LastPresentTime.QuadPart || !have_desk) {
            Com<ID3D11Texture2D> t;
            if (SUCCEEDED(res->QueryInterface(IID_PPV_ARGS(t.put())))) {
                ctx->CopyResource(desk, t);    // newest wins: an older, not yet sent desktop is replaced
                if (have_desk && dirty) skipped_credit += !credit;
                have_desk = true;
                dirty = true;
                t_change = now_us();
                captured++;
                t_content = fi.LastPresentTime.QuadPart ? qpc_us(fi.LastPresentTime.QuadPart) : now_us();
            }
        }
        if (fi.LastMouseUpdateTime.QuadPart) {
            bool vis = fi.PointerPosition.Visible != 0;
            int px = fi.PointerPosition.Position.x, py = fi.PointerPosition.Position.y;
            if (vis != cur.visible || (vis && (px != cur.x || py != cur.y))) {
                cur.visible = vis; cur.x = px; cur.y = py;
                if (have_desk) {
                    dirty = true;
                    t_change = now_us();
                    t_content = std::max(t_content, qpc_us(fi.LastMouseUpdateTime.QuadPart));
                }
            }
        }
        if (fi.PointerShapeBufferSize) {
            shape_buf.resize(fi.PointerShapeBufferSize);
            UINT need = 0;
            if (SUCCEEDED(dup->GetFramePointerShape((UINT)shape_buf.size(), shape_buf.data(), &need, &shape_info))) {
                cur.set_shape(dev, shape_info, shape_buf);
                if (have_desk) { dirty = true; t_change = now_us(); }
            }
        }
        dup->ReleaseFrame();
    }

    double secs = (now_us() - t_start) / 1e6;
    fprintf(stderr, "RESULT %s%sout %.1f fps | screen %.1f fps | repeats %.1f fps | compose+encode %.2f ms | "
                    "capture->out %.2f ms (max %.2f) | %.0f KB/frame | skipped for credit %llu | busy %.0f %% | "
                    "encoder %s\n",
            o.label.c_str(), o.label.empty() ? "" : " ",
            emitted / std::max(secs, 1e-6), captured / std::max(secs, 1e-6), repeats / std::max(secs, 1e-6),
            encoded ? enc_ms_sum / encoded : 0.0, emitted ? lat_ms_sum / emitted : 0.0, lat_ms_max,
            emitted ? bytes / 1024.0 / emitted : 0.0, (unsigned long long)skipped_credit,
            100.0 * (double)busy_us / std::max(secs * 1e6, 1.0), enc->name());
    fflush(stderr);
    enc.reset();
    timeEndPeriod(1);
    CoUninitialize();
    return emitted ? 0 : 1;
}
