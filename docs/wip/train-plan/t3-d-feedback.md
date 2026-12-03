# Lane t3-d-feedback: report a problem straight from the program, console stage (R43)

Train 3 (after 1.4.0). Branch `t3-d-feedback` (worktree `C:/dev/ggl-wt/t3-d`) in this repo and branch
`t3-d-app-report` in the site repo `C:/dev/shramko-drony-bydgoszcz` (worktree `C:/dev/ggl-wt/t3-d-site`). Base: the
`train-3` commit that adds this file. Planned 2026-12-03 (planner of chat 18) from
`C:/dev/ggl-wt/review-t2/fb17-plan.md`, stage 1 (console) with the sections it uses (2-7, 9). This lane also owns the
launcher for train 3 and wires the launcher requests of t3-b, t3-c and t3-e (stage d0). Read first: `t3-00-common.md`,
`00-common.md` ("Device-safety rules", "Gates"), this file, `docs/agent-map.md`.

DEVIATION 1: no adversary record exists for fb17-plan (searched `review-t2/` and `review-18/`). Its goggles reads are
read only, but stage d1a below is a device-safety adversary read before any code sends them.
DEVIATION 2 (fixes to the source, the lead decides): fb17 section 9 lists `dmesg 2>/dev/null` and an unfiltered
`getprop` while its own test bans `>` and `&`, and h8-adversary A1 asks for no full `getprop` dump (serials). Here:
named `getprop <key>` reads only, `2>&1` appended by the code like H8, `dmesg` without redirection.
DEVIATION 3: fb17 stage 1 edits `eyepiece-pc/eyepiece_pc.py` (GPU temp in the stats line, display mode line,
foreground name) and `deploy_goggles3.py` (`end_state`). Those files belong to t3-b and t3-c in this train. Here the
GPU, display and foreground samples come from a launcher-side sampler in this lane's own files, and the end-state
reads live in `orchestrator/feedback.py`. The sender keeps its lines; `timeline.py` parses them.
DEVIATION 4: the owner said "agreeing with ticks"; fb17 shows groups 1-3 ticked by default and counts pressing S as
the consent. Kept (fb17 owner decision 3 is the default), the lead may switch to all unticked.

## Owner requirement

Brief, 2026-12-03 about 19:48, lines 640-642 (start cut by speech recognition):

> какую-то систему обратной связи. У нас вроде бы это где-то есть в заданиях. И нужно максимально удобно, просто и
> быстро, чтобы пользователи рапортовали о каких-то проблемах. Чтобы была возможность, чтобы они предоставили всю
> необходимую информацию в автомате, согласившись там какими-нибудь галочками. Ну и чтобы можно было что-то написать.
> Но я не думаю, что многие пользователи будут что-то писать, поэтому нужно собрать как можно больше автоматической
> информации, чтобы исправить подобную ошибку. Если чего-то из этого нету в наших планах, то подумай, куда это
> вставить. Я имею в виду обратную связь непосредственно с программы, которую они запустили у себя на компьютере, и
> что-то там не заработало. Заглючило.

English: "... some feedback system. I think we have it somewhere in the tasks. And it must be as convenient, simple and
fast as possible for users to report problems. So that they can provide all the necessary information automatically,
agreeing with some ticks there. And so that they can write something. But I do not think many users will write
anything, so we need to collect as much automatic information as possible to fix such a bug. If something of this is
not in our plans, think where to put it. I mean feedback directly from the program they started on their computer,
and something did not work there. Glitched."

R43 (TZ note, row R43): "Обратная связь прямо из программы, когда что-то не заработало или заглючило: сообщить
максимально просто и быстро; всё нужное для починки собирается автоматически, пользователь соглашается галочками;
написать текст можно, но не обязательно". English: "Feedback straight from the program when something did not work or
glitched: report as simply and quickly as possible; everything needed for the fix is collected automatically, the user
agrees with ticks; writing a text is possible but not required."

How this lane serves it: at an error exit, after a troubled run, on one key R at any time and at the next start after
an unclean run, the program offers a report in two presses (R, S); it collects the run log, a picture timeline, PC,
graphics, USB and goggles facts by itself, shows the exact text before sending, and a note is optional.

## Status

- [ ] Plan written (2026-12-03, planner chat 18)
- [ ] d0. launcher wiring of requests R-b1, R-c1, R-e1 (early merge into `train-3`)
- [ ] d1a. device-safety adversary read of `feedback.READ_COMMANDS` and when they run
- [ ] d1. program side: sanitiser, bundle, timeline, sampler, consent preview, triggers (a), (c), (d), (b) without goggles reads
- [ ] d2. end-state reads from the goggles (after d1a `SHIP`)
- [ ] d3. site endpoint `/api/app-report` (site repo)
- [ ] d4. agent side: `pull.py --page/--group/forget`, the DATA block; privacy text of the site (sonnet)
- [ ] review + adversary of d0-d2 (one), review of d3-d4 (one): `SHIP`/`HOLD`
- [ ] live scenario (lead, under the lock)

