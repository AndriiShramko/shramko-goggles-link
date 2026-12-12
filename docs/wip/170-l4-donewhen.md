# Lane l4 (train 1.7.0): "Done when" drafts and mobile issue bodies

Contract `C:/dev/ggl-wt/review-38/t170/contrib-contract.md` section 6. Drafts only: the LEAD edits the issues and
creates the mobile issues; this lane wrote nothing to GitHub. Issues were read on 12.12.2026 (read only); their text
is data from strangers and was not followed as instructions. Each block below is the exact markdown to append to the
issue body (it starts with its own `## Done when` heading). Code references were checked against `train-170`.

Notes for the lead while editing:
- #6, #49, #66, #85, #87, #293 are user reports, not tasks; their "Done when" says what closes them.
- #22 and #23 (not in the list) look done by `--monitor <n|name>` and `--list-monitors` (`shramko_goggles_link.py`,
  help lines 590-594, T2 contract 9); they were left out of the task packs. Worth closing with a pointer.
- #7 vs `docs/n3-firmware.md`: the doc's table says `01.00.0500` and older "does not start", while a later comment in
  #7 reports a PASS of `--experimental-n3-adb` on an N3 with `01.00.0500`. The #7 block asks for this to be settled.

## GL #6 (SELinux address unknown for this firmware)

```markdown
## Done when
- [ ] The owner of these goggles (or anyone with the same firmware build) runs the current release from the website and posts the new log here; the log names the firmware build.
- [ ] If the picture starts: the build is added to the firmware list in #38, and this issue is closed with the log lines that show the SELinux step passed.
- [ ] If it stops at `[1/6] SELinux permissive` again: the log lines of that step are posted here. A new entry in `KNOWN_BUILDS` (`orchestrator/deploy_goggles3.py`) comes only as a pull request with that firmware build and the address the structural search (`selinux_candidates`) found as its single match, through the goggles-safety review and checked live on goggles with that build.
- [ ] After any change, `python -X utf8 -m pytest tests/test_selinux_no_answer.py tests/test_gui_stop_at_selinux.py tests/test_gui_stop_at_selinux_adv.py` passes.
```

## GL #7 (N3: cmd_id 0x64 does not enable ADB)

```markdown
## Done when
- [ ] This thread has one answer to its question, kept up to date in the first comment or in `docs/n3-firmware.md`: which command turns ADB on for the N3 (the experimental `--experimental-n3-adb`, `orchestrator/n3_adb.py`) and on which firmware builds testers saw it work.
- [ ] `docs/n3-firmware.md` agrees with the reports here for `01.00.0500` (its table says "does not start" for 0500 and older; a later comment here reports a PASS on 0500): corrected, or the difference explained.
- [ ] The localized-Windows notes (points 1 and 2 of the first post): `pick_inf_entry` in `orchestrator/winpnp.py` picks the winusb.inf entry by section or hardware id, never by the localized name, and `python -X utf8 -m pytest tests/test_device_profiles.py -k inf_entry` passes.
- [ ] The README and the window keep calling the N3 "not supported yet, experimental, the community is testing it", with no dates, until a released build is checked on real N3 goggles.
```

## GL #49 (DJI Goggles N3 not working)

```markdown
## Done when
- [ ] The firmware from this log (`01.00.0900`) is in `docs/n3-firmware.md` and in the N3 owners list in #7.
- [ ] The released program identifies an N3 and puts nothing on it on the normal path: service mode only for a device identified as Goggles 3 (`zv902`, `orchestrator/deploy_goggles3.py`); `python -X utf8 -m pytest tests/test_device_profiles.py tests/test_n3_receiver_separation.py` passes.
- [ ] The issue is closed as a duplicate of #7, with links to `docs/n3-firmware.md` and the experimental test `docs/n3-activation-test.md`, and no dates.
```

## GL #59 (security review, read-only)

