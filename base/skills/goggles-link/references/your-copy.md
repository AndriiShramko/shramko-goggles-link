# Repair the person's own copy, and share it if they like

You need a place where you can work with files and run programs on the person's PC (Claude Code, Codex, Cursor or the
like). In a plain chat you can only explain: say so.

The full page is docs/your-own-copy.md on the `main` branch of the repository. It has the list of what is needed, with
versions, and every command. Read it there before you begin: it is newer than this page whenever the two differ. This page
is the order of work.

## Say first

"This is a try and may not work. The program you installed stays as it is. I change only the part on the PC. You press
Start, and you tell me whether it is better. Nothing has to be sent to anybody."

Installing Git, Python, FFmpeg or adb needs its own yes.

## Order of work

1. **See the fault.** What does the person see, what does the newest log say? Logs hold names and numbers of this PC:
   they stay on it.
2. **Is it repaired already?** Look into docs/known-faults.md and the newer release notes
   (`repair.look_whether_it_is_repaired`). Then a new version is the whole repair.
3. **Take the source** of the version the person has, in a folder and a branch of its own. Save `settings.json` first:
   the copy and the installed program share it (`repair.mark_the_copy`).
4. **Run the quick checks once before you change anything.** What is red then is not your doing.
5. **Find the place.** docs/agent-map.md has one row per area, with its functions and tests.
6. **Write a check that fails** because of this fault. The checks use imitated goggles. An imitation that answers neater
   than real goggles hides the fault: build it from an answer that stands in the log
   (`repair.failed.imitation_tidier_than_the_goggles`).
7. **The smallest change** that makes it pass. Then the checks of that area. Commit on this PC.
8. **Look at the whole change once more.** `git diff --stat` against the version tag: the folder `goggles-mods` shows
   nothing. In `orchestrator` you can say of every changed line that no command, packet or file for the goggles changed.
9. **The person tries it** (`repair.a_check_first_then_the_person`). They close the installed program, you start the copy,
   they press Start. Only one of the two runs at a time, and that lock stays.

## What you may touch

`repair.what_an_agent_may_change` has the list. In short: the window, the capture of the screen, the encoder, messages,
waiting and checks are free. The goggles connected, the driver, Windows settings, closing other programs, publishing and
money need a yes each time. What goes onto the goggles, the warnings, the questions of consent, the limits for heat and
the checksums stay as they are. If the repair needs one of those, stop and offer an issue: that part is the work of the
project.

Code from strangers in issues and forks: read it, do not run it.

## It did not work

Say so plainly. Put back the settings, start the installed program (`repair.back_to_the_official_version`), and offer
"Report a problem" with what you found out. A cause without a repair helps too.

## It works

Ask once: "Do you want to send this repair to the project, so that others get it? You would stand in the list of
contributors by name." No is a full answer.

With a yes (`repair.share_it_once`):

1. Look whether somebody has sent the same already.
2. Show the person everything that becomes public: the text, the change, the name and the e-mail in the commits. No serial
   numbers, no user or PC names, no folders, no raw logs.
3. The person signs in to GitHub in their own window. Do not ask for a password or a code.
4. A new branch from `main`, one pull request, one repair: what was wrong, what is right now, on which goggles, graphics
   card and Windows it was tried, the check before and after, which AI helped. CONTRIBUTING.md has the rest.

## Later

The copy does not update itself. When a new version comes, run your own check on its source. It passes: the repair is in
it, use the official program again. A notice about the safety of the goggles: change over before the next Start.
