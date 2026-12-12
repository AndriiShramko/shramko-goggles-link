# Tasks for DJI goggle hackers (USB, Linux on the goggles, SELinux)

You know USB, Android or SELinux and want to help pilots use their DJI goggles in more ways. These are open tasks
of that kind. Each was free when this page was written: no assignee, no open pull request on it, nobody had written
"I'll take this". Before you start, open the issue, check that this is still true and write "I'll take this" there,
so two people don't do the same thing. The first task takes about an hour with an AI chat.

How to send work, sign off (`git commit -s`) and get credited: [CONTRIBUTING.md](../../CONTRIBUTING.md). Pull
requests that touch what is sent to the goggles go through a separate goggles-safety review and need a check on real
goggles before they are merged.

## Goggles safety (from AGENTS.md, word for word)

These rules hold for every task on this page. They are copied from [AGENTS.md](../../AGENTS.md); if the two ever
differ, AGENTS.md is right.

- **Never talk to goggles in this mode**: no `adb`, no USB, no `shramko_goggles_link.py` live run, nothing from `orchestrator/` against a device. Tests and simulations only. Never download or run binaries from other projects.
- **Build the goggles binaries from source** (`goggles-mods/build.sh`); do not run anyone's prebuilt binary as root on the goggles. The dist is committed only so the launcher can deploy a known build; its SHA-256 is in `goggles-mods/dist/SHA256SUMS.txt`.
- **Never write to the goggles' `/system`.** The receiver goes only to `/vendor/natartos/` and `/data`. Writing `/system` can brick the goggles. Root, SELinux permissive and the injected process last until the goggles are powered off; files in `/vendor/natartos/` and `/data/local/tmp/` stay until `--uninstall`.
- **Two DJI devices can share one VID:PID (`2ca3:0020`)**, for example Goggles 3 and an Integra. Select every USB open by bus name or port; never scan or send to "the first DJI device". Service mode only for a device already identified as Goggles 3 (`zv902`); any other identity is refused.
- **Device-safety rules** (never `/system`, `/vendor` back to read-only after writes, checksums before and after push, `/dev/mem` only after a read-check, one live run at a time): [docs/wip/train-plan/00-common.md](../wip/train-plan/00-common.md). No live run against real goggles unless the task says so; use the simulation and fake adb/receiver tests.

And rule 10 of [00-common.md](../wip/train-plan/00-common.md), word for word, which also means **no reboots**:

- Read-only commands on goggles outside a live run: `getprop`, `ls`, `cat`, `df`, `mount`, `dmesg`, `logcat -d`, `sha256sum`. No `setprop`, `setenforce`, reboot, rm outside our folders.

The research tasks below are read-only: public sources and code reading, no commands on anyone's goggles.

## 1. Which DJI device is USB id `2ca3:1020` ("Vision")? (about an hour)

**Why pilots need it:** the program names every DJI device on the USB bus before it sends anything; a device it
cannot name it can only call "unknown".

