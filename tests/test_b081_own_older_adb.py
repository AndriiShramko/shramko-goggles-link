"""B-081, review of 595c72f0 #5 and review round 2 R2-4: which adb counts as this program's own.

Ours: our adb, an adb inside this program's own unpack folder (sys._MEIPASS of the one-file build) or inside our work
folder %LOCALAPPDATA%\\ShramkoGogglesLink. Never a sibling %TEMP%\\_MEI<digits> folder: every PyInstaller one-file
program unpacks there, a phone-mirroring tool with its own adb too. Fakes only: no adb, no goggles.
"""
import sys

import pytest

import shramko_goggles_link as sl
import winpnp

TEMP = 'C:\\Users\\Synth\\AppData\\Local\\Temp\\'
MEIPASS = TEMP + '_MEI41234'
OURS = MEIPASS + '\\adb.exe'


class Adb:
    adb = OURS


@pytest.mark.parametrize('other, foreign', [
    (MEIPASS + '\\tools\\adb.exe', False),                                  # inside our own unpack folder
    ('C:\\Users\\Synth\\AppData\\Local\\ShramkoGogglesLink\\tools\\adb.exe', False),     # our work folder
    (TEMP + '_MEI98765\\adb.exe', True),             # R2-4: a sibling unpack folder may be any PyInstaller program's
    ('C:\\Program Files\\SuperDisplay\\adb.exe', True),                     # a mirroring program's own adb
    ('D:\\Other\\_MEI55555\\adb.exe', True),
    ('C:\\Users\\Synth\\AppData\\Local\\ShramkoGogglesLinkOther\\adb.exe', True),       # only our folder itself
])
def test_only_our_unpack_and_work_folders_are_ours(monkeypatch, other, foreign):
    monkeypatch.setenv('LOCALAPPDATA', 'C:\\Users\\Synth\\AppData\\Local')
    monkeypatch.setattr(sys, '_MEIPASS', MEIPASS, raising=False)
    monkeypatch.setattr(sl, 'log_only', lambda *a, **k: None)
    monkeypatch.setattr(winpnp, '_processes', lambda: [(7, 'adb.exe'), (9, 'adb.exe')])
    monkeypatch.setattr(winpnp, '_process_path', lambda pid: {7: OURS, 9: other}[pid])
    monkeypatch.setattr('shutil.which', lambda p: None)          # other_adb_running: `ours` is the path as given
    assert sl.other_adb_running(Adb(), winpnp) is foreign
