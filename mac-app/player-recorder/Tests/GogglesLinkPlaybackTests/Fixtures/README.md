# Supplied H.264 fixture vectors

Seven synthetic Annex-B elementary streams used by `FixtureTests.swift` to
cross-check the library against **real encoder output** (the in-memory
`TestStreams` suites build CAVLC-shaped headers without macroblock data; these
vectors carry real CABAC slice data). They are declared as SwiftPM test
resources in `Package.swift` (`.copy("Fixtures")`) and loaded through
`Bundle.module` in `TestSupport.swift`. They are tracked test inputs: a missing
or unreadable vector **fails** the fixture tests, it never skips them.

## How they were produced

Four `ffmpeg` base encodes (A, B, C and G) supplied the streams for Python
NAL splicing. The recipe below shows the full command for A and abbreviated
commands for B, C and G.

```sh
# Base A — 48 pictures, one IDR
ffmpeg -hide_banner -loglevel error -f lavfi \
  -i testsrc2=size=176x144:rate=24 -t 2 \
  -c:v libx264 -preset veryfast -bf 0 -g 1000 -keyint_min 1000 \
  -sc_threshold 0 -pix_fmt yuv420p -y _base_one_idr_24fps.h264

# Base B — 72 pictures, IDR every 24
ffmpeg ... -t 3 ... -g 24 -keyint_min 24 ... -y _base_multi_idr_24fps.h264

# Base C — 180 pictures at 60 fps, one IDR
ffmpeg ... -i testsrc2=size=176x144:rate=60 -t 3 ... -g 1000 -keyint_min 1000 \
  ... -y _base_one_idr_60fps.h264

# Base G — 72 pictures, IDR every 12
ffmpeg ... -t 3 ... -g 12 -keyint_min 12 ... -y _base_g12_24fps.h264
```

All encodes: `-preset veryfast -bf 0 -pix_fmt yuv420p -sc_threshold 0`,
source `lavfi testsrc2` (a synthetic test pattern — no camera, no device, no
network, no media files). Variants are splices of those bases in pure Python:

| Vector | Construction |
|---|---|
| `a_idr_start.h264` | Base A, unchanged (positive control: starts at an IDR) |
| `b_mid_gop_no_idr.h264` | Base A with **every IDR NAL removed** (parameter sets kept) |
| `c_delayed_idr.h264` | Base B with **only the first IDR removed** — P-frames lead into the IDR at picture 24, from one coherent encode (no cross-encoding splice) |
| `e_missing_params.h264` | Base A with **all SPS/PPS NALs removed** |
| `g_missing_reference.h264` | Base A with **one mid-stream P NAL deleted** (dependency hole, no IDR follows) |
| `h_60fps_180.h264` | Base C, unchanged (180 pictures at the declared rate 60) |
| `i_periodic_idr.h264` | Base G, unchanged (IDR every 12; repeated identical parameter sets) |

The generator also emits `d_no_subsequent_idr.h264` (byte-identical to `a`)
and `f_discontinuity.h264`; **neither is referenced by any test, so neither is
tracked here.** The generator script itself is not shipped with these bytes.

## Which bytes are tracked (train 1.8.0)

Only `a`, `c`, `h` and `i` (x264 output) are tracked. `b`, `e` and `g` are
splices of `a` and are written next to it by `../../../scripts/make_fixtures.py`
(run `python3 scripts/make_fixtures.py` in `mac-app/player-recorder/` before
`swift test`; CI job `swift` does): `b` drops every IDR NAL unit, `e` every
SPS and PPS, `g` the 24th P slice (NAL unit 27 of 51). The script checks each
result against the SHA-256 in the table below, the hash of the file supplied
in PR #357, and writes nothing on a mismatch.

## Encoder version where evidenced

Each vector embeds an x264 SEI self-signature, read from the tracked bytes:

