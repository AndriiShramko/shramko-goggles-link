# Lane 170-ffpin: the installer bundles only the pinned FFmpeg

Branch `wip/170-ffpin` from train-170 2b764c6. Evidence of the problem: `C:/dev/ggl-wt/review-38/t170/fps-diff.md`
(1.7.0 first built with the gates' SHRAMKO_FFMPEG = Shutter Encoder FFmpeg 6.x; about 49 fps instead of 60, licence
file named another build).

## Status

- [x] 1. Guard `packaging/ffmpeg_pin.py`: refuses unless the ffmpeg.exe to bundle has the SHA-256 of the one
      `SHA-256 of ffmpeg.exe:` line of `packaging/licenses/ffmpeg-SOURCE.txt`; refuses a missing/duplicate line and a
      missing file. Called by `scripts/build_onefile.ps1` before PyInstaller and by the spec before `Analysis`
      (spec resolves FFMPEG through the helper, same env/default as before). Run-time FFmpeg choice untouched.
- [x] 2. `tests/test_ffmpeg_pin.py` (12 tests, temp files only). NEG OK against 2b764c6 with the source files
      (helper, spec, ps1) swapped.
- [ ] 3. Live negative control of `build_onefile.ps1` with the Shutter Encoder FFmpeg (no build).
- [ ] 4. Gates G1,G5,G6,LINKS + pytest of the spec/build tests.
- [ ] 5. Docs: release notes line (only if they list build fixes), agent-map note.

## Cost notes
