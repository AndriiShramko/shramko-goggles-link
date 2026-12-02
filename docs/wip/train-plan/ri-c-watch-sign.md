# RI-C watchdog outside our server, Windows code signing, server audit, "Verify this copy"

Layers 4, 5, 6 of the RI decision, and the hand-over of layer 7 to train 3. Read `00-common.md`
first (contracts 15-18) and `ri-a-ci-build.md` (threat model). Code of stages 1-2 lives in the
downloads repo `AndriiShramko/shramko-goggles-link-downloads` (clone `C:/dev/ggl-downloads`,
worktree per lane like the main repo); stage 3 is text and an application; stage 4 is a brief for a
separate agent; stage 5 is a contract for T3.

## External facts (fetched 2026-12-01)

- Scheduled workflows run only on the default branch; the `schedule` event can be delayed under load
  (worst at the start of every hour) and queued jobs may be dropped; in a public repository scheduled
  workflows are disabled automatically after 60 days without repository activity.
  https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows ,
  https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows
- Release `immutable` and asset `digest`, `download_count`: https://docs.github.com/en/rest/releases/releases ,
  https://docs.github.com/en/rest/releases/assets
- SignPath Foundation conditions (https://signpath.org/terms): OSI licence; no malware or PUP; no
  proprietary component (system libraries allowed; unsigned upstream OSS binaries may be inside a signed
  installer but are not signed with our certificate); actively maintained; already released in the form
  to be signed; "Software must not include features designed to ... circumvent security measures of
  their execution environment"; privacy: a program that sends user data to systems the user did not
  specify needs a privacy policy shown at install with an opt-out, else the stated sentence "This program
  will not transfer any information to other networked systems unless specifically requested by the user
  or the person installing or operating it"; MFA for all team members on SignPath and GitHub; team roles
  (authors, reviewers, approvers) named publicly; every change from non-committers reviewed; every
  signing request approved by a trusted team member; a "Code signing policy" on the project home page
  and on download pages with "Free code signing provided by SignPath.io, certificate by SignPath
  Foundation"; product name and version attributes set on all signed binaries; "binary artifacts must be
  built from source code in a verifiable way"; SignPath Foundation is the publisher shown.
  GitHub integration: https://docs.signpath.io/trusted-build-systems/github (GitHub-hosted runners only,
  artifact uploaded first, `SIGNPATH_API_TOKEN`). Application form: https://signpath.org/apply (its fields
  are rendered by a script and could not be read with curl: not confirmed what it asks).

## Stages