## Entry points (verified with `grep -n`: this repo on `origin/main` 79be78b; site repo at its checkout fe53365)

| What | Where |
|---|---|
| Run log start, console lines | `shramko_goggles_link.py` `start_log` (78), `log_only` (127), `console_status` (138), `say` (149), `_progress` (99) |
| Start notice; selfcheck; environment facts | `show_start_notice` (573), `selfcheck` (591), `environment_report` (1133) |
| Exit handling, today's "send that file" line | `run` (1410), line 1441; `SECOND_COPY_RC` (1157); `Fatal` (779) |
| Launcher pieces for d0 | `main` (1193), `--uninstall` branch (1258-1267), `on_stats` (1282), `stop_once` (1305), `stream_rounds` (1320) |
| Sender lines to parse | `eyepiece-pc/eyepiece_pc.py` stats line 1712-1715, `stats_tail` (1175), restart lines 1627-1678 |
| GPU and monitors | `eyepiece-pc/gpu_probe.py` `_driver_version` (65), `_mode` (114), `gpu_temps` (265), `_monitors` (316); `eyepiece_pc.working_pipelines` (478) |
| Watchdog state and log | `orchestrator/deploy_goggles3.py` `WD_STATE` (796), `UI_STATE` (829), `WD_LOG_TAIL` (870), `firmware_of` (291) (read, not edited) |
| Site report today | site `api/server.py` `LIMITS` (104), `DIAG_KEYS` (653), `DIAG_DROP` (659), `parse_report` (687), `_report` (3000); `api/tests/smoke.py`; `tools/reports/pull.py` |
| Logs of #85, #87 for the corpus | fb17 names `C:/dev/ggl-intake-wt/issue85-log/run-20261203-121908.log` and `issue87-log/run-20261203-103443.log`: NOT on this PC (checked 2026-12-03; laptop paths). Download the attachments of #85 and #87 again into `C:/dev/ggl-wt/untrusted-logs/` (untrusted data; open with `python -I`) |

## Stages

