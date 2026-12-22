# Lane 180-report-email: the e-mail of Report a problem is required and kept (owner 17.12)

Owner's words (17.12): «В самой программе нужно сделать обязательным заполнением имейла. И если человек один раз
заполнил, то чтобы оно там все время было заполнено, а не каждый раз он свой имейл вводил. Это важно нам сделать,
чтобы … писал этим пользователям, что на такую-то ошибку, которую они тогда обнаружили, было выпущено такие-то там
правки».

Branch `wip/180-report-email` from `76b8cf4` (train-180). Window only (`gui/`); automatic reports, the console's
R/S keys and the self-check are untouched.

## Plan and what was done

1. Required field: `gui/report.py` `CONTACT_RE` / `contact_ok()` (form only: name@domain.tld, no spaces, no `..`,
   <= 200 = `feedback.CONTACT_MAX`); `screens/report.html` the same pattern (`const EMAIL`), Send off until it holds,
   `#rp-need` beside Send says why (`report.email_needed` / `report.email_bad`). `ReportApi.send()` refuses with
   `fail('no_contact')` too (a page call cannot get round it).
2. Texts at the field in 14 languages: `report.email_label`, `report.email_placeholder`, `report.email_why`,
   `report.email_needed`, `report.email_bad`, `py.report.no_contact`; put where `report.contact_optional` and
   `report.email_so_we_can_reply` were (both removed, unused now); inline English synced (`py -3.13 scripts/sync_shell_i18n.py`).
3. Kept: `report-contact.json` beside `settings.json` (`i18n.settings_path().with_name(...)`, %APPDATA%\ShramkoGogglesLink
   on Windows), a file of its own so stats/autotune that read settings.json never see it (legal note sect. 7: state
   apart from the program's settings). Written at Send (sent, queued or refused); `build()` answers `contact`; the page
   fills an empty field with it; `set_note(.., '')` (emptied field) deletes it at once.
4. G5: the field ticks group 5 (`feedback.Report.set_note`), `send()` requires a valid contact AND group 5, so the
   address always reaches the site's `parse_app_report` (keeps `contact` only with 5). The Copy fallback (a public
   GitHub issue) carries `"contact": "<email>"` (`masked()` in report.html).
5. Logs: no log line carries the address (only `report: built at`, `report: sending N bytes`); the note keeps its
   `<email>` mask; nothing but `gui/report.py` reads the kept file.

## Status

- [x] 1-5 code, texts, `gui/jsapi.py` docstrings (no new page method; contract unchanged)
- [x] new `tests/test_gui_180_report_email.py` (+ harness `tests/u180_report_email_fake_api.js`, headless Edge): 67 passed
- [x] affected window tests updated: `tests/test_gui_report.py` (3 sends now give an e-mail), `tests/u161_d1_fake_api.js`
      (build answers a kept e-mail); run with ui_rules(_c), u161_s2, u161_d1, i18n, contract, feedback_bundle,
      180_fund: 266 passed, rc 0 (`U:/Temp/goggles-video/180/report-email/tests-1.log`)
- [x] NEG on 76b8cf4: NEG OK, 63 failed / 4 passed on the old files (`neg.log`)
- [x] snapshots `U:/Temp/goggles-video/180/report-email/report-email-empty-1100x900.png`, `report-email-filled-1100x900.png`
      (script `shots_180_email.py` in the lane's scratchpad, through `edge()` of the test)
- [x] gates `--only G1,G2,G5,G6,LINKS`: 5 run, 0 failed, exit 0 (`gates.log`)
- Not run: the whole suite and other `tests/test_gui*.py` (lead's milestone run)

## Step 2 (lead, after the window was accepted)

6. Refused / error send: `feedback.send()` -> `_for_issue()` writes `<preview>-for-issue.txt` (`issue_bytes`: contact
   `<email>`, any other address `<email>`) and the result's path and text point at it; the preview stays the bytes
   that went. Window and console both.
7. Console R/N/S in the window's order: check, kept file and purpose sentence moved to `orchestrator/feedback.py`
   (`CONTACT_RE`, `contact_ok`, `contact_path`, `load_contact`, `save_contact`, `ready_contact`, `CONTACT_WHY`);
   `gui/report.py` delegates. Launcher: `report_with_kept_contact()` at R (offer and early keys),
   `ask_contact()` at N (purpose line; Enter keeps the earlier one, `-` deletes the kept file, never silently),
   `console_send()` at S (valid e-mail in group 5 from the file bytes, else one line; kept at S);
   `report_show()` prints `CONTACT_GIVEN` / `CONTACT_MISSING`. No console line or prompt names the address.
   Early keys (before a stream) have no N (no input() in the key thread, ADV-19 B1): S works with a kept e-mail,
   without one says where to write it (`CONTACT_NEEDED_EARLY`).
8. `tests/conftest.py`: autouse `_report_contact_in_tmp` (the kept file of a test is under tmp_path, never the owner's).

- [x] 11 new tests (2 issue file, 9 console) in `tests/test_gui_180_report_email.py`; `tests/test_feedback_offer.py`
      two sends now with a kept e-mail
- [x] new + affected (feedback*, report*, end_state, gui report/i18n/ui_rules/u161/contract/fund): 428 passed, rc 0 (`tests-2.log`)
- [x] NEG on 563cf0c (step 1 head), the 35 tests of `-k "console or refused or hand_edited"`: NEG OK, 11 failed
      (all step-2 tests) / 24 passed (`neg-2.log`); NEG on 76b8cf4 whole file: NEG OK (`neg-all.log`)
- [x] gates `--only G1,G2,G5,G6,LINKS`: 5 run, 0 failed, exit 0 (`gates-2.log`)

## For the lead (not done here)

- Legal basis: a required address cannot rest on consent (RODO art. 7(4): the report is conditional on it). The
  field names the purpose; the privacy text/FAQ should name the basis as handling the person's own report
  (art. 6(1)(b)/(f)) and the retention of app reports on the site (not named anywhere the window links to).
  Done on train-180 (owner 17.12, "the contact is not deleted, not after a year either"): the field (14 languages),
  `py.report.no_contact`, the console's N line (`feedback.CONTACT_WHY`), `CONTACT_GIVEN`/`CONTACT_NEEDED`, README and
  FAQ say: only to answer about this report and its fix; kept while Goggles Link is developed; deleted when the
  person asks, at zmei116@gmail.com (the site's safety page, part "app-report", and its FAQ); basis 6(1)(b)/(f) in
  README/FAQ. Test `test_the_address_is_kept_until_the_person_asks_and_every_text_says_where_to_ask`.
- A refused send's text (feedback.SendResult, shared with the console) says "attach the saved file to an issue": that
  file holds the address. Not changed (console text, all languages of the console).
- Native Mac app (`mac-app/`) and the console R/S flow: the e-mail stays optional there.

## Cost notes

- 180-report-email: most turns went to finding where contact/G5 travel (report.py -> feedback.Report -> site
  parse_app_report) and to the 14-language texts; a map line "report e-mail: gui/report.py -> feedback.Report.set_note
  -> site api/server.py parse_app_report g5" in docs/agent-map.md would have saved 4 greps.
- step 2: the console flow (on_key / report_offer / report_show / feedback.send) took 3 reads; the first NEG errored in
  the new conftest fixture on old feedback.py (fixed with getattr). A map line for the console report keys would help.
