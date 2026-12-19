# lane/181-recv — backend worker (Goggles -> PC receiving half)

Worktree `C:/dev/ggl-wt/181-recv`, branch `lane/181-recv` from origin/main edf932e6. No push, no PR. No device touched.

## Status

- [x] 1. `gui/recv/` package; `live_protocol.py` moved there (MIT header kept, notice copied next to it); `tools/goggles-recv/recv.py` imports protocol, picture count and link helpers from `gui/recv/`; `tools/goggles-recv/live_protocol.py` is a re-export shim so `from live_protocol import ...` still works. `tests/test_goggles_recv*.py`: 35 passed.
- [x] 2. `gui/recv/session.py` ReceiveSession (phases, stats, re-request), `gui/recv/source.py` (Source + UdpLiveSource)
- [x] 3. preview (`gui/recv/preview.py`, route `/recv/live.mjpg?k=` in `gui/host.py` `_recv_preview`)
- [x] 4. recording by copy (`gui/recv/record.py`)
- [x] 5. `gui/recv/netsetup.py` (+ `orchestrator/winpnp.run_elevated_exe`, extracted from `run_elevated`)
- [x] 6. `ReceiveApi` (jsapi contract + `gui/recv/api.py`), host wiring, Session busy check (`gui/stream.py` `_receiving`)
- [x] 7. tests `tests/test_recv_session.py` (10), `test_recv_preview.py` (13), `test_recv_netsetup.py` (21),
      `test_recv_api.py` (10), `test_recv_mac_source.py` (4). Run (SHRAMKO_FFMPEG = Shutter Encoder ffmpeg):
      `pytest tests/test_recv_*.py tests/test_goggles_recv*.py tests/test_rndis*.py tests/test_gui_contract.py
      tests/test_gui_spec_lane_modules.py -q` -> 515 passed (twice). `ruff check` on every touched file: All checks passed.
- [x] 8. (coordinator addition) `rndis.py`, `rndis_framing.py`, `rndis_session.py` moved into `gui/recv/` (one copy);
      `tools/goggles-recv/<name>.py` are alias shims (`sys.modules[__name__] = gui.recv.<name>`); `usbnet.py` and
      `tests/test_rndis*.py`, `tests/test_recv_usbnet.py` import from `gui.recv`; spec hiddenimports extended.
- [x] 9. (coordinator addition) macOS wiring: `UdpLiveSource(platform, usb_opener)`: on darwin with no OS address on
      the goggles' /24, `open_usb_udp_socket(local_port)` -> `connect((host, port))` -> `settimeout(0.25)`; `source.net`
      'ready' after the RNDIS init, 'no_adapter' when it fails (retried every link poll); ReceiveApi on darwin takes
      `net` from the source (default 'no_adapter'), never calls netsetup.

Negative controls (`neg_control.py`):
- NEG OK tests/test_recv_session.py (ref edf932e6, all lane source files; collection error: gui/recv absent)
- NEG OK tests/test_recv_preview.py (same)
- NEG OK tests/test_recv_netsetup.py (same)
- NEG OK tests/test_recv_api.py (same)
- NEG OK tests/test_recv_mac_source.py (ref b81b37e3, gui/recv/source.py + api.py before the macOS wiring; exit 1)
- NEG OK per check, old version of ONE file only: gui/stream.py -> busy refusal test fails (exit 1); gui/host.py ->
  preview route tests fail (exit 1); orchestrator/winpnp.py -> elevation test fails (exit 1); gui/jsapi.py -> window
  close test (exit 2, collection: the old jsapi has no ReceiveApi)

Not verified: no real goggles, no Mac, no UAC prompt run (all faked by design); the preview's latency and CPU on a
real 1080p60 stream; `tests/test_recv_usbnet.py::test_recv_times_out_and_a_lost_device_ends_the_link` failed once in
one combined run (passed alone and in the two later combined runs): looks timing-sensitive, Mac worker's test.

## Decisions

- `stream_sink.py` stays in `tools/goggles-recv/` (only the script streams MPEG-TS; the window uses its own preview feeder).
- The LiveView link helpers (`link_address`, `open_socket`, constants) moved to `gui/recv/source.py`; recv.py imports them under its old private names, so its tests and monkeypatches keep working.

- Outside the owned list, minimal and needed: `orchestrator/winpnp.py` (run_elevated split into run_elevated +
  run_elevated_exe, no behaviour change: the helper only re-ran this program), `packaging/ShramkoGogglesLink-Setup.spec`
  (hiddenimports for gui.recv.*; tests/test_gui_spec_lane_modules.py requires every gui import listed),
  `tests/test_gui_contract.py` (PLANNED gains the `receive` namespace; the contract test pins NAMESPACES).
