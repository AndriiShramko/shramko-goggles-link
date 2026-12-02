# RI-D trial run: the whole chain on public throwaway repos, plus one probe of the private files repo

Revision 3 (2026-12-02, rules П1-П7). П6: the trial uses only public throwaway repositories and no real
tag. П1: no program build becomes public, so the trial builds a stub. П7: every GitHub behaviour the
plan uses without a documentation quote is a numbered check here (the list of open facts is in
`ri-rev3-response.md` "Still not verified").

Owner of the stage: the lead (bot token, the trial tokens of H1, the owner's clicks of H5); an agent
may run the checks from this file. Read `ri-a-ci-build.md` stages 2-5, `ri-b-site-link.md` stages 2-3,
`ri-c-watch-sign.md` stages 1-2 and `00-common.md` "Owner's hands for RI" first.

## When

After `ri-a-ci-build` is merged into MAIN `main` (no workflow runs on merge: both are dispatch-only),
after ri-c stages 1-2 exist on the bot's fork of WATCH, before the first real CI build. T12 also needs
ri-b stages 1-3 on its branch; if ri-b is late, T12 runs later and gates the ri-b deploy instead.

## Throwaway repositories (all public, all owned by the bot, all deleted the same day)

| Repo | What |
|---|---|
| `shramko-ggl-bot/shramko-goggles-link` | fork of MAIN. One trial commit on its `main`: `__version__ = "0.0.1"`, the spec's entry script swapped for `packaging/trial_stub.py` (prints "RI trial" and exits), `rc-recipients.txt` with two trial age keys. So every artifact and release of the trial is a stub, never the program (П1). Tags `v0.0.1`, `v0.0.2` ... (new number per attempt). Environments `sign` and `publish` as in `SETTINGS.md` (reviewer `AndriiShramko`, prevent self-review on, branch `main`), secrets `FILES_WRITE` = the bot's trial token (fine-grained, only `ggl-files-trial`, Contents read and write) and `RC_AGE_KEY` = trial key; variable `FILES_REPO` = `shramko-ggl-bot/ggl-files-trial`; ruleset and CODEOWNERS as in `SETTINGS.md`; release immutability on. The owner is invited with WRITE access (he must be a code owner and a reviewer, n5). |
| `shramko-ggl-bot/ggl-files-trial` | stand-in for FILES: README only, releases made by `publish.yml`. Public by П6, so its download behaviour says nothing about a private repo: that is the probe below. |
| `shramko-ggl-bot/ggl-watch-trial` | copy of the ri-c watcher with a trial `config.json` (the fork as MAIN, the local site of T12 or pages-only mode); environment `watch` with the Telegram secrets if the watchdog bot exists, and `WATCH_GH_READ` = the bot's public read-only token. |

Without a bot account (R3) the three repos are created under the owner's account by the lead in the
setup session; prevent self-review is off there (as in R3), so T10 is skipped and says so.

## Checks (each one line in the report: what, expected, seen, run URL)

- T0. The fork's Actions state right after forking is recorded (enabled or not), then enabled by the
  bot. (Not documented today.)
- T1. `gh workflow run release-windows.yml --ref main -f version=0.0.1` (bot) after tag `v0.0.1` on the
  fork's `main`: the run's workflow file is `main`'s (record the run's `path` and `head_branch`);
  `build` seals; the artifact holds only `rc.age` and `rc-manifest.json` (list its files); decrypted
  with the laptop trial key, `certutil -hashfile` equals the summary.
- T2. Refusals: the same dispatch with `--ref` a branch -> `rc_guard.py` exit 1; a tag `v0.0.9` pushed on
  an unmerged branch commit whose `release-windows.yml` adds `on: push: tags` and attests the stub:
  record that the tag push runs that commit's file, then a dispatch on `main` with `version=0.0.9` ->
  refused (commit not in `main`).
- T3. `gh attestation verify` with `--signer-workflow` and `--cert-identity
  https://github.com/shramko-ggl-bot/shramko-goggles-link/.github/workflows/release-windows.yml@refs/heads/main
  --deny-self-hosted-runners` passes for T1's file (record the SAN string); fails for the T2 tag's
  attestation; fails for a one-byte-changed copy.
- T4. `rc_fetch.py --repo <fork> --run <id>` prints `CANDIDATE OK sha256=<hex>`; a fake
  `docs/wip/g8/0.0.1.md` with the PASS line is merged on the fork.
- T5. Environment walls: a branch workflow with `environment: publish` is refused by the branch rule
  (record the message); a branch workflow with a new `environment: publish-x` runs and sees
  `FILES_WRITE` empty.
- T6. `SIGNING` off: no `sign` job, no approval asked. `SIGNING=on` with no SignPath secret: `sign`
  waits for the owner's approval before it starts (owner click), fails at the SignPath step; record how
  long the unsigned artifact existed and that it was readable while it did (input for R2).
- T7. A bot PR touching `.github/workflows/` waits for the owner's code-owner approval (owner click); a
  bot PR touching only `docs/wip/` merges with 0 approvals. If the second also waits, fallback
  approvals 1 (`SETTINGS.md`, "Owner's hands" recount).