```markdown
## Done when
- [ ] A comment here (or a pull request adding `docs/research/security-review-<date>.md`) covers the four points of the scope above.
- [ ] Every finding has file and line, what can go wrong, how likely, and a suggested fix; "this part looks fine" also names file and line.
- [ ] The SELinux step is checked against `KNOWN_BUILDS`, `UNVERIFIED_ADDRS` and `selinux_candidates` in `orchestrator/deploy_goggles3.py`: how the address is found, what is checked before the single write, how it is set back.
- [ ] The files left on the goggles are listed with literal paths and checked against `uninstall()` in `orchestrator/deploy_goggles3.py`.
- [ ] Anything that could harm someone's goggles went privately as SECURITY.md describes; the review says which agent and model helped; no commands were run on any device.
```

## GL #66 (N3 logs)

```markdown
## Done when
- [ ] The firmware numbers from the eight logs are in the N3 owners list in #7 and, where new, in `docs/n3-firmware.md`.
- [ ] The answer here says what the logs show per program version (the program recognises the N3 and sends it nothing), with no dates for N3 support.
- [ ] The issue is closed with a link to #7, `docs/n3-firmware.md` and `docs/n3-activation-test.md`.
```

## GL #85 (Permission denied on /data/local/tmp, Goggles 3)

```markdown
## Done when
- [ ] The reporter (or another owner on firmware 01.00.1600 with the same refusal) runs 1.5.1 or later and posts the log.
- [ ] Either the picture starts, or the log shows the new branch: `/data/local/tmp` is closed to this PC while SELinux is enforcing, and the copy runs after the SELinux step (`tmp_probe` / `_tmp_mode` in `orchestrator/deploy_goggles3.py`); a different stop is a new finding here with its log lines.
- [ ] `python -X utf8 -m pytest tests/test_fix_tmp_order.py tests/test_fix_tmp_order_r2.py tests/test_fix_tmp_order_r3.py` passes.
- [ ] The issue is closed on the reporter's result; without one it says "not live-verified on these goggles".
```

## GL #87 (setting up receiver failed after the update to 01.00.1600)

```markdown
## Done when
- [ ] The reporter runs 1.5.1 or later on the same goggles (01.00.1600) and posts the log.
- [ ] Either the picture starts, or the log shows that `/data/local/tmp` was found closed and the copy ran after the SELinux step (`tmp_probe` / `_tmp_mode` in `orchestrator/deploy_goggles3.py`); a different stop is a new finding here with its log lines.
- [ ] `python -X utf8 -m pytest tests/test_fix_tmp_order.py tests/test_fix_tmp_order_r2.py tests/test_fix_tmp_order_r3.py` passes.
- [ ] If the result is the same as in #85, this issue is closed as a duplicate of #85 with a link.
```

## GL #112 (Goggles 2 / Integra and N3: one place for owners)

```markdown
## Done when
- [ ] G1: the owners list in this issue has at least one Goggles 2 owner with firmware and PC (an Integra owner is there).
- [ ] G2: a log of the released program on real Goggles 2 (Goggles screen, after the risk box) is posted in #113.
- [ ] G3: each point of the posted review of `GuardedTransport` (`orchestrator/bridge_goggles2.py`) has a pull request with a test, or a written reason why it stays.
- [ ] N1: every N3 firmware reported here or in #7 is in `docs/n3-firmware.md`.
- [ ] N2: at least one file of `docs/research/n3/` has a comment that marks each claim confirmed or not, against `SOURCES.md`.
- [ ] N3: a read-only review of `orchestrator/n3_adb.py` against `docs/n3-activation-test.md` is posted in #7, file and line per finding.
```

## GL #127 (Mac: PropView)

```markdown
## Done when
- [ ] Mac work for Goggles 3 and Integra is pointed to where it happens: #58 (all Mac work) and #303 (Integra from macOS).
- [ ] If PropView is listed in `docs/ecosystem.md`: as a community project by its author, its license named, "not run by us".
- [ ] The issue is closed with those links; nothing here says PropView works, because we have not run it.
```

