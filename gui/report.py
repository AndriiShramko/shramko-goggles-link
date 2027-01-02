"""Train GUI lane C: "Report a problem" over orchestrator/feedback.py (the console's R / 1-5 / N / S keys).

Nothing is rebuilt here: collection, scrubbing, the preview file, sending and the offline queue are feedback.py's;
the launcher's report_build() / report_send() are called. Nothing is sent without send() (the one consent), and
send() sends exactly the bytes of the last preview file, which is what preview() shows.

One thing differs from the console: the console records `sys.argv[1:]` (its own options). In the window that would be
`--gui`, so the report is built with the options of the session that ran (Session.last_options), passed to
report_build() as its explicit `argv` (lane A's launcher hook; `sys.argv` is never touched).
"""
import threading

import gui.jsapi as js
from gui import i18n
from gui.i18n import tr

ISSUES = 'https://github.com/AndriiShramko/shramko-goggles-link/issues'
OFFER_TEXT = {
    'error': ('Something went wrong. You can send a report; you see exactly what it contains first. Or let your own AI '
              'agent try the repair.'),
    'trouble': ('This run had trouble (%s). You can send a report; you see exactly what it contains first. Or let your '
                'own AI agent try the repair.'),
    'unclean': 'The last run did not end cleanly. You can send a report about it; nothing is sent unless you press Send.',
}

# 1.8.0 (owner 17.12): the e-mail of Report a problem is required, so the project can write back when the problem is
# fixed, and for nothing else (the text beside the field says so). The check, the kept file and the issue copy are
# feedback.py's (the console's R/S use the same); screens/report.html has the same pattern (tests check both agree).
# The address reaches the site with group 5 ticked by the field itself (feedback.Report.set_note): the site keeps
# `contact` only with group 5. Kept beside settings.json (i18n.settings_path: the program's settings folder).


def _fb():
    try:
        import feedback
    except ImportError:
        _launcher()                         # puts orchestrator/ on sys.path
        import feedback
    return feedback


def contact_ok(value):
    return _fb().contact_ok(value)


def contact_path(base=None):
    return _fb().contact_path(i18n.settings_path(base))


def load_contact(base=None):
    return _fb().load_contact(i18n.settings_path(base))


def save_contact(value, base=None):
    return _fb().save_contact(value, i18n.settings_path(base))


def _launcher():
    import shramko_goggles_link as sl
    return sl


