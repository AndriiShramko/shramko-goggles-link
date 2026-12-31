import importlib.util
import pathlib
import socket
import pytest

_SERVE_PATH = pathlib.Path(__file__).resolve().parents[1] / "clients" / "web" / "serve.py"
_SPEC = importlib.util.spec_from_file_location("serve", _SERVE_PATH)
serve = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(serve)


def test_busy_port_exits_nonzero_with_plain_message(tmp_path, capsys):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    busy_port = sock.getsockname()[1]
    try:
        code = serve.main(["--stream", str(tmp_path), "--port", str(busy_port)])
    finally:
        sock.close()

    out = capsys.readouterr().out
    assert code != 0
    assert str(busy_port) in out
    assert "--port" in out
    assert "Traceback" not in out


def test_second_server_on_same_port_fails(tmp_path):
    first = serve.make_server(str(tmp_path), str(_SERVE_PATH.parent), host="127.0.0.1", port=0)
    port = first.server_address[1]
    try:
        with pytest.raises(OSError):
            second = serve.make_server(str(tmp_path), str(_SERVE_PATH.parent), host="127.0.0.1", port=port)
            second.server_close()
    finally:
        first.server_close()


@pytest.mark.parametrize("bad_port", [99999, 0, -1])
def test_invalid_port_exits_nonzero_with_plain_message(tmp_path, capsys, bad_port):
    code = serve.main(["--stream", str(tmp_path), "--port", str(bad_port)])

    out = capsys.readouterr().out
    assert code != 0
    assert str(bad_port) in out
    assert "--port" in out
    assert "Traceback" not in out