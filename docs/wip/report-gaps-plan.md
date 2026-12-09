# "Report a problem": how it works now and what is missing

Status: plan, written 2026-12-09 on branch wip/report-gaps (from origin/main 4c45d00). The safe first part is in the
same branch (see the end). Hub side read in the site repo (api/server.py, tools/reports/pull.py), read only.
Trigger: the owner's DeoVR report of 09.12 (1.6.6, the 360 window closed after a click on the site logo); the report
said only `web360: stopped ('NoneType' object is not subscriptable)`, with no time and no place (fixed in PR #246).

## How it works today

- Collection: `feedback.collect()` (orchestrator/feedback.py:475-519) builds a Bundle from ONE log file plus
  in-memory data, splits it into consent groups 1-4 (`GROUPS`, `GROUP_KEYS`, feedback.py:54-66); group 5 is the
  note and the e-mail. Groups 1-3 are ticked by default, 4 and 5 never (feedback.py:67).
- Launcher hook: `report_build()` (shramko_goggles_link.py:2022-2052) adds the timeline, the foreground samples
  and the goggles end state. The window calls it through gui/report.py:48-56 with the session's options.
- Preview and consent: every change writes a new preview file (feedback.py:580-585); the window shows its exact
  text and SHA-256 (gui/ui/screens/report.html:113-119). Send posts the bytes of that file and nothing else
  (feedback.py:795-807, gui/report.py:106-121). The one window checkbox toggles groups 1-3 together and can only
  untick 4, never tick it (report.html:121-126). So group 4 never leaves from the window, only from the console.
- Transport: gzip POST to /api/app-report, 15 s, 512 KB wire / 4 MB inflated (feedback.py:39-46, 678-712);
  network or 5xx keeps it in a queue of 3 for the next start (feedback.py:720-736).
- Hub: keeps only the keys of the ticked groups (`APP_GROUP_KEYS` server.py:1031, `clean_app_diagnostics`
  server.py:1122), stores reports/app/A-YYYYMMDD-NNNN.json (server.py:990-1003). A new top-level key is dropped
  silently; new sub-keys inside `run` and `pc` pass without a hub change.

## Gaps

1. **Logs of previous runs.**
   Today: one log per process start, the folder keeps 20 (`start_log`, shramko_goggles_link.py:78-86). A report
   carries `runLog` (this run) and `prevLog` only when the run before ended with `trouble` (feedback.py:489-491);
   an unclean previous run is reported as its own report with that log as `runLog` (gui/report.py:51-52).
   A clean previous run, or two runs back, is never included. Cap: full log up to 2 MB, else first 500 + last
   5000 lines, 30,000 lines, 1000 chars a line (feedback.py:46-50, 352-362); `fit()` halves logs until 512 KB
   gzip (feedback.py:606-620). Missing: partly.
   Change: optional `olderLogs` = the 2 newest other run-*.log, each its last 2000 lines, in group 1 with its own
   sub-choice; `fit()` cuts it first. The hub must add the key to APP_GROUP_KEYS group 1, or it is dropped.
   SAFE (preview + Send), needs a hub deploy.
2. **"It just happened" mark.**
   Today: the build time is only in the preview file name (`Report.stamp`, feedback.py:545); the body has no time
   (feedback.py:569-575) and log lines have no wall-clock prefix (`log_only`, shramko_goggles_link.py:127-136).
   Missing: yes.
   Change: `reportedAt` (local time with UTC offset), `logStart` (from the log name), `secondsIntoRun` inside
   `diagnostics.run`, plus one log line `report: built at HH:MM:SS` when the report is opened. `run` is a dict
   scrubbed by `_app_scrub` (server.py:1084): new sub-keys pass with no hub change. SAFE.
3. **Capture window and focus.**
   Today: capture is a whole monitor (ddagrab/gdigrab, eyepiece_pc.py:66-76), not a window. The foreground
   sampler runs only during a stream, every 3 s, ring 200 = 10 min (foreground.py:27-28,
   shramko_goggles_link.py:2132-2147); exe base name, full screen, display mode, never a title
   (foreground.py:64-118, feedback.py:280-283); only group 4, which the window never sends.
   In the log already: web360 browser missing / not started / window closed (session.py:453, 612;
   eyepiece_pc.py:2904, 2921), full screen closed (session.py:666-667), the DeoVR full-screen hint (session.py:841).
   Not logged: foreground changes with a time, the browser exit code at window close, full screen ON, which
   monitor the window is on.
   Change A: a second window checkbox "Program in front" for group 4, off by default. SAFE.
   Change B: log each foreground exe change and full-screen flip during the stream (exe base name only). This
   moves exe names into the default-ticked group 1. NEEDS-DECISION.
4. **Windows crash entries.**
   Today: nothing reads the event log or WER. Missing: yes. (For the 09.12 DeoVR case the event log was read by
   hand: 0 events 1000/1002, the program closed the window itself.)
   Change: at build time read Application events 1000/1001/1002 of the last 6 h, only chrome.exe, msedge.exe,
   ffmpeg.exe or our exe; keep exe name, faulting module base name, exception code, event id, time (no paths, no
   WER bucket text). Under `pc.crashes` (group 2; passes the hub). Read only, shown in the preview. SAFE, with a
   test that a path in the event never reaches the body.
5. **Versions, settings, hardware.**
   Today: `run` = version, build, options (--preset, --monitor, --web360 ...), exit class (feedback.py:509);
   `pc.lines` = Windows, Processor, Graphics (shramko_goggles_link.py:1414-1420), Encoder / "Streaming with"
   (eyepiece_pc.py:3347); `pc` facts = display modes WxH@Hz, GPU max temperature and load, only if a stream ran
   (shramko_goggles_link.py:2038-2042); `usb` = DJI driver lines; `goggles` = model + firmware from the log
   (feedback.py:500-501) plus end-state reads.
   Missing: the ffmpeg version (read at eyepiece_pc.py:818, not logged), browser name and version (browser.py:315
   fetches /json/version and drops it), displays and refresh when no stream ran, GPU driver version.
   Change: log `ffmpeg version X` once and `web360: browser <exe> <version>` from the answer already fetched;
   a monitor list line at start. SAFE.
6. **Screenshot.**
   Today: none; the window promises "no screenshots" (report.html:67). JSON-only body, no hub key or budget for an
   image (512 KB wire, server.py:1007); an image cannot be scrubbed like text.
   Change: its own opt-in tick, image shown in the preview, downscaled JPEG under ~150 KB base64, new hub key and
   retention rule, new privacy text. NEEDS-DECISION.
7. **Does it reach the developer, how fast.**
   Today: the person sees "Sent. Report A-... If you open an issue, quote this number" (feedback.py:656-666) or
   "saved, goes out next time". Telegram gets only a count line, at most one per 15 min, no id (server.py:1023,
   1384-1394). Reports reach the owner's PC only when `pull.py pull` is run by hand over SSH (pull.py:1-27); the
   inbox held 89 A- files on 09.12. The hub's `delivered` flag (server.py:4803) is ignored by the client.
   Change A (client text): "Sent as A-... . A person reads every report; if you left an e-mail we answer there."
   SAFE. Change B (hub): report ids (tokens, no text) in the Telegram count line. SAFE, hub repo.
   Change C: a scheduled pull on the owner's PC. NEEDS-DECISION.

Rule for every change: nothing leaves the PC without the preview and the Send button.

## Safe first PR (this branch)

1. Gap 2: `reportedAt`, `logStart`, `secondsIntoRun` in `diagnostics.run` + the `report: built at` log line.
2. Gap 5: log the ffmpeg version and the web360 browser exe and version.
3. Gap 7A: the after-Send text says who reads it and how an answer comes.
(Already in PR #246: `web360: stopped (...)` names the error type and the file:line it came from.)

Done on this branch (2026-12-09), tests `tests/test_report_time_versions.py`:
- [x] 1: `feedback.run_times()` / `built_line()`, `collect(now=)`; the window's `ReportApi._mark_built()` (gui/report.py)
  writes the line with `log_only(mark=False)`. The console build adds the three keys but writes no log line.
- [x] 2: `eyepiece_pc.FFMPEG_BUILD` filled by `size_lines_supported()` (no new ffmpeg call), printed once per
  process by `session()`, so only in `--web360` runs with NVENC/libx264 (where the version is read today);
  `web360.browser.browser_line()` from `Browser.version_info` (the start's /json/version), said by `_launch()`.
- [x] 3: `SendResult.text` for `sent` (feedback.py); the window shows that text as is (it is not in gui/ui/i18n,
  so it stays English in every language, as before).
Not verified: the hub keeping the new `run` sub-keys (read in the plan, not run). Pre-existing failure, also on
9d6c86a: `test_web360_session.py::test_youtube_page_ad_wait_fullscreen_latency_keys_recentre` (frame_ms 7.6 < 10 on
this laptop's headless browser).

Cost notes: most turns went to tracing where each text and version is printed (feedback.py vs gui i18n, `--quiet`
hiding eyepiece prints in the launcher); file:line refs for the print sites in this plan would have saved ~4 turns.

## Next, safe but separate

- Gap 3A: a second window checkbox so group 4 can be sent (off by default): a window change, its own live check.
- Gap 1: older logs (needs a hub deploy). Gap 4: crash entries (needs a review of the event filter).

## Needs a decision

1. Gap 3B: foreground changes as log lines (exe names from group 4 into the default-ticked group 1).
2. Gap 6: screenshot with its own tick, preview, hub key, privacy text.
3. Gap 7C: scheduled pull and a per-report notification.

Not checked here: whether the launcher writes the Memory/Power lines the regex looks for, and how many logs a few
sessions in one program window create.