**Level:** `level: 20$-chat` · **Issue:** [#33](https://github.com/AndriiShramko/shramko-goggles-link/issues/33)

### Prompt for your AI agent

```
Answer issue #33 of https://github.com/AndriiShramko/shramko-goggles-link from public sources
(usb.ids, Linux kernel lists, DJI driver INF files, forum posts, logs in open-source projects).
Give a link for every claim, say clearly what you could not confirm, and do not run any commands
on goggles. Finish with a table: id, name, product/mode, source link. For each id, say whether the
string "2ca3" with that product id already appears in orchestrator/goggles_usb.py or
orchestrator/winpnp.py of the repository.
```

### Done when

- [ ] A comment in #33 (or a pull request adding `docs/research/dji-usb-ids.md`) with the table
      `id, name, product/mode, source link`; it covers `2ca3:1020` and every other `2ca3:*` id you found.
- [ ] Every row has a public source link; a separate "not confirmed" list names what you could not confirm.
- [ ] For each id the answer says whether our code already names it (`orchestrator/goggles_usb.py`,
      `orchestrator/winpnp.py`).
- [ ] Read-only: no commands were run on anyone's goggles.

## 2. Can the PC choose the Goggles 3 liveview bitrate in the handshake?

**Why pilots need it:** it decides whether a bitrate option for the picture from the goggles to a PC can exist at
all.

**Level:** `level: 20$-chat` · **Issue:** [#281](https://github.com/AndriiShramko/shramko-goggles-link/issues/281)

### Prompt for your AI agent

```
Answer issue #281 of https://github.com/AndriiShramko/shramko-goggles-link. Read create_handshake()
in tools/goggles-recv/live_protocol.py of that repository and list the 48 handshake bytes with their
offsets. Then compare them with public sources that show the same handshake (the projects named in
issue #229 and in docs/goggles-to-device/PLAN.md). Give a link for every claim, say clearly what you
could not confirm, and do not run any commands on goggles. Finish with a short table of findings.
```

### Done when

- [ ] The 48 bytes of `create_handshake()` (`tools/goggles-recv/live_protocol.py`) are listed with offsets, and the
      bytes that look like parameters are marked.
- [ ] Public sources with the same handshake are linked; where a source shows two quality settings, the bytes are
      compared.
- [ ] A conclusion: which field changes the bitrate and with which values, or "no evidence that it can be chosen",
      plus a "not confirmed" list.
- [ ] Read-only: no commands were run on anyone's goggles.

## 3. Why does the USB link to Goggles 3 drop every few seconds on some PCs?

**Why pilots need it:** when the picture comes and goes every few seconds the session is over, and today's logs do
not show the cause (#9).

**Level:** `level: pro` · **Issue:** [#30](https://github.com/AndriiShramko/shramko-goggles-link/issues/30)

### Prompt for your AI agent

```
Read AGENTS.md, CONTRIBUTING.md and issue #30 (and #9) of
https://github.com/AndriiShramko/shramko-goggles-link. Answer from public sources: the known causes
of a USB bulk link that drops in such patterns on Windows (selective suspend and power plans,
front-panel ports and hubs, USB-C cables, libusb0 vs WinUSB on timeouts, Windows event log entries
that show a reset). Give a link for every claim and say what you could not confirm. Then read
orchestrator/goggles_usb.py and say, for each cause, what the program should write to its log so the
next report shows it, and where in the code that line would go. Do not run any commands on goggles.
```

### Done when

- [ ] A comment in #30 with the causes ranked, how a user checks each one, and a link for each.
- [ ] A list of what the program should log, each item naming the function in `orchestrator/goggles_usb.py` (or
      another file) where it would be written, and whether today's run log already has it.
- [ ] If you also send a pull request: it adds log lines only, changes nothing that is sent to the goggles, and
      `python -X utf8 -m pytest tests` passes.

## 4. Security review: what the program does to the goggles (code reading only)

**Why pilots need it:** most pilots cannot judge what runs as root on their goggles; an independent reader can.

**Level:** `level: pro` · **Issue:** [#59](https://github.com/AndriiShramko/shramko-goggles-link/issues/59)

### Prompt for your AI agent

```
Read AGENTS.md, SECURITY.md and issue #59 of https://github.com/AndriiShramko/shramko-goggles-link.
Review the code read-only, without any commands to any device: what runs as root on DJI Goggles 3
(orchestrator/deploy_goggles3.py, goggles-mods/, the watchdog script); the SELinux step
(KNOWN_BUILDS, UNVERIFIED_ADDRS and selinux_candidates in orchestrator/deploy_goggles3.py: how the
address is found and checked before the single write, and how it is set back); what stays on the
goggles and whether uninstall() removes exactly that; the PC side (WinUSB driver change,
--restore-usb, downloads at install time). For each finding give file and line, what can go wrong,
how likely, and a suggested fix. Anything that could harm someone's goggles goes privately as
SECURITY.md describes, not in the issue.
```

### Done when

- [ ] A comment in #59 (or a pull request adding `docs/research/security-review-<date>.md`) that covers the four
      points of the issue's scope.
- [ ] Every finding has file and line, what can go wrong, how likely, and a suggested fix; "this part looks fine"
      also names file and line.
- [ ] The files left on the goggles are listed with literal paths and checked against `uninstall()` in
      `orchestrator/deploy_goggles3.py`.
- [ ] Anything that could harm someone's goggles went privately as [SECURITY.md](../../SECURITY.md) describes.
- [ ] The answer says which agent and model helped; no commands were run on any device.

## More

The lanes people are on now, and the `level: pro` list: [CONTRIBUTING.md](../../CONTRIBUTING.md#start-here-contribute-with-your-ai-agent).
Tasks for encoder and capture people: [for-streaming-devs.md](for-streaming-devs.md).