```
x264 - core 165 r3222 b35605a - H.264/MPEG-4 AVC codec - Copyleft 2003-2025
     - http://www.videolan.org/x264.html - options: cabac=1 ref=1 ... bframes=0 ...
```

That string is the only build identity the bytes carry: **x264 core 165,
r3222, b35605a** (with `cabac=1`, `ref=1`, `bframes=0` visible in the options).
No `Lavf`/`Lavc`/`ffmpeg version` string occurs in any of the seven files, so
the FFmpeg wrapper version is **not evidenced** by the bytes and is not claimed
here.

## Fixture identities

| Vector | Bytes | SHA-256 | VCL | IDR | P | SPS | PPS |
|---|---:|---|---:|---:|---:|---:|---:|
| `a_idr_start.h264` | 43,733 | `7e7dc5409df0b98be141e3c2b909057c599ffe00a32064b24424c0bbc89da82b` | 48 | 1 | 47 | 1 | 1 |
| `b_mid_gop_no_idr.h264` | 41,235 | `5f778e49d11ff88940df77ce6a6b5d818eeb6c6484a0c383092a269c6573b63f` | 47 | 0 | 47 | 1 | 1 |
| `c_delayed_idr.h264` | 70,072 | `b35a85c393568ca28ab86714b507601b5a40e4f2f24839aa66aee6dfe9424319` | 71 | 2 | 69 | 3 | 3 |
| `e_missing_params.h264` | 43,697 | `f3bcc68a722d231c4e7ed56119ed27943d561417ddd929902962e8eda5633166` | 48 | 1 | 47 | 0 | 0 |
| `g_missing_reference.h264` | 42,622 | `5ac7c497e8f2c7b874103a78dbd5b450a9c6e0b4f193da8d9ee3c96922016930` | 47 | 1 | 46 | 1 | 1 |
| `h_60fps_180.h264` | 115,788 | `4a262b4d9de0067bdb07f029c305af9c3efef51d3628873c2ab567fa2fd2f3c8` | 180 | 1 | 179 | 1 | 1 |
| `i_periodic_idr.h264` | 79,302 | `88246d028d5ec9114637875dc23c6d22960c15e4383e66af417e27fcb657c864` | 72 | 6 | 66 | 6 | 6 |
| **Total** | **436,449** | | | | | | |

The tests use the tracked bytes identified by the SHA-256 hashes above.

## Expected properties

- Raw **Annex-B elementary streams**, 4-byte start codes, no container.
- **H.264 High profile**, level 1.1/1.2, **176×144**, 4:2:0, progressive,
  **no B-frames** (`-bf 0`), **CABAC** entropy (`cabac=1`) with real macroblock
  data — the one input class the in-memory `TestStreams` generator does not
  produce (it writes CAVLC-shaped headers only).
- **Deterministic IDR placement** forced by `-g` / `-keyint_min` /
  `-sc_threshold 0` (table above).
- **No timing the library reads.** The streams carry no rate the library must
  honour: each `FixtureTests` method passes its own explicit rate (`"30"`, or
  `"60"` for `h_60fps_180`). The VUI field-rate convention in the bytes is
  ignored by contract ("the frame rate is the timeline you ask for").
- Content is the synthetic `testsrc2` pattern; there is no recorded footage,
  no device output and no third-party media in any vector.

## Reproducibility limitations

- The output is **x264-build-dependent** (core 165 r3222 b35605a above). A
  re-run of the recipe on a different `ffmpeg`/`libx264` build is **not**
  guaranteed byte-identical; the FFmpeg wrapper version is not even evidenced
  in these bytes. Do not expect to regenerate these hashes elsewhere.
- The generator script is not included here, so this recipe is documentation,
  not a reproduction path: the tracked bytes are authoritative.
- Run `shasum -a 256 *.h264` in this directory to verify the hashes above.

## Provenance

The fixtures contain synthetic FFmpeg `testsrc2` video encoded with libx264.
Each stream retains the x264 encoder identification in its SEI metadata.
