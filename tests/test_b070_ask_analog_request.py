"""B-070 (1.8.4): "Ask for analog on <model>" opens the report as a request, never as an error.

1.8.3 sent it with "Last error: ..." in the note and trigger `error`, because the Analog panel's anaReport() emitted
report_open with its words in `error`. This file checks the panel's side (shell.html); what the report screen does
with a request, and with an error after it, runs in tests/test_b070_report_kind.py (the screen's real script in Node).
"""
from test_gui_ui_rules import SHELL, scripts


def _ana_report():
    return scripts(SHELL).split('function anaReport(key, vars){', 1)[1].split('\n  }', 1)[0]


def test_ask_for_analog_emits_a_request_not_an_error():
    body = _ana_report()
    assert "ggl.emit('report_open', {screen: anaEn('analog.title'), request: lines.join('\\n')})" in body
    assert 'error:' not in body
    assert "ask_analog: () => anaReport('analog.report.ask'" in scripts(SHELL)