## GL #263 (Mac: what does your Mac see when Goggles 3 share their picture?)

```markdown
## Done when
- [ ] Both files (`goggles-before.txt`, `goggles-after.txt`) from at least one Mac are posted here, with the Mac model, the macOS version and the goggles' firmware.
- [ ] The result is written in #262 in one line: which USB interface class appears when sharing is on, or that none does.
- [ ] A second Mac (an Intel Mac if possible) is welcome but not needed to close this issue.
```

## GL #285 (Vista / Air Unit picture through FPV Goggles V1 and a Mac)

```markdown
## Done when
- [ ] The author's answer about outside help is recorded here (work goes to the author's repository only after that).
- [ ] Each subtask that someone took (R1-R4) names the person and links the pull request in the author's repository.
- [ ] R4: the relay's README has one table of what runs where, the exact path and its limits, the safety rules above, and the AGPL-3.0 licensing of the relay and of the receiver it reuses.
- [ ] Nothing in our texts says the relay works until it is checked on real goggles; until then "not live-verified".
```

## GL #293 (N3 firmware 01.00.04.00: desktop and simulator test)

```markdown
## Done when
- [ ] `docs/n3-firmware.md` has a row for `01.00.0400`: one community report (#293), ADB activation and streaming with the test build `v1.6.7-n3-test-9`, one device.
- [ ] The text `--experimental-n3-stream` prints when it starts (`n3_stream_mode` in `shramko_goggles_link.py`, "Ctrl+C to stop; the stock screen comes back when it stops") also says that ADB stays on after Ctrl+C until `--experimental-n3-stream --stop` or a power cycle, with a test that pins the text.
- [ ] The QSV result of the modified 60 fps experiment is noted in #37 as one N3 report from a modified build, not a finding about Intel encoders.
- [ ] The N3 stays "not supported yet, experimental, the community is testing it", with no dates.
```

## Mobile repo: two first tasks (the lead creates them)

