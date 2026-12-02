REVIEW: HOLD

Independent review of `ri-a-ci-build.md`, `ri-b-site-link.md`, `ri-c-watch-sign.md` (with 00-common RI
contracts 11, 15-18 and the vault decision "Защита готовых пакетов от подмены"). Reviewer: 2026-12-02.
One blocker, the rest are text changes. The structure of the plan (CI build, attestation, immutable
release in a separate repo, server 302, external watchdog) is sound.

## Blocker

B1. ri-a "Live gate items" 1 and stage 2/5 "Ready": the publish path is never rehearsed before the real release.
- Evidence: the rehearsal is "a throwaway tag `v0.0.0-ri`", but stage 2's first step "refuses unless ...
  `__version__` equals the tag", so that dry run stops at step one. `publish.yml` is first run on the real
  version. Immutable releases are permanent: "If you delete the immutable release, you can delete the tag,
  but you cannot reuse the same tag name" (docs.github.com/.../immutable-releases), and R39 forbids deletion.
  A wrong asset name, missing `SHA256SUMS` or bad notes on the first publish therefore burns the version
  number in `windows-x64-v<version>` for good, and the site/watch rules (exact URL regex) then refuse it.
- Change: (a) the version guard also accepts `v0.0.0-ri.<n>` tags when `__version__` is `0.0.0` on a
  throwaway branch, or the rehearsal runs in a fork; (b) a second public repo
  `shramko-goggles-link-downloads-test` with immutability on gets the full `publish.yml` -> release ->
  `official.json` -> `watch/check.py` -> `set_release.py --from-official` -> site redirect (local) chain
  before the first real publish; `publish.yml` takes the target repo from its own `github.repository`,
  so the same file runs in both. Live gate item 0: this rehearsal green.

## Major

M1. ri-a stage 2 "workflow_dispatch with input `tag`": rebuilds cannot work as written.
- Evidence: environment tag policies are matched against `GITHUB_REF` (docs.github.com/en/actions/reference/
  workflows-and-actions/deployments-and-environments); a dispatch from `main` has `refs/heads/main`, so
  environment `sign` (limited to `v*`) refuses, the attestation records `refs/heads/main`, and the
  `--source-ref refs/tags/v<version>` check in `rc_fetch.py`/`publish.yml` fails. The workflow file also
  comes from `main`, not from the tag.
- Change: drop the `tag` input; rebuild = `gh workflow run release-windows.yml --ref v<version>`; first
  step asserts `GITHUB_REF == refs/tags/v<__version__>`. Ancestry check needs `fetch-depth: 0`.

M2. ri-a stage 3 / 00-common "Open decisions": the lead's decision on required reviewers is missing, and
as placed it would gate the wrong thing.
- Evidence: stage 3 says only "environment `sign` holding `SIGNPATH_API_TOKEN`, deployment limited to tags
  `v*`"; no reviewer, and no environment on the downloads repo's publish job except the fallback secret.
  A job that references an environment waits before it starts (same docs page), so with the build and the
  sign step in one job the owner approves before anything is built, and before `SIGNING=on` the `sign`
  environment protects nothing.
- Change: split `release-windows.yml` into jobs build -> sign (environment `sign`, needs build, skipped
  while `SIGNING` off) -> attest; put environment `publish` with required reviewer `@AndriiShramko` on the
  publish job of `publish.yml` (the real gate); `check_repo_settings.py` checks both reviewers and that
  "prevent self-review" is OFF while the owner is the only reviewer (else he cannot approve his own run).
  List both clicks in "Needs the owner" (see M7).