class ReportApi(js.ReportApi):
    def __init__(self, session, emit, launcher=None, settings_base=None):
        self._session = session
        self._emit = emit
        self._sl = launcher
        self._base = settings_base          # None = the program's settings folder (tests: a temp folder)
        self._rep = None
        self._unclean_offered = False
        self._lock = threading.Lock()
        self._wrap_session_events()

    # -- plumbing -------------------------------------------------------------------------------------------
    def _sl_mod(self):   # private: pywebview exposes public methods to the page (adversary M3)
        if self._sl is None:
            self._sl = _launcher()
        return self._sl

    def _options(self):
        return [str(o) for o in (getattr(self._session, 'last_options', None) or [])]

    def _build_with(self, trigger):
        sl = self._sl_mod()
        prev = sl.FB.get('prev')
        if trigger == 'unclean' and prev:
            return sl.report_build(prev[0], prev[1], 'previous run', argv=self._options())
        running = bool(self._session is not None and self._session.busy())
        exit_class = {'error': 'error', 'trouble': 'stopped'}.get(trigger, 'running' if running else 'stopped')
        return sl.report_build(trigger if trigger != 'unclean' else 'user', sl.LOG.get('path'), exit_class,
                               argv=self._options())

    def _mark_built(self, rep):
        """Gap 2: one line in this run's log, `report: built at HH:MM:SS` (the time only). Not a progress mark:
        the window's thread is not the main loop (mark=False). A launcher without log_only is skipped."""
        try:
            import feedback
            self._sl_mod().log_only(feedback.built_line(rep), mark=False)
        except Exception:  # noqa: BLE001 - a log line never fails the build
            pass

    def _state(self):
        rep = self._rep
        path = rep.write_preview()          # every change writes a NEW preview file (ADV-19 M6)
        data = path.read_bytes()
        import feedback
        return js.ok(ticked=sorted(rep.ticked), groups=dict(feedback.GROUPS), preview=data.decode('utf-8'),
                     sha256=feedback.sha256(data), path=str(path), summary=rep.console_lines(),
                     contact_ok=self._contact_ready(rep))

    @staticmethod
    def _contact_ready(rep):
        """Send's condition: a valid address in the report and group 5 (the site's consent to keep it) ticked."""
        return contact_ok(rep.contact) and 5 in rep.ticked

    # -- the contract ---------------------------------------------------------------------------------------
    def build(self, trigger):
        if trigger not in js.REPORT_TRIGGERS:
            return js.fail('bad_trigger', tr('py.report.bad_kind', 'Unknown report kind {kind}.', kind=repr(trigger)))
        try:
            with self._lock:
                self._rep = self._build_with(trigger)
                self._mark_built(self._rep)
                return dict(self._state(), contact=load_contact(self._base))   # the field's value of the last report
        except Exception as e:  # noqa: BLE001 - the window shows text, never a trace
            return js.fail('build_failed', tr('py.report.build_failed', 'The report could not be prepared ({error}).', error=type(e).__name__))

    def toggle(self, group):
        with self._lock:
            if self._rep is None:
                return js.fail('no_report', tr('py.report.open_first', 'Open the report first.'))
            try:
                group = int(group)
            except (TypeError, ValueError):
                return js.fail('bad_group', tr('py.report.groups', 'Groups are 1 to 5.'))
            if group not in js.REPORT_GROUPS:
                return js.fail('bad_group', tr('py.report.groups', 'Groups are 1 to 5.'))
            self._rep.toggle(group)
            return self._state()

    def set_note(self, text, contact):
        with self._lock:
            if self._rep is None:
                return js.fail('no_report', tr('py.report.open_first', 'Open the report first.'))
            contact = str(contact or '').strip()
            if not contact:
                forget = self._rep.contact or load_contact(self._base)
                save_contact('', self._base)        # an emptied field forgets the kept address at once
                if forget:                          # lead 39 (F3): and in the saved copies of reports on this PC
                    _fb().scrub_previews(forget, getattr(self._rep, 'base', None))
            self._rep.set_note(str(text or ''), contact)
            return self._state()

    def preview(self):
        with self._lock:
            rep = self._rep
            if rep is None or not rep.last_path:
                return js.fail('no_report', tr('py.report.open_first', 'Open the report first.'))
            import feedback
            data = rep.last_path.read_bytes()
            return js.ok(preview=data.decode('utf-8'), sha256=feedback.sha256(data), path=str(rep.last_path))

    def send(self):
        with self._lock:
            rep = self._rep
            if rep is None or not rep.last_path:
                return js.fail('no_report', tr('py.report.open_first', 'Open the report first.'))
            try:
                contact = _fb().ready_contact(rep.last_path.read_bytes())   # what Send would send, not the form
            except OSError:
                contact = ''
            if not (contact and self._contact_ready(rep)):
                return js.fail('no_contact', tr('py.report.no_contact', 'Write your e-mail first: we use it only to answer you about this report and its fix.'))
            save_contact(contact, self._base)       # the next report starts with it (a failed write sends anyway)
            try:
                res = self._sl_mod().report_send(rep)
            except Exception as e:  # noqa: BLE001
                return js.fail('send_failed', tr('py.report.send_failed', 'The report could not be sent ({error}).', error=type(e).__name__))
            status = res.status
            if status in ('sent', 'queued', 'busy'):
                self._rep = None if status == 'sent' else rep
                return js.ok(sent=status == 'sent', queued=status in ('queued', 'busy'), status=status,
                             id=res.report_id or None, text=res.text)
            # the copied text goes into a public issue: there the path of the saved file passes the report's own rules
            public = res.text.replace(res.path, _fb().sanitise(res.path, rep.ctx)) if res.path else res.text
            return js.ok(sent=False, queued=False, status=status, id=None, text=res.text,
                         copy_text=public, issue_url=ISSUES, path=res.path)

    # -- offers (C3): where the console prints OFFER_* ------------------------------------------------------
    def _wrap_session_events(self):
        """Watch the session's own events: at its end, offer the report as the console's OFFER_ERROR / OFFER_TROUBLE
        did; once per process, offer the report about an unclean last run (UNCLEAN_LINE)."""
        s = self._session
        inner = getattr(s, '_emit_fn', None)
        if s is None or inner is None:
            return

        def chained(name, payload):
            try:
                inner(name, payload)
            finally:
                try:
                    self._on_event(name, payload)
                except Exception:  # noqa: BLE001
                    pass
        s._emit_fn = chained

    def _on_event(self, name, payload):
        if name not in ('status', 'session_end'):
            return
        sl = self._sl_mod()
        if not self._unclean_offered and sl.FB.get('prev'):
            self._unclean_offered = True
            kind = sl.FB['prev'][0]
            self._emit('report_offer', {'trigger': 'unclean', 'text': OFFER_TEXT['unclean']
                                        if kind != 'trouble' else sl.UNCLEAN_LINE['trouble']})
        if name != 'session_end':
            return
        path = sl.LOG.get('path')
        if not (payload or {}).get('clean', True):
            # 1.10.5: 'problem' = the reasons of this run for the Build it with us panel (community.scrub_problem takes
            # the personal parts out before they are shown)
            try:
                reasons = sl.trouble_reasons(path) if path and sl.FB.get('state') is not None else []
            except Exception:  # noqa: BLE001 - the offer comes without reasons from the log
                reasons = []
            why = ', '.join(reasons) or str((payload or {}).get('text_en') or (payload or {}).get('text') or '')
            self._emit('report_offer', {'trigger': 'error', 'text': tr('py.report.offer_error', OFFER_TEXT['error']),
                                        'problem': why})
            return
        if path and sl.FB.get('state') is not None:
            reasons = sl.trouble_reasons(path)
            if reasons:
                self._emit('report_offer', {'trigger': 'trouble', 'text': tr('py.report.offer_trouble', OFFER_TEXT['trouble'].replace('%s', '{reasons}'), reasons=', '.join(reasons)),
                                            'problem': ', '.join(reasons)})