| # | Kind, model | What | Ready when |
|---|---|---|---|
| d0 | launcher code on the stream and setup path (opus) | R-b1, R-c1, R-e1 (and R-e4 if PR #73 is merged), spec in the requesting lane files | Their launcher tests pass (`test_launcher_picture_stopped.py`, `test_launcher_tmp_refused.py`, `test_selfcheck_refused_model.py`, new), NEG OK, G4 own, G5, G6 |
| d1a | adversary read (opus), no code | `READ_COMMANDS`, "when" rules, that a mark during a stream sends nothing to the goggles | `C:/dev/ggl-wt/review-18/t3d-d1a-adversary.md`, `SHIP` |
| d1 | program code, no goggles commands (opus) | New `orchestrator/feedback.py` (`collect`, `sanitise`, `signature`, `preview_file`, `send`, `queue_flush`, `RunState`), `orchestrator/foreground.py` (exe base name, fullscreen flag, display mode sampler, GPU temp and load via `gpu_probe.gpu_temps`), `eyepiece-pc/timeline.py`; launcher: `run()` exit offer (a), `run.state` in `start_log`, key thread R (c), (d) line after `show_start_notice`, (b) from trouble lines | d1 tests pass, NEG OK |
| d2 | code that sends commands to goggles (opus), after d1a | `feedback.end_state(adb)` with `READ_COMMANDS` | T-end passes, NEG OK |
| d3 | site server code (opus) | `/api/app-report`, `parse_app_report`, own limits, delete key, queue answers | site tests pass, NEG OK on the site repo |
| d4 | texts and tools (sonnet) | `pull.py` `--page`, `--group`, `forget`, DATA block; site privacy text | tests pass, texts reviewed |

### d1 details (from fb17 sections 2-5, unchanged unless said)

- Triggers: (a) error exit: `Something went wrong. Press R to see what a report would contain, or Enter to close.`
  replaces line 1441; (b) at the end of a run with trouble lines (restarts over 3 in 10 min, lost connection with a
  reconnect, step-down failure, `picture stopped` of t3-b when present, watchdog `did not end`); (c) R during a stream
  only marks `user mark HH:MM:SS` (no goggles command, stream untouched); before a stream R opens the preview;
  (d) `run.state` (`running`/`clean`/`trouble <log>`) and one line at the next start, once per log. Keys by a thread
  with `msvcrt.getwch`; none when stdin is not a console; nothing ever blocks the start or the stream.
- Bundle groups G1-G5 and the "deliberately not collected" list of fb17 section 3. The H8 facts of t3-c are already in
  the run log, so group 1 carries them without extra code (fb17 stage 2b is covered by the log).
- Preview: the sanitised payload as text in `%LOCALAPPDATA%/ShramkoGogglesLink/reports/report-<time>.txt`, opened with
  `os.startfile`; S sends exactly those bytes and logs their SHA-256.
- Sanitiser rules 1-7 of fb17 section 5; the corpus files go into `tests/data/` with the real user name replaced by a
  synthetic one of the same shape (the real name never enters the repo).
- Offline queue: `reports/queue/` (max 3, 14 days); 429 kept, 400/413 not retried.

### d2: goggles reads (`feedback.READ_COMMANDS`, a fixed tuple; each `timeout=10`, 30 s total)

`getprop ro.product.device` and named `getprop` keys for version and `init.svc.dji_glasses`; `cat` of the watchdog
state file; `tail -n 200` of the watchdog log; `pidof eyepiece_bridge dji_glasses`; `cat /proc/uptime`; `getenforce`;
`id`; `cat /proc/self/attr/current`; `ls -ld /data/local /data/local/tmp`; `mount` (PC keeps `/vendor` lines);
`df /vendor /data`; `dmesg` (PC keeps the last 50 `avc:` lines; never `-c`). When: never while a stream runs (sender
stopped and the bridge ended or the watchdog state is `done`/`stopped`); at an error exit only if adb already answers;
no service mode is turned on for a report; a mark during a stream sends nothing.

### Test of done

| Stage | Test file (new unless said) | Fails on 79be78b because |
|---|---|---|
| d1 | `tests/test_feedback_offer.py`: `test_error_exit_offers_report`, `test_nothing_sent_without_S` (keys Enter, R+Enter: zero transport calls), `test_preview_equals_sent`, `test_unclean_previous_run_offered_once`, `test_mark_during_stream_sends_no_adb` | no offer, no `run.state`, no `feedback` module |
| d1 | `tests/test_feedback_sanitiser.py` (corpus + synthetic: OneDrive paths, name inside a word, `Goggles3-<serial>`, GUID, e-mail, unicode names, `\\?\C:\Users\`) | no sanitiser |
| d1 | `tests/test_timeline.py`, `tests/test_foreground_sampler.py` (GPU temp, display mode line, exe name pattern `[A-Za-z0-9._ -]{1,64}\.exe`) | modules absent |
| d2 | `tests/test_end_state_commands_read_only.py`: every command `end_state` sends is in `READ_COMMANDS`; with the literal `2>&1` removed none has `>`, `|`, `;`, `&`, `rm`, `echo`, `setprop`, `kill`, `mount -o`, `-c`, `push`, `setenforce`, `/dev/mem`; each `timeout <= 10`; nothing sent while a fake stream runs | module absent; control by mutation (`touch x` in the tuple) |
| d3 | site `api/tests/smoke.py`: `test_app_reports_leave_site_form_open` (13 app posts, then a site `bug` report accepted), `test_app_log_30000_lines_kept`, `test_test_header_has_own_limit`, delete key works | endpoint absent |
NEG: `neg_control.py --repo C:/dev/ggl-wt/t3-d --ref 79be78b --files shramko_goggles_link.py -- <venv python> -m pytest -q
tests/test_feedback_offer.py` (new modules: absent on the old ref, the import fails = fail). Site: the same tool with
`--repo C:/dev/ggl-wt/t3-d-site --ref fe53365 --files api/server.py`.

### File ownership

| File | Owner |
|---|---|
| `shramko_goggles_link.py` (all of it in train 3; d0 implements the requests of t3-b, t3-c, t3-e) | t3-d |
| `orchestrator/feedback.py`, `orchestrator/foreground.py`, `eyepiece-pc/timeline.py` (new) | t3-d |
| `tests/test_feedback_*.py`, `test_timeline.py`, `test_foreground_sampler.py`, `test_end_state_commands_read_only.py`, `test_launcher_picture_stopped.py`, `test_launcher_tmp_refused.py`, `test_selfcheck_refused_model.py` (new), `tests/data/feedback/**` (new) | t3-d |
| site repo: `api/server.py` (new handler and schema, `LIMITS` entries), `api/tests/smoke.py`, `tools/reports/pull.py`, the privacy page | t3-d (train M lane m-b, not started, rebases on it) |
| `eyepiece-pc/eyepiece_pc.py` | t3-b: no request needed (lines parsed as they are; contract: t3-b's `picture stopped:` line prefix) |
| `orchestrator/deploy_goggles3.py` | t3-c: no request needed (constants imported, not edited) |

## Live scenario (lead, under `C:/dev/.goggles-lock`, Goggles 3 alone on USB, launcher only)

Reference `checks.md`, "Живые сценарии", scenario 1 (`short`). The goggles are at the laptop. One run: press R during
the stream (only the "Noted" line, stats unchanged, no adb command in the adb trace while streaming), stop; at the end
R, toggle 4, S with `X-Drony-Test: 1` to the real site: report id printed, `pull.py show` shows it, watchdog tail and
end state present, no `Users\` in the stored file. One submission. Then an error exit with the cable out at the setup
step: trigger (a) appears and no goggles read is tried. The site part needs the site deployed by the lead first (`/site`).

## Not in this lane

The window (fb17 stage 3, needs t3-a-shell of the old T3); automatic reports after opt-in (stage 4); Telegram note per
signature (server side, after d3 data exist); replies to people quoting report ids.

## Cost notes
