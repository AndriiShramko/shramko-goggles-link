# Lane u161-quality (train 1.6.1): the Quality screen says what changes; manual settings for advanced users

Owner 05.12 ~14:56 (verbatim Russian in the vault brief; translated): "Where we set the quality and click different
buttons, it would be good to understand what changed, which settings changed. For more advanced users, open an extra
menu with settings to type everything in by hand — but warn them that if they mess something up, nothing will work.
Now I click Auto and it is unclear what changed. Or when I click Minimal latency, I want to understand which settings
changed under the hood and what that led to."

Research (read first, it has file:line for everything): `C:/dev/ggl-wt/review-28/quality/stage-a.md` — §2 effective
values per chip and path, §3 what the window can know, §4 manual settings with safe ranges, §5 what "what it led to"
may honestly say, §7 proposed UI and files. Facts to keep: on Integra/Goggles 2 the chips change nothing today (bridge
always 100 fps 32 Mbit/s); Auto = Lowest latency on one GPU, Smooth on a hybrid laptop; the choice is not saved
(back to Auto after a restart); no latency number per preset was ever measured (never show one).

## Stage B1 (opus): show what changes, and make the chips work everywhere
1. `home.quality_plan(preset)` (in-process autotune plan; the bridge's own row for Integra/Goggles 2): per chip one line
   "what changes" and, on a switch, the difference "Lowest latency -> Sharpest: 30 -> 50 Mbit/s, buffer 1 -> 2
   pictures, NVENC p1 -> p4" + the §5 sentence of what it leads to; "Auto = <preset> on this PC (<why>)".
2. Current settings while streaming (Home details and Quality): preset, fps, Mbit/s, buffer, encoder + preset, chain,
   and the last change with its reason (autotune step-down, bridge prewarm fallback) from a new `settings` event in
   `gui/stream.py` (parse "Automatic tuning:", step-down lines, `BRIDGE_PLAN` with Mbps, prewarm choice).
3. The chips drive the bridge too (`gui/goggles.py:start_bridge` and Home's bridge start: `--fps=`,
   `--bridge-bitrate-mbps=` per chip, within the bridge's tested values; prewarm/fallback still decide at run time).
4. The chosen chip is saved and restored after a restart (the window's settings block, as the language is).
5. A line with the person's screen size when it is larger than 1920x1080 or not 16:9 (§6 (d) text, no switch button
   in 1.6.1): "Your screen is 3840x2160; the goggles show 1920x1080; the PC shrinks every picture."
All texts through `gui.i18n.tr` / `en.json` keys (ru/uk/pl added too); no decision on a shown text (codes only).

## Stage B2 (opus): manual settings
"Manual settings" (collapsed; Goggles 3 and bridge separately): only the §4 fields with their ranges (no free text),
validated in `gui/home.py` before writing the autotune `options` block; the warning "If a value is wrong the goggles may
show nothing. Back to defaults returns the automatic settings."; "Back to defaults" (all options -> null); a visible
"Manual settings on" mark on Home while any is set. Never offer the bridge's 56,000-byte frame cap or anything §4 marks
as able to strand the goggles. Range checks also in `autotune.limits()` against a hand-edited file only if §4 says the
sender accepts unsafe values today.

## Rules
You own `gui/ui/screens/picture.html`, `gui/ui/screens/home.html`, `gui/ui/shell.html` (chip save only),
`gui/ui/i18n/*.json` (new keys), `gui/home.py`, `gui/goggles.py:start_bridge`, `gui/stream.py` (settings event),
their tests. `gui/jsapi.py` contract: add the new method/event and say so in Status (lead approves at review).
Senders (`orchestrator/**`) only if §4 requires a range check there.

## Status
- [ ] B1  - [ ] B1 review + adversary  - [ ] B2  - [ ] B2 review + adversary  - [ ] live window check

## Cost notes