1. **Watchdog check** (think). `watch/check.py` in the downloads repo, Python standard library only
   (no pip install in the watch job). Reads the truth only from GitHub: `official.json` at the repo's
   `main` plus, for each entry with a `tag`, the release by its tag (`immutable` true, asset name and
   `digest` equal to the entry); entries with `build: "laptop"` and no tag (1.2.0, 1.3.0) skip the
   release lookup and are checked by hash only (m2). Then the site (`https://<site>/` from `watch/config.json`, committed, no secrets):
   a. the four pages `/pl/gogle-dji/`, `/en/dji-goggles/`, `/uk/dji-goggles/`, `/ru/dji-goggles/`: 200,
      every non-withdrawn version of every platform listed in `official.json` and offered by the site
      appears with its exact SHA-256 (R39: all versions, not only the newest); no 64-hex string on the
      page that is not an official hash; no `href` to an executable or archive on any host; no URL of the
      downloads repo in the HTML before the form;
   b. the form answer: one `POST /api/lead` (type `goggles`, header `X-Drony-Test: 1` so the lead is
      stored as a test and not sent to Telegram, e-mail `watch+<run id>@flyreelstudio.eu`): for every
      offered version, `sha256` and `bytes` equal `official.json`; each `/dl/` link answers HEAD with a
      302 whose `Location` equals the official URL byte for byte (contract 18 pattern); a `server`
      version (before ri-b, or after a rollback) is fetched once a day in full and its SHA-256 compared;
   c. GitHub side of each offered link, without inflating the leakage count (M7): every 15 minutes
      only the `Location` string is checked (b) and the asset's size and digest are read from the
      release REST metadata, never by HEAD or GET on the asset URL (whether HEAD raises
      `download_count` is trial check T12); once a day the newest version per platform is downloaded
      in full by GET through its `/dl/` link (a test-lead start on our server, so the admin view
      subtracts it, ri-b stage 5), the redirect host must be in the asset-host list of `config.json`
      (`release-assets.githubusercontent.com`, `objects.githubusercontent.com`; changes only by a
      commit), and bytes and SHA-256 must equal `official.json`. Test leads are purged by the site
      after 7 days (ri-b stage 5, m3); `X-Drony-Test` lets a cloaking server recognise the watcher
      (admitted, threat model);
   d. doors: `/go/dl-goggles`, `/dl/<name>` without a token, `/files/<name>` give no file (no `MZ`, no
      `attachment`);
   e. withdrawn versions: listed with no link, `/dl/` with the watch lead's token -> form;
   f. trust domain (M3, M5): a stolen owner token can change the truth and the watcher, so every such
      change is announced, legitimate or not. The previous run's `watch-state.json` holds the last
      seen release ids, the last commit SHAs of `official.json`, `watch/**`, `.github/**` in the
      downloads repo, the newest `v*` tag and `release-windows.yml` run id in the main repo, and the
      settings snapshot. Alert class `notice` (one Telegram line, no failure) on: a new release in the
      downloads repo (tag, asset hash); a new `v*` tag or `release-windows.yml` run in the main repo;
      a commit to `official.json` (author and workflow run, or "not by publish.yml" as `fail`); a
      commit to `watch/**` or `.github/**` (with the new tree hash). `check_repo_settings.py --profile
      downloads` and `--profile main` (ri-a stage 3; readable settings only, with this job's
      `GITHUB_TOKEN`) run daily: a `MISSING` setting or a change against the snapshot is a `fail`;
      a release with `immutable` not true is a `fail` (behavioural proof of the immutability toggle).
   Output: one JSON line per check (`ok` / `fail` / `unreachable`, what, expected, seen), exit 0 all ok,
   1 a mismatch, 2 the site or GitHub unreachable.
   Ready: `watch/test_check.py` (plain asserts, local HTTP fixtures standing in for the site and the
   GitHub API): honest site -> 0; page hash of one previous version changed -> 1; `Location` to
   `github.com/someone-else/...` -> 1; `Location` to the right repo with another tag -> 1; extra 64-hex on
   the page -> 1; release `immutable: false` -> 1; `official.json` hash != release digest -> 1; site
   down -> 2; a withdrawn version offered with a link -> 1; a laptop entry without a tag -> no release
   request made, 0 (m2); a new release in the fixture -> one `notice`, 0; a commit to `official.json`
   not from `publish.yml` -> 1; a fixture settings answer with immutability off or the `publish`
   reviewer missing -> 1; no request ever goes to an asset host except the daily GET that came through
   `/dl/`. Negative control against the empty repo (`NEG OK`).