M3. Threat "stolen maintainer token" (ri-a threat model rows "Workflow file", "Published file"): the plan
says "MFA required", but every gate is passable by one token.
- Evidence: a token of the owner account (the one agents' `gh` uses on the laptop) can push a `v*` tag
  (admin is the ruleset bypass), approve pending deployments through REST
  (`POST /repos/{o}/{r}/actions/runs/{id}/pending_deployments`), dispatch `publish.yml`, commit to
  `official.json` and edit `watch/check.py`; truth (official.json) and watcher live in the same trust
  domain. MFA protects the login, not an already-issued token. Only the SignPath approval (separate
  account) is independent, and only once signing is on.
- Smallest change: (a) `watch/check.py` alerts on every new release and every commit to `official.json`
  or `watch/**` in the downloads repo (owner sees any publication he did not expect; costs nothing);
  (b) the Monday alive message lists the current official hashes; (c) lead's laptop `gh` token becomes a
  fine-grained PAT on the two repos without Administration and without Environments rights, so it cannot
  change rulesets/environments; approvals happen in the owner's browser. Say the residual risk in the
  threat model.

M4. ri-a stage 3 "CODEOWNERS ... code-owner review": likely unworkable with one account.
- Evidence: GitHub does not let a PR author approve his own PR. If lanes push and open PRs as
  AndriiShramko (as the rest of the train does), "PR required, code-owner review" blocks every merge, admin
  bypass becomes routine, and layer 1 ("Workflow сборки правит только владелец") is decorative.
- Change: either a machine user for agents (owner reviews in browser; also gives M3(c) for free) or
  ruleset with PR required + no force push + no deletion, without the approval count, and say that the G6
  hard notice + lead sign-off line is the actual control. Decide one, write it in `SETTINGS.md`.

M5. Downloads repo settings are not checked anywhere (00-common release order step 2, ri-a stage 3).
- Evidence: `SETTINGS.md`/`check_repo_settings.py` cover "ruleset on `main`" of the main repo only; the
  downloads repo gets "enables release immutability ... no collaborators" once, by hand. Force-push of its
  `main` rewrites `official.json` history; immutability "applies only to future releases" and is a
  setting an admin can turn off.
- Change: `check_repo_settings.py --repo` run on both repos; downloads repo: immutability on, ruleset on
  `main` (no force push, no deletion), tag ruleset on `*-v*`; `watch/check.py` fails when a release read
  back has `immutable: false` (already) and when the repo setting is off.

M6. Form bypass beyond what the owner accepted (ri-a stage 7, ri-b stage 6, vault "Цена решения").
- Evidence: the owner accepted a public repo found "только те, кто ищет специально". But `docs/VERIFY.md`
  in the main repo names `AndriiShramko/shramko-goggles-link-downloads` and README "Download" links it:
  Facebook -> main repo -> README -> VERIFY -> downloads repo Releases, three clicks, no form. The 302
  `Location` also exposes a stable URL whose pattern (contract 18) predicts every future version. Rollback
  (ri-b stage 6) only re-routes the site; with R39 every published asset stays public forever, so rollback
  cannot close the leak the threshold measures.
- Change: VERIFY.md verifies with `certutil` against the hash on the site and `gh attestation verify
  <exe> -R AndriiShramko/shramko-goggles-link --signer-workflow ...` (attestations live in the main
  repo), no downloads-repo name; `gh release verify-asset` stays in the downloads repo README only. ri-b
  stage 6 says plainly: rollback stops new versions going to GitHub; already published ones remain
  downloadable without the form (R39), owner told in that one line.

M7. Leakage count is biased by our own tools (ri-b stage 5 vs ri-c stage 1c).
- Evidence: the watcher downloads "the newest version per platform ... in full" daily straight from
  GitHub and `verify-live.mjs` does too: about 30+ GitHub downloads per 28 days per platform with no
  server start, i.e. a third of the "more than 100" threshold, and more than 50 % on its own at low traffic.
- Change: the watcher fetches through the site `/dl/` link (counted as a server start, tagged test) or
  `watch-state.json` counts its own downloads and the admin view subtracts them; same for verify-live.

M8. SignPath condition missing from ri-c "External facts": reputation.
- Evidence: https://signpath.org/terms: for executable programs "we require a certain verifiable
  reputation"; also the privacy statement "must be described on its download page". A gated download has
  no public download counter.
- Change: `signpath-application.md` cites reputation evidence (GitHub stars/forks/contributors, merged
  outside PRs, lead counts from the admin, posts); ri-b stage 4 puts the privacy sentence and "Code
  signing policy" link on the page itself when signed.

## Minor

m1. ri-c stage 3 / 00-common: per release the owner clicks up to three times (env `sign`, SignPath, env
    `publish`) for one decision. SignPath already "needs manual approval"; the `sign` reviewer may be
    dropped once SignPath is on if the lead agrees (his decision stands until then).
m2. ri-c stage 1: `official.json` laptop entries (1.2.0, 1.3.0) have no tag; `check.py` "for each entry,
    the release by its tag" must skip them; add a fixture.
m3. ri-c stage 1b: 96 test leads a day land in the site's lead store/admin; `X-Drony-Test: 1` tells a
    cloaking server who is asking (admitted). Rotate the e-mail pattern, purge test leads after 7 days.
m4. ri-a stage 2: forbid `actions/cache` and `setup-python cache:` in `release-windows.yml` (cache
    entries written by `main` runs are readable by tag runs); add to `test_workflow_rules.py`.
m5. ri-a stage 6: PyInstaller documents `SOURCE_DATE_EPOCH` for the PE timestamp and `PYTHONHASHSEED`
    (pyinstaller.org/en/stable/advanced-topics.html); set both always in CI, it costs nothing and makes the
    two-run comparison meaningful.
m6. ri-b stage 3/7: binding the token to the file name invalidates links issued in the 30 minutes before
    the deploy; such a user lands on the form again. Acceptable; say it in the deploy note.
m7. ri-a stage 5 fallback: whether `GITHUB_TOKEN` can download another repo's artifacts is still open;
    actions/download-artifact README shows a PAT "with actions:read permissions on target repo". Plan the
    `MAIN_ACTIONS_READ` path as the default, not the fallback.

## Failed rollout as a user sees it

GitHub release not yet immutable/visible or URL typo: `/dl/` 302 to a 404 (ri-b stage 1 regex prevents
other hosts, not a wrong-but-valid tag). Keep the server copy of the previous version for 30 days (planned)
and make `--check` refuse a `github` entry whose release does not answer before the deploy.

## Checked and sound

- Required reviewers on public repos available on all plans; protection rules hold the job before it starts.
- Immutable releases: assets and tag locked, deletion possible but tag name retired; draft-then-publish.
- No `pull_request*` triggers, top-level `permissions: {}`, SHA pins, `persist-credentials: false`; no
  secret reachable from fork PRs. Attest after sign names the published bytes.
- Pull model for publish; attestation, not transport, as the guard; hash = G8 hash = attested hash.
- Site server no longer holds the file; 302 Location checked byte for byte by an external watcher.
- No contradiction with the owner's decisions: form mandatory, separate downloads repo, nothing in the
  main repo's Releases, 1.3.0 by today's scheme; rollback threshold matches the lead's numbers.

## Not verified

- How agents authenticate to GitHub today (owner account token or not): M3/M4 depend on it.
- SignPath apply form fields; whether the goggles service-mode feature is read as "circumvent security".
- Whether `GITHUB_TOKEN` counts weekly commits as activity against the 60-day schedule disable.
- Exact `digest` format of release assets; whether HEAD requests raise `download_count`.
