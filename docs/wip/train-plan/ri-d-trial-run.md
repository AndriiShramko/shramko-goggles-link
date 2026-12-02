# RI-D trial run: the whole release chain on throwaway repositories before the first real release

Added 2026-12-02 for blocker B1 of `ri-review.md`. Before it, `publish.yml` would have run for the
first time on a real version; a mistake there burns the tag `windows-x64-v<version>` forever (an
immutable release can be deleted, its tag name can never be reused, and R39 forbids deleting anyway).
This stage rehearses every step once, end to end, on repositories that are thrown away afterwards. It
consumes no real tag, no real release and changes no setting of the real repositories.

Owner of the stage: the lead (it needs the bot token and the owner's clicks); the checks and the report
can be run by an agent the lead gives this file to. Read `ri-a-ci-build.md` stages 2-5,
`ri-c-watch-sign.md` stages 1-2 and `00-common.md` "Owner's hands for RI" first.

## When

After `ri-a-ci-build` is merged into the main repo's `main` (merging pushes no tag, so
`release-windows.yml` does not run), after ri-c stages 1-2 are in the real downloads repo's `main`,
and before the first real `v*` tag of a CI release. T12 also needs ri-b stages 1-3 on its branch; if
ri-b is not ready, T12 runs later and gates the ri-b deploy instead (00-common release order).

## Throwaway repositories

| Repo | What | Visibility |
|---|---|---|
| `shramko-ggl-bot/shramko-goggles-link` | fork of the main repo by the bot account; its `main` gets one extra commit `__version__ = "0.0.1"`; tags `v0.0.1`, `v0.0.2` ... (a new number per attempt: immutability retires each used tag) | public (a fork of a public repo; attestations on public repos are free) |
| `shramko-ggl-bot/ggl-downloads-trial` | copy of the real downloads repo's `main` (publish.yml, watch/**, an `official.json` with one fake laptop entry without a tag, for m2); immutability on; environment `publish` with reviewer `AndriiShramko`, prevent self-review on; repo variable `MAIN_REPO` = the fork | private if GitHub offers release immutability on private repos (check T0); otherwise public, and deleted the same day the checks end |

The owner is added as a collaborator to both, so he can be the required reviewer, as in the real
setup. Without a bot account (00-common R3 default) the same two repos are created under the owner's
account as plain copies (not forks) named `ggl-ri-trial` and `ggl-downloads-trial`, by the lead in the
one-time setup session.

The trial exe is a real build that prints version 0.0.1: while the trial downloads repo exists, its
release is a copy outside the form (accepted, short; see residual R1). The repos are deleted at the
end (bot: `gh repo delete` with `delete_repo` scope, which the bot token gets only for this stage).

## Checks (each one line in the report: what, expected, seen, run URL)

- T0. Release immutability can be enabled on a private repo (decides the visibility above).
- T1. Tag `v0.0.1` pushed by the bot -> `release-windows.yml` runs `build` -> (sign skipped) ->
  `attest`; artifact `rc-windows-0.0.1-<n>`; the summary SHA-256 equals `certutil -hashfile` of the
  downloaded exe.
- T2. `gh workflow run release-windows.yml --ref v0.0.1` builds again from the tag (attestation
  `sourceRef` = `refs/tags/v0.0.1`); `gh workflow run release-windows.yml --ref main` is refused by
  `rc_guard.py` in its first step (M1).
- T3. `gh attestation verify <exe> -R <fork> --signer-workflow <fork>/.github/workflows/release-windows.yml
  --source-ref refs/tags/v0.0.1 --deny-self-hosted-runners` passes; a one-byte-changed copy fails.
- T4. `rc_fetch.py --repo <fork> --run <id>` prints `CANDIDATE OK sha256=<hex>`; a fake
  `docs/wip/g8/0.0.1.md` with the PASS line is committed on the fork.
- T5. `publish.yml` in the trial downloads repo fetches the artifact with its own `GITHUB_TOKEN`
  (recorded: works / refused); then with `MAIN_ACTIONS_READ` (must work). Decides whether the secret
  stays (ri-a stage 5).
- T6. With `SIGNING` off the `sign` job is skipped and no approval is asked. Then one run with
  `SIGNING=on` and no SignPath secret: the `sign` job waits for the owner's approval BEFORE it starts
  (owner click), then fails at the SignPath step as expected; `attest` does not run. Proves the gate
  exists without SignPath.
- T7. A bot PR touching `.github/workflows/` waits for the owner's code-owner approval (owner click);
  a bot PR touching only `docs/` merges with 0 approvals. If the second also waits, the fallback of
  ri-a stage 3 applies (approvals 1, every PR is an owner click) and "Owner's hands" is updated.
- T8. `check_repo_settings.py --profile main` on the fork and `--profile downloads` on the trial
  downloads repo with the bot token: the list of settings that read `unreadable` (needs admin) is
  written into `SETTINGS.md`; each has its behavioural proof or the run fails.
- T9. `publish.yml` dispatched by the bot waits for env `publish`; the owner approves (click); the
  release `windows-x64-v0.0.1` reads back `immutable: true`; the asset `digest` format is recorded and
  pinned in `test_publish_rules.py`; `official.json` gets the entry; an API attempt to delete the asset
  is refused; a second dispatch for the same version is refused by `publish_check.py`.
- T10. Prevent self-review: the owner starts `publish.yml` himself (one click on "Run workflow") and
  the approval button is not offered to him; the run is cancelled by the lead.
- T11. Watchdog: `watch/check.py` with a trial `config.json` (trial downloads repo, local site from
  T12 or pages-only mode) exits 0 on the honest state; the new release of T9 produced exactly one "new
  release" alert line; a commit to `official.json` by the bot (not by the publish job) produces one
  alert; a commit to `watch/check.py` produces one alert; the fake laptop entry without a tag is not
  looked up as a release (m2). `watch.yml` dispatched once in the trial repo sends one Telegram message
  if the watchdog bot exists.
- T12. Site, on the laptop only (ri-b branch, local server, `GOGGLES_DOWNLOADS_REPO` = the trial
  repo, a test-only override the production compose never sets): `set_release.py --from-official
  windows-x64 0.0.1` writes the `github` entry; form -> `/dl/` -> 302 `Location` equal to the trial
  URL byte for byte; `download_count` read before and after one HEAD on the asset URL and after one
  full GET through `/dl/` (records whether HEAD counts: M7); `set_release.py --check` uses only the
  release REST metadata.

## Ready

`docs/release/trial-<date>.md` in the main repo: one line per check T0-T12 with run URLs, the
decisions it settles (visibility, `MAIN_ACTIONS_READ`, code-owner fallback, unreadable settings, digest
format, HEAD counting), and the deletion of both trial repos (`gh repo view` answers 404). Live gate 0
of `ri-a-ci-build.md` = T1-T11 green; T12 green gates the ri-b deploy.

## Owner's clicks in this stage (once, counted in 00-common)

Accept two collaborator invitations (2), approve `sign` in T6 (1), approve the code-owner PR in T7 (1),
approve `publish` in T9 (1), press "Run workflow" in T10 (1): 6 clicks, one sitting, sent as one
request with the exact order.

## Status
- [ ] T0-T12 run  - [ ] report committed  - [ ] trial repos deleted

## Cost notes
