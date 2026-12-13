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
- [x] 3. Live negative control (no build): `build_onefile.ps1` with SHRAMKO_FFMPEG = Shutter Encoder FFmpeg and
      SHRAMKO_PY = venv313-build exits 1 at the pin before PyInstaller (found 5137a88f...84f2, expected ed8f66cb...bc07);
      `installer-out` was not created. A direct `python -m PyInstaller packaging/ShramkoGogglesLink-Setup.spec`
      (scratch dist/work paths) also exits 1 with the same message, before Analysis.
- [x] 4. Gates G1,G5,G6,LINKS: 4 run, 0 failed (G6 notices: 2 against origin/main, 0 against 2b764c6). pytest of
      the 11 files that read or exec the spec plus test_ffmpeg_pin.py: 259 passed. Spec-only NEG OK as well.
- [x] 5. Release notes 1.7.0 list no build/packaging fixes: no line added. agent-map "Installer build" row notes
      the pin.

- [x] 6. review-ffpin blocker: the guard opened a relative SHRAMKO_FFMPEG from the current folder while
      PyInstaller resolves it against the spec folder (and reads `*?[` as a glob). `require_pinned` now refuses a
      path that is not absolute (with its drive on Windows) or holds `*?[`. 2 new tests (14 in the file), NEG OK
      against 51875d7 (helper swapped, 2 failed); 12 spec/build files: 275 passed; gates G1,G5,G6,LINKS 4 run,
      0 failed; real pinned ffmpeg.exe by full path accepted (rc 0), `ffmpeg.exe` relative refused (rc 2).

Not verified: a full build with the pinned ffmpeg.exe passing the guard (the lead builds); the accept path was tested
with temp files only.

## Cost notes

- Cheap lane (about 15 replies). Most turns: finding which spec slices tests exec (to keep the guard outside them)
  and the neg_control `--files` choice (the prompt said test files; that would pass trivially since they are absent
  at the ref, so the source files were swapped instead). Naming the spec exec markers in the prompt would save a turn.
- Review fix (about 6 replies): cheap because the review named the cause, the PyInstaller lines and the fix; the only
  extra turn was a grep -P ASCII check that does not work in Git Bash (use a Python one-liner).