2. **Schedule, alerts, staying alive** (by spec). `.github/workflows/watch.yml` in the downloads repo:
   `schedule: cron '7,22,37,52 * * * *'` (every 15 min, off the hour peak), plus `workflow_dispatch`;
   `permissions: contents: read, actions: read`; pinned SHAs; runs on `ubuntu-24.04`.
   False alarms: inside one run, a failing check is retried twice with 60 s and 120 s pauses before it
   counts; exit 2 (unreachable) alerts only when the previous run was also 2 (state = the last run's
   uploaded `watch-state.json`, read through the Actions API with `GITHUB_TOKEN`); the same failure is
   not repeated more often than every 3 hours; a recovery sends one "back to normal" line.
   Alert: `watch/alert.py` posts to the Telegram Bot API (`sendMessage`, text only: the check, expected,
   seen, run URL; never a token, never a lead's data). Secrets `WATCH_TG_TOKEN` and `WATCH_TG_CHAT` in the
   downloads repo's Actions secrets; values from the vault's sensitive-data note (a dedicated bot, see
   owner request; the site's own bot token lives on the server, and whoever owns the server could use it
   to delete the bot's own alert messages, so the watchdog must not share it).
   Alive: every Monday 09:00 Europe/Warsaw the run sends "watch alive: N checks, M failures this week",
   the current official hash of the newest version per platform, and the SHA-256 of the `watch/` tree
   it runs; silence on Monday = the watchdog is dead, a changed tree hash without a `notice` = it was
   tampered with.
   Second watcher outside GitHub (M3: someone who can edit `watch/**` can silence the first one): the
   lead's laptop runs `watch/check.py` from a copy pinned by commit SHA (not pulled automatically;
   updated only by the lead after reading the diff) once an hour as a vault service (`/service`,
   `svc_watch.py`), with the same Telegram secrets from the vault's sensitive-data note and its own
   state file; it sends the same `notice` and `fail` lines prefixed `[laptop]`. It needs no GitHub
   token (public REST, 60 requests per hour is enough for one run an hour). If the laptop is off, the
   GitHub watcher still runs; if `watch/**` is changed, the laptop copy still runs the old code. Against the 60-day auto-disable: the Monday run also
   commits `watch/last-alive.txt` (one date line) to `main` with `contents: write` in that one job (the
   repo activity rule; what exactly counts as "activity" is not confirmed, the weekly commit is the
   safe side).
   Ready: `watch/test_alert.py`: the message never contains a value matching a token pattern; three
   identical failures in a row -> one message; failure then ok -> two messages; unreachable once -> none.
   Live: the lead plants a wrong hash in a TEST copy of `official.json` on a branch, dispatches the
   workflow against it with input `ref`, and the owner's Telegram gets one alert (the lead reads it in
   the run log, not by asking the owner).
3. **SignPath application and code signing policy** (think; the lane prepares everything, the owner
   submits). Files in the main repo: `docs/CODE_SIGNING.md` (new): "Free code signing provided by
   SignPath.io, certificate by SignPath Foundation"; team roles (committers and reviewers:
   @AndriiShramko; approvers: @AndriiShramko; written as plain logins); the privacy sentence above, true
   only if the program sends nothing unasked: the lane checks every network call in the product
   (`git grep -n -E "urlopen|requests|http.client|socket.create_connection"` on `main`) and lists them;
   the adb/USB link to the goggles and the local `127.0.0.1` forward are not "other networked systems";
   T3-B's feedback form sends only on the user's click. Site lines go in through ri-b stage 4.
   Draft answers for the form in `docs/release/signpath-application.md`: project URL, licence AGPL-3.0,
   first release date and the download page, build = `release-windows.yml` on GitHub-hosted runners,
   artifact = one PyInstaller onefile exe, bundled upstream binaries (ffmpeg GPL from gyan.dev, adb
   Apache-2.0 from Google, the goggles receiver files built from `goggles-mods/` sources in this repo).
   Risk said plainly: the product enables a service mode on DJI goggles, writes under `/vendor` and
   changes SELinux on the goggles (device-safety rules); a reviewer may read that as "circumventing
   security measures". The application states it openly (user's own device, consent screen, uninstall,
   no exploit of the PC it runs on). Outcome not confirmed.
   Reputation (M8): the terms say that for executables "we require a certain verifiable reputation".
   The application cites numbers the lane reads on the day, each with its source: GitHub stars,
   forks, contributors, outside PRs merged, releases so far, site leads (admin count, no personal
   data), Facebook posts and their reach. The download page is behind a form and shows no public
   counter, so these numbers are the evidence. The privacy sentence and the policy link go on the
   download page itself, before the form (ri-b stage 4).
   The plan does NOT depend on SignPath (M8). Fallback, the default until a grant: releases ship
   unsigned with the attestation (ri-a), the hash on the page, layer 7 and the SmartScreen line on the
   page; the application is resubmitted when the numbers have grown (the lead decides when). A paid
   certificate (an OV certificate, or Azure Trusted Signing where it accepts individuals in Poland: not
   confirmed) is only the owner's money decision; the `sign` job then calls that signer instead, the
   rest of the chain is unchanged.
   Ready: both files exist; `signpath-application.md` has the reputation section with numbers and
   sources; `tests/test_code_signing_doc.py`: the doc contains the exact SignPath line,
   the roles (committers: the bot account as author of agent changes, reviewer and approver
   `AndriiShramko`) and the privacy sentence; the list of network calls in the doc matches the grep at the
   commit (test fails when a new call appears without a doc line).