- The preview route is outside `/<token>/` (the page's `img src="/recv/live.mjpg?k=..."` is root-relative); it is
  guarded by the Host check plus the session's own random `k` (compare_digest); no `k` / wrong `k` / no session = 403.
  UiServer gets `receive=` so the route works in the pywebview window too (there `api=None`).
- `RECEIVING_TEXT` in gui/stream.py has the key `py.stream.receiving` (14 languages, see "Fixes before the live
  check"). Every session kind is refused while receiving (restore_usb/uninstall also touch the goggles).
- The recordings folder is kept in settings.json (window block, `recv_folder`); default = Windows known folder Videos.
- Network setup script is generated from `netsetup.SETUP_SCRIPT` (setup-usb.ps1 logic without -Restore, result
  written to a file because an elevated process' output cannot be read); tools/goggles-recv/setup-usb.ps1 unchanged.

- rndis shims are module aliases, not `import *` re-exports, so private names and monkeypatches of the flat
  `rndis*` names reach the real module. `test_rndis_session.py`'s import-scope test now pins `gui.recv` (the codec only).
- macOS: `state.net` before any start is 'no_adapter' (the source has not tried the USB link; nothing is opened while
  idle). An OS adapter with a 192.168.60.x address (a third-party RNDIS driver) still wins over the USB link.

## Fixes before the live check (worker 18.12, from 0337adda)

- [x] F1 `live_protocol.py`: session id `random.randint(1, 0xFFFE)` (was `randrange(1 << 16)`: 0 and 0xFFFF possible).
      Test `tests/test_recv_fixes.py::test_the_session_id_is_never_0_or_0xffff` (a stand-in `random` that returns the
      low / high end of whatever range it is asked for). NEG OK (old live_protocol.py: 2 failed).
- [x] F2 `RECEIVING_TEXT` -> `_KNOWN` key `py.stream.receiving` in all 14 gui/ui/i18n files (names the tab as
      `shell.recv_tab_recv` reads in that language; en text now says "Goggles → PC" like the tab); shell.html synced
      (`scripts/sync_shell_i18n.py`). Tests `test_the_receiving_refusal_has_its_key_in_all_14_languages_in_their_own_words`,
      `test_the_receiving_refusal_reaches_the_page_in_the_window_language`. NEG OK (old stream.py + 14 json + shell.html: 2 failed).
- [x] F3 `gui/jsapi.py` CommunityApi.build_with_us docstring: "the Goggles -> PC tab, which receives the goggles'
      LiveView picture on this PC: ReceiveApi". Test `test_the_build_with_us_contract_says_what_the_goggles_to_pc_tab_does`.
      NEG OK (old jsapi.py: 1 failed).
- [x] F4 recordings folder persists: `gui/recv/api.py` `saved_folder()` / `save_folder()` on the settings.json window
      block (`recv_folder`, other keys kept, through `i18n._settings().update`); read on first use, a saved folder that no
      longer exists -> Videos; `ReceiveApi(settings_base=)` for tests (production: None = the program's settings file).
      `tests/test_recv_api.py` imports `settings_guard` (the owner's settings file is never touched) and the fixture
      passes `settings_base=tmp_path`. Test `test_the_chosen_folder_is_saved_and_read_back_on_the_next_start`.
      NEG OK (old api.py: 1 failed; the old class has no `settings_base`, so it fails at construction).
- [x] F5 `tests/test_recv_usbnet.py::test_recv_times_out_and_a_lost_device_ends_the_link` flake. Cause, most likely:
      shared state between workers, not the code. The Mac worker's `mutate_usbnet.py` (scratchpad, 09:14) rewrote
      `gui/recv/usbnet.py` on disk in this same worktree, one mutant at a time; its last mutant "link end: not
      reported" (`self._fail(...)` -> `pass`) targets exactly this test, and a combined run that imported usbnet.py
      during it fails this test alone. The old test also raced the bulk-in reader thread against recvfrom's 2 s
      window: with the reader's end report made 2.5 s late (`UsbRndisLink._fail` patched to sleep first) the old test
      fails -- NEG OK (old test file, `lost_device_runner.py stall`: 1 failed). Plain CPU load does not do it: old file
      24 processes x 4 rounds = 96 passed, 0 failed. Fix: the test joins the reader thread (the event: it ends when the
      device is lost) and then checks a non-blocking and a blocking recvfrom, both UsbNetError ENETDOWN (no clock in
      the outcome). New test: passes unchanged and with the 2.5 s late reader; fails with the "not reported" mutant
      (`_fail` = no-op), so it still proves the link end. Lesson: a mutation run must not rewrite files of a worktree
      another worker is testing in (use a copy, or neg_control.py, which restores at once).
- Runs after F1-F5: the lost-device test alone in a shell loop 30 times: 30 passed, 0 failed. Lane test set (brief's
  list, SHRAMKO_FFMPEG = Shutter Encoder ffmpeg): 652 passed in 65.62s. `ruff check` on every touched .py: All checks passed.
- Not verified: the folder dialog and settings write in the real pywebview window (faked); the cause of the single old
  failure is inferred (its log is gone): the mutant timing fits, CPU load did not reproduce it.

## Screen Cast source 18.12 (the whole goggles screen; tinkerglass Screen Cast by rodrigoniebla-cyber)
- [x] upstream read-only at 8a21dc90 (PR #190 merge: touches the USB mode and mods/screencast/web), saved under
      U:/Temp/goggles-video/recv-1812/tg-src/, untrusted_scan CLEAN (usb.ts: one REVIEW for the words "Developer mode")
- [x] `gui/recv/screencast.py`: wire format v5 (HELO/PING/QUIT, Reader for INFO/FRAM/STAT/PONG/DONE, stale skip),
      `ScreencastSource` (tg_usb video first, Launch `screencast` replace over goggles_link.control(), HELO liveview,
      PING 1 s, INFO 5 s, first frame 4 s, silent 4 s, QUIT on close), `available()`; spec hiddenimports
- [x] session: a source's `wait_key` and keyed refusals (`ScreencastRefused.key`); api: `sources`, `source`,
      `start({'source'})` (no network step for screencast), 5 new message keys; jsapi contract text
- [x] tab: `#rx-source-row` (radios, hidden unless `sources` has screencast; Live View default; start sends `source`
      only when the row shows); 9 keys in 14 languages, en synced into shell.html
- [x] tests/test_recv_screencast.py (14, now 15): NEG OK against a8714875; the .h264 fixture dropped for G6 (binary
      not on the base's reviewed list): the stream is built in the test from x264's real AUD/SPS/PPS + dummy slices
      (all files: collection error; with screencast.py kept: 10 failed, 4 passed = the tests of the new module alone)
- [x] docs/goggles-to-device/SCREENCAST-RECEIVE.md, THIRD_PARTY.md row
- [x] run: test_recv_* + test_goggles_recv* + test_rndis_session + test_tg_* + test_tinkerglass_* + test_gui_i18n +
      test_i18n_all_keys + test_gui_181_recv_tab/steps/live1812 + test_gui_u167_recv_tab + test_gui_contract +
      test_gui_ui_rules*: 897 passed, 6 skipped, 1 error (teardown: test_recv_mac_source's ReceiveApi read the real
      bus through the new USB look; the conftest guard caught it; fixed with tg_present=lambda: False; rerun of
      test_recv_mac_source + test_recv_api + test_recv_screencast: 34 passed, 1 skipped); mac-app/backend unittest
      141 OK (6 skipped); ruff on touched .py: All checks passed. test_recv_api pins updated (STATE_KEYS + source,
      sources; MESSAGES 14 -> 19; fixture tg_present=False)
- [ ] lead: live check on goggles in tinkerglass USB mode with Screen Cast (list in SCREENCAST-RECEIVE.md);
      headless browser run of the tab tests; the Mac app has no source picker (not touched)

## Service mode: the goggles' screen over adb (worker 18.12, from 8eb3ee76)

Facts measured 18.12 by the lead on a Goggles 3 (01.00.16.00) are in RECEIVER-DESIGN.md "the two paths" and in the
comments of gui/recv/source.py, preview.py and lvrelay.c. No device was touched by this worker, no adb run.

- [x] 1. `preview_command`: `-flags2 +showall` before `-i` (0 -> 487 pictures of 654 units on a joined encoder).
- [x] 2. `tools/goggles-recv/lvrelay/lvrelay.c` (our C from the lvprobe prototype; AGPL header, credits knpuma MIT
      for the request/ack bytes; only `-` = stdout; SECONDS 0 = no limit; ends on SIGPIPE/EPIPE or POLLERR/POLLHUP of
      stdout even when nothing arrives; stats on stderr only; no file write, no setprop, no signals) and `build.sh`
      (NDK r26d `aarch64-linux-android24-clang -O2 -s`, dynamic; prints the SHA-256 and compares it with the pin).
      Built twice in two folders: the same SHA-256 `ae8059b6...e818b3`, pinned as `RELAY_SHA256` in
      gui/recv/source.py; no PC path strings in the file. `dist/` is git-ignored: no binary committed (G6).
      packaging spec: bundles `dist/ggl_lvrelay` as `goggles-recv/ggl_lvrelay` and stops the build unless it has the pin.
      THIRD_PARTY.md goggle-3-liveview row names lvrelay.c (and the moved gui/recv/live_protocol.py).
- [x] 3. `gui/recv/source.py`: `split_datagrams`, `ServiceGoggles` (adb `shell`/`push`/`exec_out`),
      `find_service_goggles()` (= `deploy_goggles3.Adb.find_goggles`, cached adb path), `AdbLiveSource` (ready, open:
      local SHA check, remote `sha256sum`, push to `.tmp` + check + `mv` only on other bytes, `chmod 755`, exec-out;
      read: datagrams -> LiveProtocol with the first datagram's session; restart = new relay; close = end the local
      adb process; `waiting_key()` -> 'tile_off' when confirmed and no video 4 s since open).
- [x] 4. `ReceiveApi.start`: 'live' + adb Goggles 3 -> AdbLiveSource, no network step; else UDP as before; adb not
      asked while the PC -> goggles Session is busy. state()['net'] = 'ready' while an adb source runs. Session shows a
      source's `waiting_key`. New keys `shell.rx_msg_tile_off`, `shell.rx_help_album` (14 languages, li in the tab help),
      step 3 of `rx_help_steps` says "after each power-on" in 14 languages; shell.html synced; jsapi docstring.
      conftest: autouse fake `find_service_goggles -> None` (no test reaches adb).
- [x] 5. `tests/test_recv_adb_relay.py` (33): hex-built stream splitting, fake adb (copy only on other bytes, damaged
      copy removed, unpinned file never copied, only /data/local/tmp writes, exact exec-out command), tile message,
      source choice, preview flag, C request/ack bytes = LiveProtocol, build flags, texts. NEG check vs 8eb3ee76:
      NEG OK. Touched set (new + live1812 + u167 + screencast + api + preview + session + steps + i18n + mac_source +
      contract + fixes): 246 passed, 10 skipped. ruff on touched .py: All checks passed. test_recv_api pin MESSAGES 19 -> 20.
      `scripts/gates.py --only G6 --base origin/main` after the commit 112a78cb: G6 PASS, 0 hard, 0 notice.
- [x] 6. RECEIVER-DESIGN.md section "the same stream inside the goggles, and the two paths"; agent-map row.
- [ ] lead: live run in service mode (tile off -> message after 4 s; tile on -> picture; Album full screen pauses;
      a second Start does not copy the relay again); `bash tools/goggles-recv/lvrelay/build.sh` before the installer
      build (the spec stops without the pinned file); the Mac app tab is not changed.

## Recording a stream with no IDR, the share-paused message, tab texts (worker 18.12, from 7464a3ce)

Facts from the lead's live run 18.12 (Goggles 3, service mode): no IDR even after 20 s, intra refresh, Record made a
262-byte MP4 with exit 0 and the old finish() deleted the .h264. No device was touched by this worker, no adb run.

- [x] 1. `gui/recv/h264.py`: `RECOVERY_POINT_SEI` (00 00 00 01 06 06 02 0A 84 80, recovery_frame_cnt 20), `has_idr`,
      `sei_payload_types`, `has_recovery_point`, `with_recovery_point` (after the first SPS/PPS run; IDR, an existing
      recovery point or no SPS: the same object back). `Recording.write` applies it to the first written unit only;
      `Recording.recovery_point` tells whether it did.
- [x] 2. `Recording.finish`: 'saved' only when exit 0 and the MP4 >= `MIN_MP4_SHARE` (0.5) of the .h264; else the
      MP4 is removed, the .h264 kept, 'failed' with "ffmpeg wrote N bytes of MP4 from M bytes of H.264". `remux_command`
      has `-copyinkf` after `-c copy`.
- [x] 3. `AdbLiveSource.stopped_key = 'share_paused'`; `ReceiveSession._message` uses a source's `stopped_key` when
      stalled, else `picture_stopped`. New key `shell.rx_msg_share_paused` in 14 languages; api MESSAGES 20 -> 21.
- [x] 4. `shell.rx_lead` (the goggles' screen: drone picture, menus, analog view; no re-encode) and `shell.rx_analog`
      (checked 18.12 in service mode) in 14 languages; shell.html defaults + inline table synced
      (scripts/sync_shell_i18n.py); Album row kept. Pins updated: test_gui_181_recv_live1812 (CHECKING -> checked words,
      STILL_CHECKING gone), test_gui_u167_recv_tab, test_recv_api.
- [x] 5. `tests/test_recv_record_keyframe.py` (24): stream from text (x264 SPS/PPS, P slices with a parsable header,
      DJI's SEI 240), SEI bits, insert position, IDR stream byte for byte, finish guard (262 bytes, half-1, half+1),
      -copyinkf, message choice, the key in 14 languages, and with ffmpeg + ffprobe: MP4 packets = pictures written,
      first packet flag K. NEG check vs 7464a3ce: NEG OK (10 failed on the old code). Touched set (test_recv_* +
      test_goggles_recv* + test_gui_i18n* + test_i18n_all_keys* + test_gui_181_recv_* + test_gui_u167_recv_tab +
      test_gui_contract + test_gui_ui_rules*; SHRAMKO_FFMPEG = Shutter Encoder ffmpeg): 437 passed. ruff on touched
      .py: All checks passed.
- [x] 6. RECEIVER-DESIGN.md (recording such a stream; the share-paused message), SCREENCAST-RECEIVE.md (one paragraph).
      `scripts/gates.py --only G6 --base origin/main` after the commit f8fe4efc: G6 PASS, 0 hard, 0 notice.
- [ ] lead: Record in service mode on the goggles (MP4 plays from the first frame; Album full screen shows the new
      message); the Mac app tab not changed.

## The relay drops frames when the adb pipe blocks (worker 18.12, from cfb696ec)

Measured live 18.12 by the lead (Goggles 3, service mode, same home screen, 10 s each, frame_num of every slice
parsed with ffmpeg trace_headers; the SPS has gaps_in_frame_num_allowed_flag=0, so a gap = a frame DJI encoded but
never delivered): lvrelay.c as of cfb696ec gave 260 slices with 29 frame_num gaps; inside the program window about
35 units/s instead of about 50, and the Record file had 61 gaps in 393 slices. A probe with the same handshake and ack
bytes but stdio-buffered fwrite: 289 slices, 0 gaps, 55 units/s. Cause: lvrelay write()s every datagram unbuffered
to the adb exec-out pipe and acks the last part of a unit only after write_all returns; when the pipe blocks, the ack
is late and DJI's sender (sw_uav "wl_tx ... succ 36 /s") drops whole frames (no partial units, so
LiveProtocol.dropped_units stays 0). No device was touched by this worker, no adb run.

- [x] 1. `lvrelay.c`: the last part of a unit is acked BEFORE the datagram goes to stdout; stdout through a 256 KiB
      buffer (`stdout_put`/`stdout_flush`), written out when a unit is complete, when a non-video datagram comes
      (type 0/1, so the session confirmation and the tile message are not delayed), when recv times out (250 ms),
      when full, and before exit. EPIPE/SIGPIPE/stdout_gone still end the relay; handshake, session, filtering,
      stderr stats, argv unchanged. Header comment carries the measurement.
- [x] 2. `build.sh` twice (two output folders): the same SHA-256
      `f1024aa0f30f7b0a796cbd052606abbe9ecfa475a4253fec4ec20216a97025d2`, pinned as `RELAY_SHA256` in
      gui/recv/source.py (the spec and build.sh read the pin from there; no other file pins the value). dist/ ignored.
- [x] 3. tests/test_recv_adb_relay.py (34): new source-order test (ack before the first write of buf in the loop, no
      unbuffered write in the loop, flush after a complete unit / non-video, flush on recv timeout, flush before
      close, 256 KiB buffer); the old `write_all(buf` check now `stdout_put(buf`. NEG check vs cfb696ec's lvrelay.c:
      NEG OK. Touched set (test_recv_* + test_goggles_recv* + test_gui_181_recv_* + test_gui_u167_recv_tab):
      286 passed, 12 skipped. ruff on touched .py: All checks passed. RECEIVER-DESIGN.md: one paragraph.
      `scripts/gates.py --only G6 --base origin/main` after the commit 659cd80c: G6 PASS, 0 hard, 0 notice.
- [ ] lead: live run of the new relay in service mode (frame_num gaps 0 in 10 s, about 50 units/s in the window,
      Record without gaps; the tile-off message still after 4 s; a second Start copies the new relay once).
- [x] Share tile switched by the program 18.12: `gui/recv/share_switch.py` ShareSwitch (three fixed test_binder
      commands, menu 9 get / 8 set of `liveview_wifi_share_enable_state`, 10 s timeout, one run-log line on any
      failure); `AdbLiveSource.open()` switches on when off (confirmed by a second read), `close()` (and a failed relay
      start) switches back off only when it did. Default: on for `AdbLiveSource()` (the window's Start), off when a
      test passes its own `find` (relay tests unchanged). `ServiceGoggles.shell(cmd, timeout=30)`. Spec hiddenimports +
      `gui.recv.share_switch` (test_gui_spec_lane_modules pins it). Tests `tests/test_recv_share_switch.py` 12 passed;
      NEG OK twice (mutation: switch_back without the "switched" guard -> 6 failed; HEAD source.py -> 9 failed).
      `pytest tests -q -k recv`: 298 passed, 14 skipped. ruff: All checks passed. RECEIVER-DESIGN.md: "The tile decides".
- [ ] lead: live check (tile off after boot -> Start gives video without touching the tile; Stop -> tile off again;
      tile on by hand -> Stop leaves it on; Start during Album playback -> one "refused" log line, share-paused message).

## Album playback on the PC (worker 18.12, from 06dcac4c)

Owner: "pick a file in the goggles' menu, play it, and see that file on the monitor". DJI stops the display capture in
workMode 8 and refuses to restart the share there, so the PC plays the same file, following the goggles' own log.

- [x] 1. `gui/recv/playback.py`: `parse_line` (start / position / end / exit lines of the real captures), `Tracker`
      (idle -> loading -> playing / paused / ended -> idle; pause = position still > 0.4 s, seek = jump > 1 s),
      `PlaybackWatcher` (`logcat -v time -T 1` through ServiceGoggles.exec_out, never `-c`; reconnects when the log ends).
- [x] 2. `safe_path`: `^/mnt/media_rw/sdcard0/` + `[A-Za-z0-9_ ./()+-]`, <= 200 chars, .MOV/.MP4, no `..`, no `//`;
      else "file not shown" (detail) and idle. `adb pull <path> <local>` as argv; the one shell command is
      `stat -c '%s %Y' '<path>'` (single-quoted; the whitelist has no quote).
- [x] 3. Cache `%LOCALAPPDATA%\ShramkoGogglesLink\playback-cache`, name = sha256(path, size, mtime)[:40] + .mov/.mp4,
      `.part` while copying, size checked, LRU (mtime, touched on reuse) 8 GB; prune deletes only names it makes.
      Progress from the growing local file -> `shell.rx_msg_playback_copy` {pct}.
- [x] 4. ffmpeg `-ss <pos> -re -i <copy>`, no audio, preview_command's `-map ... pipe:1` tail, into the session's
      FrameHub; restart on seek / drift > 0.5 s; pause / end kill only its own child (last picture stays); exit stops.
      ReceiveSession(make_playback=) starts it only for the adb source with a preview; snapshot reports phase `live`
      while the file shows, `vars` {name}/{pct} (new state key; tests/test_recv_api.py STATE_KEYS, MESSAGES 21 -> 23).
- [x] 5. Keys `shell.rx_msg_playback` ({name}), `shell.rx_msg_playback_copy` ({pct}) in 14 languages, shell.html synced;
      the tab's `rxText` passes `s.vars` to `ggl.t`. Spec hiddenimports + `gui.recv.playback`. Record stays live-only.
- [x] 6. `tests/test_recv_playback.py` 44 passed, 4 runs in a row (fixtures `tests/fixtures/recv_playback_full.txt`,
      `_exit.txt`: excerpts of the real captures). `pytest tests -q -k recv`: 354 passed, 2 skipped (commit faae1a75);
      test_gui_i18n + test_gui_spec_lane_modules + test_gui_contract: 65 passed. ruff: All checks passed.
      NEG OK twice: HEAD~1 session.py + api.py -> 5 failed; mutation of playback.py without the `..` check
      (dangling commit 350bc8f6 via neg_control) -> 2 failed (the `..` hostile paths).
      Not verified: no adb, no goggles (fakes only); real ffmpeg timing measured once on a test clip (first picture
      0.07 s), not on a goggles .MOV; the tab's JS change (`rxText` vars) not run in a browser.
- [ ] lead: live check (play a file in the Album: "copying NN%" then the same file on the PC in step; pause, seek,
      end holds the last frame, BACK -> live picture returns).

## Service mode on Start (worker 18.12, from 22957fdd)

Goal (lead): after the goggles are switched on, the tab's Start gives the picture with no hands in the goggles' menu.
- [x] 1. `gui/recv/api.py`: `normal_goggles()` (Windows; `analog.usb_facts(usb_census(winpnp.usb_nodes()))` + DJI
      Assistant process list; nothing sent) and `reach_service(bus, total_s)` (`analog.pinned(bus)` +
      `sl.reach_within(adb, 1, {'close_assistant': False}, 90, total_s=90)`). `start()`: 'live', not in service mode,
      not busy, one Goggles 3 in normal mode -> thread `recv-service-mode`, answer `shell.rx_msg_service_mode` at once;
      `_Hold` claims "receiving" meanwhile (gui/stream.py refuses a PC -> goggles start); state() shows the message,
      can_start false; then adb session, or one run-log line + `_network_first()` + UDP; a start that did not begin is
      kept in `_late` for state() until the next Start. Two goggles / tinkerglass / Assistant open / e3t name / list
      unreadable: one run-log line, the old path at once. None found: the old path, no line. darwin: never looked at.
- [x] 2. `shramko_goggles_link.py`: `REACH_DEADLINE['until']` + `reach_total()` at the top of every round of
      `reach_service_mode` (no-op unless set); `reach_within(..., total_s=None)` sets and clears it. Limit 90 s =
      `deploy_goggles3.REACH_AGAIN_S` (the stream's reconnect limit for the same reach; covers the first-attach minute).
- [x] 3. Key `shell.rx_msg_service_mode` in 14 languages ("Switching the goggles to service mode (until they are
      switched off)..."; "ready" is banned by the tab's CLAIMS pin), shell.html synced (`scripts/sync_shell_i18n.py`);
      MESSAGES pin 23 -> 24 (`tests/test_recv_api.py`); conftest autouse fakes `api.normal_goggles` / `api.reach_service`.
- [x] 4. `tests/test_recv_service_reach.py` 13 passed. `pytest tests -q -k "recv or i18n or spec"`: 452 passed,
      14 skipped, 1 failed = `test_bridge_bundle::test_spec_bundles_only...` (the spec's FFmpeg pin needs SHRAMKO_FFMPEG
      = the pinned build; packaging untouched). ruff on changed files: All checks passed. RECEIVER-DESIGN.md paragraph.
      NEG OK: mutation without the reach (`found = None`, dangling commit 10d11be1 via neg_control) -> 7 failed.
      Not verified: no goggles, no USB, no adb (fakes only); the real PnP read (`normal_goggles`) and the 90 s bound
      on live goggles; the reach's own say() lines in the window during the step.
- [ ] lead: live check (goggles just switched on, normal mode: Start -> "Switching ... service mode" -> picture with the
      tile switched on by the program; DJI Assistant 2 open -> network path, run-log line; goggles off but charging ->
      network path after 90 s at most).

- [x] Spec relay block 18.12: the relay pin check moved out of `# --- goggles-bridge ---` into its own
      `# --- goggles-recv relay (begin/end) ---` block right after it (same order, same `ANALOG_DATAS +=`; imports
      hashlib/os/re itself), so tests/test_bridge_bundle.py no longer needs a built relay. tests/test_recv_relay_spec.py
      4 passed (pinned -> in datas; other bytes / missing -> SystemExit naming build.sh). NEG OK: block accepting any
      file (dangling 705215be) -> 1 failed; old spec (HEAD 43032299) -> bridge test SystemExit. `-k "spec or bundle or
      relay or recv or mac"`: 688 passed, 2 skipped; the 14 other spec-reading test files: 339 passed. Not verified: a real PyInstaller build.

- [x] Review 18.12 fixA (lane/181-fixA, d64efeb6): item 1 Stop / `_close` during Start's service-mode step set a cancel
      flag under the lock; `_reach_run` checks it after reach_service, around the network step and `_begin` checks it
      under the lock (no source, relay copy, tile or network step; state() idle; Start refused until the step ends;
      a new start() clears it; reach_service has no cancel hook, so up to 90 s). Item 2 start() needs
      `opts['consent'] is True`, else `shell.rx_msg_consent_needed` (MESSAGES 25; text from worker B, pending set in
      the test) and nothing changes; existing start() calls in 5 test files pass consent. Item 5 `Program._exit_stop`
      calls `host.receive_closing(desktop)` in an outer finally. Tests tests/test_recv_reach_cancel_consent.py 21,
      tests/test_gui_exit_receive_close.py 7; touched files 111 passed; `-k "recv or host or exit"` 613 passed,
      3 skipped; ruff clean. NEG OK: old api.py (item 1: 9 failed 8 errors; item 2: 11 failed 7 errors), mutation
      without the `_begin` lock check -> 1 failed, `_cancelled` always False -> 6 failed, old host.py -> 6 failed 1 passed.

- [x] Review 3ef20ed0 (verdict FIX, 19.12): 1. `UdpLiveSource` (OTG) gets `waiting_key`/`waiting_detail`: nothing at
      all from the goggles for `OTG_ANSWER_S` = 15 s -> `shell.rx_msg_goggles_silent` (new key, 14 languages, MESSAGES
      28) with the reason (host:port, this PC's side, refused N times or no reply) and one run-log line; the request
      still goes every second; confirmed without video for 4 s -> `tile_off`. 15 s is measured: worst request-to-first-
      unit 4.31 s on 18.12 (evidence `U:/Temp/goggles-video/181/train/g8-59c2805/otg-limit-source.txt`). 2. Stop: the
      driver prompt's wait in `setup_winusb` ends on Stop (`winpnp.run_elevated(cancel=)`, `_cancellable`; the prompt
      and a Yes in it stay Windows'); `reach_stopped()` right after `detect()`; a check after `find_adb` in
      `api.reach_service`. Not cancelled, said in `rx_msg_service_stopping`: a detect() already running (up to ~17 s)
      and the USB network step's prompt (`netsetup`, ~2 min). 3. `rx_msg_fallback`: the goggles' screen over OTG,
      without the Album videos. 4. `feedback._ids`: padded `adb devices -l` rows, lower-case serials next to an adb
      state, values after a serial key, `adb -s <serial>`. Tests `tests/test_recv_review_3ef20ed0_fixes.py` 35 passed;
      targeted 1405 passed, 12 skipped; NEG 15/15 (each fix reverted alone fails its test); G1 G2 G5 G6 LINKS PASS;
      no G4 on the lane (the train runs it). Not verified: live OTG with an ephemeral port (G8 list), a real UAC prompt.

- [x] Lead 39, 19.12 (B1): silent goggles named as switched off, only charging. `reach_total(silent_since)`: the reach
      loop's own silent branch (on USB, detect() without handshake_ok) makes the tab's time limit end with
      `REACH_SILENT_TEXT` ("the goggles are on USB but silent for N s: most likely switched off, only charging; switch
      them on (if they are on, switch them off and on again)"), shown as rx_msg_fallback {why}; goggles that answer keep
      the old text. `rx_msg_goggles_silent` (14 languages) and the OTG detail name switched-off charging goggles. Tests
      +6 in tests/test_recv_review_3ef20ed0_fixes.py (40); NEG 4/4; targeted 3343 passed, 15 skipped; G1 G2 G5 G6 LINKS.

- [x] Review aba57bae (lead 39, 19.12), FIX list. 1. Goggles switched off, only charging: the launcher's silent
      detection sets the step's `silent` flag (`reach_silent`, REACH_DEADLINE 'silent') at the moment its console says
      "most likely switched off and only charging" (SILENT_HINT_S), cleared when they answer or leave USB; the tab shows
      `shell.rx_msg_goggles_off` (14 languages) from then on, and a step that ends with the flag set takes no OTG path
      and no network step (no administrator prompt): idle with goggles_off and the reason. 2. Test that a Stop set
      before the prompt never starts it (winpnp `_cancellable` entry check). 3. The scrubber keeps a leading HH:MM:SS.
      4. Serials in a Python argv list and lone lower-case hex serials (13-20 characters) are hashed; commit hashes,
      SHA-256 and UUIDs stay. 5. Mac: `service_mode.reach(on_silent=)` -> gl_receive `receive` line `goggles_off`,
      the run ends with message goggles_off and no RNDIS path; ReceiveTab.swift shows its own goggles-off text
      (preparing and error) and an OTG "no answer" text (waiting_picture + goggles_silent), English and German.
      Tests tests/test_recv_review_aba57bae_fixes.py (35) and mac-app/backend/tests/test_gl_receive.py (+4);
      targeted 1439 passed, 4 skipped; Mac backend 177 passed, 6 skipped; NEG 23/23 (each part reverted alone fails
      its test); G1 G2 G5 G6 LINKS PASS; no G4 on the lane. Not verified: the Swift build (no Mac here), live goggles.
- [x] Review 607a6495 (lead 39, 19.12), FIX. Items 1, 3, 4, 5 were already in 7861a8b7: the goggles-off reason
      comes from the launcher's own silent detection (SILENT_HINT_S, about 25 s), and the step then takes no OTG
      path and no prompt. Item 2: tests/test_recv_review_3ef20ed0_fixes.py's Stop-before-prompt check could not fail
      (pytest.fail ran in the elevation thread and only warned). The prompt stand-in now writes to a list the main
      thread reads. With winpnp._cancellable's entry check removed, it fails; restored, the file passes 40.
      The bench wake script (outside the repo) got W1–W5 the same day.
- [x] For 1.8.2 (branch wip/182-recv-tests, not in train 181), from review 7861a8b7 (SHIP): tests for its three
      surviving mutants: Start clears the old goggles-off flag (api.py), Stop after the Mac goggles-off hint is the
      old Stop (gl_receive.py), a 12-character hex word without a label is not a serial (feedback.py). F5: the
      step's time limit says "switched off" only after SILENT_HINT_S of silence, the threshold of the flag, so an OTG
      reason never says it (shramko_goggles_link.py reach_total). Tests tests/test_recv_review_7861a8b7_fixes.py (10)
      and test_gl_receive.py (+1). NEG: each of the four fixes reverted alone fails its tests.

## Cost notes
- Most turns: reading the surrounding contracts (jsapi, host, stream, spec tests) before writing; the spec/contract
  tests that pin NAMESPACES and hiddenimports were found only by grepping. A line in docs/agent-map.md naming
  "adding a jsapi namespace = also tests/test_gui_contract.py PLANNED + spec hiddenimports" would have saved two turns.
- Fixes worker 18.12: most turns went to the flake (reading usbnet's threads, a stress run that did not reproduce
  it); the cause showed up only in an old scratchpad mutation script. Cheaper: workers sharing a worktree write in the
  status file when they rewrite source files on disk (mutation runs), and keep the log of any failed run.
- Screen Cast source 18.12: most turns went to reading upstream (README, bridge.h, wire.ts, cast.ts, link.c for the
  launch codes) and the existing transport (tg_usb, tg_wire, goggles_link) before writing; one extra run because a
  test elsewhere built ReceiveApi without faking the new USB look. Cheaper: a line in docs/agent-map.md for
  "tinkerglass control link client = eyepiece-pc/goggles_link.ControlClient, fake = tests/fake_tg_bridge.FakeControlPipe",
  and grep tests for `ReceiveApi(` before adding a default that reads hardware.
- G6 binary fix 18.12: cheap (about 10 turns); one wasted scanner run because `--diff origin/main...HEAD` reads commits
  only, so commit before scanning. Cheaper: build test fixtures from text from the start (G6 refuses new binaries).
- Service mode adb 18.12: about 25 turns; most went to reading api/session/source and the test pins (MESSAGES count, steps regex, conftest guards) before writing, and two reruns for test expectations (fake rm args, accented "Álbum"). Cheaper: an agent-map line "ReceiveApi defaults that touch hardware need a conftest autouse fake; tab texts pinned by test_gui_181_recv_steps/live1812".
- Recording no-IDR 18.12: about 25 turns; most went to finding where the tab texts are pinned (live1812 CHECKING, u167 CLAIMS, shell.html data-i18n defaults that sync_shell_i18n.py does not touch). Cheaper: sync_shell_i18n.py also rewriting the data-i18n default texts, and an agent-map line naming the text pins of the recv tab.
- Share tile switch 18.12: about 20 turns; the extra ones went to finding that a new gui/recv module must also be in the spec's hiddenimports (test_gui_spec_lane_modules) and that the relay tests' FakeAdb pins the shell verbs, so the switch had to default off for a test's own `find`. Cheaper: an agent-map line "new gui/recv/*.py = add to packaging spec hiddenimports; AdbLiveSource shell calls are pinned by test_recv_adb_relay._only_tmp_writes".
- Album playback 18.12: about 30 turns; most went to reading api/session/source/preview and the tab's JS to find where
  a message with {name} could reach the page (rxText had no vars), and three test-side fixes (a stall in a test that
  skipped positions, a progress fake). Cheaper: an agent-map line "recv tab state pins = tests/test_recv_api.py
  STATE_KEYS + MESSAGES count; page text = shell.html rxText", and a neg_control `--mutate file:old:new` option (a
  mutation needed a hand-built dangling commit).
- Relay ack-first 18.12: about 10 turns, cheap; the only extra turn was a 121-char line found after the first build (rebuild to confirm the same hash). Cheaper: a C line-length check in build.sh, and the brief already naming the pin file and tests.
- Service mode on Start 18.12: about 25 turns; most went to reading reach_service_mode's branches for a bound (no cancel hook; off-but-charging goggles wait for ever), and one rerun for the tab's CLAIMS pin ("ready" banned). Cheaper: an agent-map line "recv tab English texts: CLAIMS in tests/test_gui_181_recv_tab.py and u167".
- Review 18.12 fixA: about 25 turns; most went to finding every api.start() caller in 5 test files and the waits of the old-code consent NEG (each old start runs a 10 s fake reach: 2 min). Cheaper: neg_control --mutate (used `git stash create` for dangling mutation commits) and an agent-map line "recv start() callers: tests/test_recv_{api,service_reach,adb_relay,mac_source,screencast}.py".
- Spec relay block 18.12: about 10 turns, cheap; the only extra step was a hand-built dangling commit for the mutation NEG. Cheaper: neg_control --mutate file:old:new.
- Status 18.12 review fixes C (lane/181-fixC, d58c0406): item 3 AdbLiveSource.close() runs `rm -f /data/local/tmp/ggl_lvrelay /data/local/tmp/ggl_lvrelay.tmp` after the relay ended and the tile went back (also on a failed relay start), a failed push removes the .tmp, rm failures are a log line; item 4 share_switch reads the test_binder menu (MENU_COMMAND, in COMMANDS) before any 9/8 and needs exactly "8: set param" + "9: get param"; item 6b preview token test without ffmpeg. Tests: -k "recv or relay or share or mac" 667 passed 2 skipped; NEG OK for 3 (old source.py), 4 (menu check mutated to True), 6b (token check removed).
- Review fixes C 18.12: about 30 turns; most went to existing tests that pin exact adb call lists and the 3-command tuple (5 files to update before the new tests), and hand-built mutation commits for the NEGs (a scratch mutref.py). Cheaper: neg_control --mutate file:old:new, and an agent-map line "AdbLiveSource shell calls are pinned in test_recv_adb_relay, test_recv_share_switch FakeGoggles and mac-app/backend/tests/test_gl_receive FakeServiceGoggles".
- [x] 181-fixB 18.12 (review HIGH 2, LOW 6a; branch lane/181-fixB, d49da9a9): the tab's first Start of a window opens the consent card `#rx-consent` (anacard + anaconsent tick, Agree disabled until ticked, Cancel/Escape call nothing, focus on the tick); only `rxStart()` calls `receive.start`, always with `consent: true`; the yes lives in `rxAgreed` (this window only); Stop never asks; `shell.rx_msg_consent_needed` (backend refusal, worker A) shows and makes the next Start ask again. `shell.rx_lead` names only what was seen live (menus, Album, videos from the goggles' card, analog view). 8 new keys + new rx_lead in 14 languages, English table synced. Tests `tests/test_gui_181_recv_tab.py` 16 passed; NEG OK twice (old shell.html; mutant with the card but Start calling start directly: 3 failed); `-k "i18n or gui or shell or recv"` 1676 passed, 6 skipped. Open: with the tinkerglass Screen Cast source the card still names the Live View changes (nothing of them happens there); needs worker A's rule on whether screencast starts need consent.
- 181-fixB 18.12 cost: about 25 turns; most went to finding which "confirm" the brief meant (the Analog panel has a tick card, the page also has the #ask dialog) and to the long one-line i18n table that floods grep output. Cheaper: an agent-map line "consent pattern = anacard + anaconsent in shell.html; grep shell.html with -v '^570:' (inline table)", and neg_control --mutate file:old:new (the mutation NEG again needed a hand-built dangling commit).