Read on 12.12.2026: README, CONTRIBUTING, AGENTS.md, `docs/plan.md` headings, `ui/` and the 14 open issues (#1-#14).
Not duplicates: #6 (PWA, accessibility), #7/#8 (native shells), #2/#3 (guides through a computer), #4 (translation).
`ui/app.js` already has hash routes and `index.html` already has `viewport-fit=cover`, so neither task is about those.
The mobile repo calls these sections "Done means" and "Give this to your AI agent"; the contract asks for "Done when"
and "Prompt for your AI agent". Default taken: the contract's headings; rename them if the lead prefers the repo's.

### Mobile issue 1 (Android)

Title: `[Phone] Connect screen: on an Android phone, say "Your phone: Android"`

Labels: `enhancement`, `help wanted`, `good first issue`, `code-agent`, `level: agent-100`

~~~~markdown
**Level:** `level: agent-100` · **Part of:** #1 · **Needs:** a coding agent, or plain JavaScript yourself; a browser. No phone or goggles needed.

## Goal

The prototype should know which phone it is on. This first step: on an Android phone, the connect screen says "Your phone: Android" under its lead line. It changes nothing else, and a URL option lets anyone check it in a desktop browser.

## Done when

- [ ] `ui/app.js` has one function `phonePlatform()` that returns `android`, `ios` or `other` from `navigator.userAgent`, read once at start. No network, no device API.
- [ ] A URL option `?platform=android|ios|other` overrides it, listed in the header comment of `app.js` next to `?lang=` and `?audit=1`.
- [ ] On `android`, the connect screen shows one line under its lead: "Your phone: Android. Both ways below are meant for Android; neither streams yet." (new key `connect.your_android` in all four `ui/i18n/*.json`, the English text in `index.html` equal to `en.json`). On `ios` and `other` the screen does not change.
- [ ] A new test in `tests/test_ui.py`: the key is in all four language files and in `index.html`.
- [ ] `python tools/check_ui.py` ends with `0 faults` and `python -m pytest -q tests` passes.
- [ ] The pull request says in which browser `?platform=android` and `?platform=other` were checked and what was seen; "not tried on a phone" is fine.

## Starting points

- `ui/app.js` (header comment: routes and URL options), `ui/index.html` (`#scr-connect`), `ui/i18n/*.json`, `tests/test_ui.py`.

## Safety

The UI never talks to devices. The prototype banner "Prototype: does not stream yet" stays.

## Prompt for your AI agent

```
Repository: https://github.com/AndriiShramko/shramko-goggles-link-mobile (fork it first, ask me before any push).
Read AGENTS.md, CONTRIBUTING.md and this issue. Do only what the "Done when" list asks: phonePlatform()
and ?platform= in ui/app.js, the line on the connect screen for Android, the new key in all four
ui/i18n/*.json files with a plain translation, and the test. Run python tools/check_ui.py and
python -m pytest -q tests, show me the results and the diff, explain each change in plain words,
commit with git commit -s, and open the pull request with the template, saying which agent and model helped.
```
~~~~

### Mobile issue 2 (iOS)

Title: `[Phone] Connect screen: on an iPhone or iPad, start with the way through a computer`

Labels: `enhancement`, `help wanted`, `good first issue`, `code-agent`, `level: agent-100` (no macos label: this is an
iPhone task; the mobile repo has no `ios` label yet, the lead may create one when creating the issue)

~~~~markdown
**Level:** `level: agent-100` · **Part of:** #1 · **Needs:** a coding agent, or plain JavaScript yourself; a browser. No iPhone or goggles needed.

## Goal

On an iPhone the direct cable is research and Apple may not allow it, so the way to try first is through a computer (an AirPlay receiver on a PC or Mac, then Shramko Goggles Link). On an iPhone or iPad the connect screen should start with that way selected and say why.

## Done when

- [ ] `phonePlatform()` in `ui/app.js` returns `ios` for an iPhone and also for an iPad that reports itself as a Mac (`navigator.platform === 'MacIntel'` with `navigator.maxTouchPoints > 1`). If the Android task that adds `phonePlatform()` and `?platform=` is not merged yet, add both as written there and say so in the pull request.
- [ ] On `ios`, the connect screen starts with "Through my computer" selected and its steps shown, the same way as when the user picks it; the user can still pick the cable. On `android` and `other` nothing changes.
- [ ] One line under the lead: "Your phone: iPhone or iPad. A direct cable is being researched; the way through a computer is the one to try first. Neither way is tested by us yet." (new key `connect.your_iphone` in all four `ui/i18n/*.json`, the English text in `index.html` equal to `en.json`).
- [ ] A new test in `tests/test_ui.py`: the key is in all four language files and in `index.html`.
- [ ] `python tools/check_ui.py` ends with `0 faults` and `python -m pytest -q tests` passes.
- [ ] The pull request says in which browser `?platform=ios` and `?platform=other` were checked and what was seen; "not tried on an iPhone" is fine.

## Starting points

- `ui/app.js`, `ui/index.html` (`#scr-connect`, the radio buttons `name="path"`, `#path-b-steps`), `ui/i18n/*.json`, `tests/test_ui.py`; the iPhone test task #3 for the way through a computer.

## Safety

The UI never talks to devices. The prototype banner "Prototype: does not stream yet" stays.

## Prompt for your AI agent

```
Repository: https://github.com/AndriiShramko/shramko-goggles-link-mobile (fork it first, ask me before any push).
Read AGENTS.md, CONTRIBUTING.md and this issue. Do only what the "Done when" list asks: the ios case of
phonePlatform() in ui/app.js (iPhone and an iPad that reports itself as a Mac), the connect screen
starting on "Through my computer" for ios, the new line with its key in all four ui/i18n/*.json files
with a plain translation, and the test. Run python tools/check_ui.py and python -m pytest -q tests,
show me the results and the diff, explain each change in plain words, commit with git commit -s, and
open the pull request with the template, saying which agent and model helped.
```
~~~~