4. **Server audit brief** (by spec; a separate agent runs it, not this lane). `docs/wip/ri-server-audit.md`
   in this plan branch's successor, given to that agent as its brief. Scope: only our site on the shared
   hub (`$BASE` of `shramko-drony-bydgoszcz`, containers `drony-web` and `drony-api`, our nginx vhost,
   our deploy user and its keys). Checks: who can log in by SSH and with which keys; who can run
   `deploy.sh` and what it can write; file owners and modes under `$BASE` (`api/` and `files/` read-only
   mounts as `deploy/README.md` says); secrets (`.env`, HMAC key, Telegram token, admin password hash):
   modes, not in git, not in images, not in logs; `/admin/`: login limit, cookie flags, CSRF (as
   `api/tests/gate.py` covers) on the live server; containers: non-root user, read-only root FS where
   used, image age and pending updates of our images; TLS and security headers of our vhost; backups of
   `data/` (leads, downloads): exist, restorable, not world-readable; log retention of leads' data; can
   another site's container or user read our volumes. Rules: read-only first; a finding inside our site
   (our files, our containers, our vhost, our keys) is fixed at once by that agent and redeployed with
   `deploy.sh`, then rechecked; anything shared (global nginx, Docker daemon, OS packages, other users,
   other sites' files) is never touched: written as a finding for the lead; no secret value in any
   report (name and mode only); stop and report if a sign of compromise is found (unknown keys, changed
   files against git, unknown processes in our containers), without cleaning up evidence.
   Ready: the brief file exists with the scope, the checks list, the rules, and the report format
   (finding, severity, fixed yes/no, evidence path); the audit itself is the lead's call, once before the
   first `github` delivery and then yearly.
5. **Layer 7 handed to train 3** (by spec, contract 16 in `00-common.md`). T3-C (About window) adds
   "Verify this copy": SHA-256 of the running file (`sys.executable` of the frozen exe; in a source
   checkout the button says "built from source: nothing to verify"); on click only (no background call),
   GET `https://raw.githubusercontent.com/AndriiShramko/shramko-goggles-link-downloads/main/official.json`
   and, for a match, the release by tag to confirm `immutable` and `digest`; answers: "Official copy
   <version> (<date>, built by GitHub Actions)", "Official copy <version>, built before CI (laptop
   build)", "Official copy <version>, WITHDRAWN: <why>, download <newest>", "Not an official copy: do not
   run it, download from <page>", "Could not check (offline)". No other data sent.
   Ready (in T3, not here): a test with a fake `official.json` for each answer; the network call happens
   only from the button handler.

## Negative control

`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/ggl-downloads --ref <first commit> --files watch/check.py -- python -X utf8 watch/test_check.py`
must print `NEG OK`.

## Live gate items (lead)

1. One week of `watch.yml` runs: no alert on the honest site; the Monday alive message arrived.
2. The planted-mismatch dispatch (stage 2) produced exactly one alert.
3. After SignPath approval: the first signed candidate shows publisher "SignPath Foundation" in
   Properties > Digital Signatures on the laptop, and the site shows the SignPath lines.

## Needs the owner

The single list is `00-common.md` "Owner's hands for RI" (items H4 SignPath, H5 Telegram bot, H9 paid
certificate concern this file). Defaults while not done: releases unsigned with attestation; no
Telegram alert (GitHub's failed-run e-mail to the owner account only, and the laptop watcher logs).

## Status
- [ ] 1 check.py  - [ ] 2 watch.yml + alerts + alive  - [ ] 3 SignPath files  - [ ] 4 audit brief  - [ ] 5 layer 7 contract to T3

## Cost notes