- T8. `check_repo_settings.py --profile main` with the bot token against the REAL MAIN and `--profile
  watch` against the real WATCH (read-only calls): the `unreadable` list goes into `SETTINGS.md`, each
  with its behavioural proof.
- T9. Publication: the bot dispatches `publish.yml` (`version=0.0.1`, `source_run_id`, `sha256`); the
  approval page shows the run name with version and hash (owner reads it, then approves from his
  phone, owner click); record whether `actions/download-artifact` with `run-id` and `GITHUB_TOKEN`
  fetched the other run's artifact (decides ri-a stage 5.4b); `ggl-files-trial` gets release
  `windows-x64-v0.0.1` with the stub; the fork gets release `v0.0.1` with NO asset, the
  `official-record` block, `immutable: true`; the publish attestation verifies with
  `--signer-workflow .../publish.yml`; record the asset `digest` format; a second dispatch for 0.0.1 is
  refused by check f.
- T10. Prevent self-review: the owner presses "Run workflow" on `publish.yml` himself; he is not offered
  the approval (owner click); the lead cancels. The bot re-runs T9's approved job: record whether the
  environment asks again (either way check f refuses a duplicate).
- T11. Watcher in `ggl-watch-trial`: honest state -> exit 0, one `RELEASE OK` for T9; the bot creates
  release `v0.0.2` on the fork with a forged record -> `ALARM NO OWNER CLICK`; the bot uploads an asset
  to it -> `ALARM BINARY IN MAIN RELEASE`; T2's tag -> `ALARM TAG OUTSIDE MAIN`; a config with a wrong
  hash -> exactly one `ALARM`; a merge -> one `NOTICE MERGE`. Record which reads of the fork work with
  the watch repo's `GITHUB_TOKEN`, with `WATCH_GH_READ`, and without a token: run approvals (Actions
  read), attestations by digest (layer 7 needs the unauthenticated answer), environments, rulesets.
- T12. Site on the laptop (ri-b branch, local server, `GOGGLES_FILES_REPO` = `ggl-files-trial`):
  `set_release.py --from-official windows-x64 0.0.1` writes the entry; it refuses `v0.0.2` (no owner
  click); form -> `/dl/` -> API -> 302 -> bytes equal the record.

## Probe of the private files repo (TP; not part of the throwaway trial, why it is allowed)

Design B rests on behaviour of a PRIVATE repo that the documentation does not state (F9) and that a
public throwaway repo cannot show. The probe therefore runs once on the real FILES while it is still
empty, with a text file `probe.txt` (no program, so П1 holds) on a release tag `probe-<yyyymmdd>`
(not `v*`, not `<platform>-v*`, so no real tag is used, П6), before release immutability is enabled on
FILES. The lead runs it from the laptop with `FILES_WRITE` and `FILES_READ` from the vault note. If the
lead's rule-keeper reads П6 as forbidding even this, B is decided by documentation alone, which today
means design A.

- TP1. `GET /repos/<FILES>/releases/assets/<id>` with `FILES_READ`, `Accept: application/octet-stream`,
  no redirect following: 302 (B possible) or 200 stream (B impossible -> A).
- TP2. Lifetime: the same `Location` fetched at 0, 5, 15, 30, 60 and 120 minutes; record the first
  refusal and any expiry parameter in the URL. B needs a refusal at or before 60 minutes; else A.
- TP3. The `Location` host is recorded and becomes the allow-list of ri-b stage 3 and ri-c.
- TP4. `download_count` before, after the API call alone, after one GET of `Location`: fixes the ri-b
  stage 5 formula.
- TP5. `FILES_WRITE` creates a release and uploads an asset (upload host recorded); `FILES_READ` trying
  to create a release is refused.
- TP6. Probe release and tag deleted; FILES holds the README only; then release immutability is
  enabled if offered (recorded as information).
Decision line in the report: `DESIGN B` (TP1 302, TP2 <= 60 min, TP5 ok) or `DESIGN A` with the failing
check.

## Ready

`docs/release/trial-<date>.md` in MAIN: one line per T0-T12 and TP1-TP6 with run URLs; the decisions
it settles (design B or A, artifact download across runs, code-owner fallback, unreadable settings,
digest format, counting, which token the watcher uses, layer 7 without a token); the deletion of the
three repos (`gh repo view` answers 404) with the bot's short-lived `delete_repo` token, which is then
revoked. Live gate 0 of `ri-a-ci-build.md` = T1-T11 green and a decision line; T12 gates the ri-b deploy.

## Owner's clicks in this stage (once, counted in 00-common H5)

Accept the fork invitation (1), approve `sign` in T6 (1), approve the code-owner PR in T7 (1), approve
`publish` in T9 (1), press "Run workflow" in T10 (1): 5 clicks, one sitting, one request with the order.

## Status
- [ ] T0-T12 run  - [ ] TP1-TP6 run, design decided  - [ ] report committed  - [ ] trial repos deleted

## Cost notes
