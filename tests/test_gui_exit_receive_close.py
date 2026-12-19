"""Review 18.12 of the Goggles -> PC tab, item 5: every exit of the window process (a signal, a page drop, an exception,
the exit hook) closes the receive tab too (ReceiveApi._close: the recording is saved, a running service-mode step
begins nothing), after the existing order (session stop, wait, analog step) and also when an earlier step raised."""
import pytest

from gui import host


class Session:
    def __init__(self, calls, raises=None):
        self.calls, self.raises = calls, raises

    def close_for_exit(self):
        self.calls.append('close_for_exit')

    def clean_stop(self, reason):
        self.calls.append('clean_stop:' + reason)
        if self.raises is not None:
            raise self.raises

    def wait_ended(self):
        self.calls.append('wait')


class Receive:
    def __init__(self, calls, raises=None):
        self.calls, self.raises = calls, raises

    def _close(self, wait=30.0):
        self.calls.append('receive_close')
        if self.raises is not None:
            raise self.raises


class Desktop:
    def __init__(self, receive=None):
        if receive is not None:
            self.receive = receive


@pytest.fixture
def calls(monkeypatch):
    out = []
    monkeypatch.setattr(host, 'analog_closing', lambda: out.append('analog'))
    return out


def _program(calls, session_raises=None, receive=True, receive_raises=None):
    rx = Receive(calls, receive_raises) if receive else None
    return host.Program(Session(calls, session_raises), Desktop(rx), host.Bus())


@pytest.mark.parametrize('reason', ['signal', 'exception', 'exit'])
def test_every_exit_closes_the_receive_tab_after_the_existing_order(calls, reason):
    _program(calls)._exit_stop(reason)
    assert calls == ['close_for_exit', 'clean_stop:' + reason, 'wait', 'analog', 'receive_close']


def test_the_receive_tab_closes_also_when_the_session_stop_raises(calls):
    with pytest.raises(RuntimeError, match='stop failed'):
        _program(calls, session_raises=RuntimeError('stop failed'))._exit_stop('signal')
    assert calls == ['close_for_exit', 'clean_stop:signal', 'wait', 'analog', 'receive_close']


def test_the_exception_exit_closes_the_receive_tab(calls):
    _program(calls).on_exception()
    assert calls[-1] == 'receive_close'


@pytest.mark.parametrize('receive, raises', [(False, None), (True, RuntimeError('close failed'))],
                         ids=['no_receive_tab', 'close_raises'])
def test_a_missing_or_failing_receive_tab_never_blocks_the_exit(calls, receive, raises):
    _program(calls, receive=receive, receive_raises=raises)._exit_stop('signal')
    assert calls[:4] == ['close_for_exit', 'clean_stop:signal', 'wait', 'analog']
    assert calls[4:] == (['receive_close'] if receive else [])
