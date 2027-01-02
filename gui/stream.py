"""Lane A: the one live session of the window process and the single exit path S1 (`Session.clean_stop`).

A session is the launcher's own path, `shramko_goggles_link.main()`, run in one worker thread with the options the
console would get (no flag is re-implemented, no launcher process is spawned). `LauncherCore` is the only place that
knows the launcher; `Session` drives any object with the same six methods, so tests use a fake core (no USB).

S1, one clean stop for every exit (plan section 1). Stop, the window close, an exception in the window thread,
SIGTERM and interpreter exit all call `Session.clean_stop(reason)`, which does what the console's Ctrl+C does:
  0. `core.begin_stop()`: from here the session thread starts no new deploy round and sends no adb query after a
     lost connection (the launcher's own `park_if_deadman_stopping` points raise KeyboardInterrupt instead).
  1. `core.request_stop()`: the dead-man stop request (deploy_goggles3.request_stop: the watchdog on the goggles
     stops at once), only while a receiver of this session runs, bounded like deadman's; sent first, as deadman
     sends it, so it never lands after the stop finished (a stale stop file for the next session).
  2. `core.interrupt(thread)`: KeyboardInterrupt into the session thread, as Ctrl+C raises it in the console's main
     thread; the launcher's own `finally` runs `stop_once()` (stop the receiver, SELinux back to enforcing,
     /vendor read-only) and `eyepiece_pc.web360_stop(args)`. Never sent once that `finally` has begun.
  3. join the session thread, bounded (JOIN_S covers stop_receiver's 5-11 s).
  4. joined: `core.stop_once()` exactly once from here (a no-op after the launcher's own stop; stop_receiver is
     safe to call again), then `core.web360_stop()` (safe twice). Not joined (a step hangs): nothing is called
     concurrently with the launcher's own stop; the goggles' watchdog and keep-alive time-out finish it.
The stop is idempotent: a second caller while it runs waits for the same result; with no session it returns at once.
A second start while a session runs or stops is refused with `busy` and starts nothing.
"""
import contextlib
import os
import re
import sys
import threading
import time
import traceback

from gui import argates_goggles, i18n
from gui import jsapi as js

try:            # gui/texts.py comes with lane u161-ux (train 1.6.1); this branch alone does not have it yet
    from gui import texts
except ImportError:  # pragma: no cover - the same words as u161-ux's gui/texts.py (8aa890c) until that merge
    class texts:  # noqa: N801 - stands in for the module, same names
        CONSENT_CODE = 'goggles2_needs_consent'
        SWITCH_ON_HINT = 'Switch the goggles on (screen lit). The program goes on by itself once they answer.'
        AT_THE_MOMENT = (
            ('The goggles are connected but not answering yet', SWITCH_ON_HINT),   # Goggles 3
            ('Control handshake timed out', SWITCH_ON_HINT),                      # Integra / Goggles 2, engine
        )

JOIN_S = 25.0                 # stop_receiver takes 5-11 s (orchestrator/deadman.py); the join never waits longer
START_WAIT_S = 15.0           # run_session waits this long for the launcher's own checks (refused vs started)
REQUEST_BUDGET_S = 2.7        # = deadman.EXIT_BUDGET_S - 0.3: the dead-man request is given as long as there
REQUEST_TIMEOUT_S = 2.5       # = deadman.REQUEST_TIMEOUT_S: the one adb command

PROBLEM_TEXT = 'The session stopped with a problem.'
NOT_STARTED_TEXT = 'Nothing was started.'
BUSY_TEXT = 'A session is already running. Stop it first.'
STOPPING_BUSY_TEXT = 'The previous session is still stopping. Wait a moment and start again.'
STARTING_TEXT = 'Starting...'
STOPPING_TEXT = 'Stopping: the goggles go back to their own state...'
STOPPED_TEXT = 'Stopped. The goggles are back to their own state.'
# 183-stopfix R1 / 5c: the window's stop ended, but the launcher's own checked stop could not confirm that the goggles are
# back (adb offline at the stop, the watchdog did not finish and SELinux still reads permissive, a receiver left, a cut
# stop step): never the success words then (shramko_goggles_link.stop_unconfirmed, LauncherCore.stop_end)
STOP_UNCONFIRMED_TEXT = ('The session stopped with a problem: this program could not confirm that the goggles are back '
                         'to their own state. Switch the goggles off and on before you fly (hold the power button, '
                         'switch off, switch on). If something still looks wrong after that, send a report.')
# u164 I2: the Goggles 2 / Integra path reads no goggles state, so its stop never claims the goggles went back.
BRIDGE_STOPPING_TEXT = 'Stopping...'
BRIDGE_STOPPED_TEXT = 'Stopped.'


def stop_texts(kind):
    """(stopping, stopped) for this kind of session."""
    if kind == 'uninstall':
        return STOPPING_TEXT, texts.UNINSTALL_STOPPED_TEXT
    if kind == 'restore_usb':                # this PC's USB driver: nothing is said about the goggles' own state
        return BRIDGE_STOPPING_TEXT, texts.RESTORE_STOPPED_TEXT
    return (BRIDGE_STOPPING_TEXT, BRIDGE_STOPPED_TEXT) if kind == 'bridge' else (STOPPING_TEXT, STOPPED_TEXT)
def late_text(kind):
    """The answer to a stop that did not finish in time. A removal can wait before any stop request is sent, so nothing
    is said about how soon the goggles go back."""
    return texts.UNINSTALL_LATE_TEXT if kind == 'uninstall' else STOP_LATE_TEXT


NOTHING_RUNS = 'Nothing is running.'
# review 28 R1-1: the answer's `text` is shown (translated); code decides on this code, never on the text
NOTHING_RUNS_CODE = 'nothing_runs'
STOP_LATE_TEXT = ('The stop did not finish in time. The goggles return to their own state by themselves within '
                  'about 20 s; switch them off and on if the picture stays.')
ENDED_TEXT = 'The session ended.'
# FA2-2a (G8 A2, lead 26): the program's exit never ends the process while a session thread still runs.
CLOSING_TEXT = 'The program is closing: nothing new is started.'
RECEIVING_TEXT = 'The Goggles → PC tab is receiving the goggles\' picture. Stop it there first.'   # lane 181-recv
AR_BUSY_TEXT = 'Shramko FPV AR is flying with these goggles. End the flight there, then press Start again.'
ANALOG_BUSY_TEXT = 'The Analog FPV panel is using the goggles. Start again when it is done.'
ANALOG_AFTER_TRY_TEXT = ('Analog FPV may still run on the goggles. Switch the goggles off and on (or press End in '
                         'Analog FPV), then press Check my goggles and start again.')
ANALOG_KEEP_TEXT = ('Analog FPV (Keep) is installed on goggles used with this PC. To use the PC screen, press Start again'
                    ' and agree to pause Analog FPV until you switch the goggles off. Or open Analog FPV, press Remove, then switch the goggles off and on.')
ANALOG_POWER_CYCLE_TEXT = ('Analog FPV may still run on the goggles until they are switched off. Switch the goggles '
                           'off and on, then press Check my goggles and start again.')
# 1.8.1: Keep on N3 / Goggles 2 (gui/analog.py keep_gate 'keep_model'): no record gives a way to pause it there
ANALOG_KEEP_MODEL_TEXT = ('Analog FPV (Keep) is installed on these goggles, and this program cannot pause it on this '
                          'model yet, so the PC screen did not start. To use the PC screen, remove Analog FPV in the '
                          'Analog FPV panel first; you can Keep it again later.')
ANALOG_GATE_TEXTS = {'after_try': ANALOG_AFTER_TRY_TEXT, 'keep': ANALOG_KEEP_TEXT, 'keep_model': ANALOG_KEEP_MODEL_TEXT,
                     'power_cycle': ANALOG_POWER_CYCLE_TEXT}   # gui/analog.py pc_screen_gate(); else ANALOG_BUSY_TEXT
# Lane 190 H1: Raven (its own copy of tinkerglass' daemon) runs on the goggles. = orchestrator/foreign_mods.py RAVEN_TEXT,
# the refusal deploy raises (pinned equal by tests/test_190_foreign_mods.py). The 13 translations are machine made.
RAVEN_RUNNING_TEXT = ('Raven is running on these goggles, and only one program can use their screen, so the PC screen did not '
                      'start. Remove Raven first: on the goggles press "More > Uninstall Raven", or in its web flasher press '
                      '"Remove RAVEN". Then switch the goggles off and on and start again.')
# B-001: wtfosG3 left in the goggles' memory. = orchestrator/foreign_mods.py WTFOS_TEXT (pinned equal by a test)
WTFOS_RUNNING_TEXT = ('wtfosG3 / ThirdParty is still running on these goggles, and it can cut the connection after some '
                      'seconds, so the PC screen did not start. Switch the goggles off and on, do not start the other '
                      'program again, then press Start.')
# 172-keep-screen: a PC screen start on goggles with Analog FPV (Keep) asks P1 (orchestrator/tg_coexist.py TEXTS['P1'],
# the same words; tests/test_gui_keep_screen_172.py pins them) instead of the Remove text. The page (shell.html
# analogPause) shows it with Continue / Cancel; Continue = home.pause_analog(True), then the same start again.
ANALOG_PAUSE_TEXT = ("These goggles have Analog FPV (Permanent). The PC screen pauses it: ANALOG leaves the goggles' "
                     'menu until you switch the goggles off and on. A running hotspot or Screen Cast ends too. Continue?')
ANALOG_PAUSE_CODE = 'analog_pause'
# 1.8.0 B-001: the launcher stopped after LINK_DROP_MAX short connections in a row (its LINK_DROP_TEXT, the goggles
# stopped first); the end carries this code and the page offers Try again (the bar's Start with the same settings)
RECONNECT_LIMIT_CODE = 'reconnect_limit'
RECONNECT_LIMIT_PART = 'kept ending soon after the start, so this program stopped'
# review-39 F1: the same stop when the last of them was goggles on USB that did not go into service mode in time (its
# SERVICE_MODE_STOP_TEXT): the page asks Try again with that reason and advice, not the cable's
SERVICE_MODE_LIMIT_CODE = 'service_mode_limit'
SERVICE_MODE_LIMIT_PART = 'did not go into service mode within'
# 172-c m5: the end card of a session that ended at P1 states what happened (the question lives only in the dialog, so
# after Cancel no "Continue?" stays on the card without a button)
ANALOG_PAUSE_END_TEXT = ('These goggles have Analog FPV (Permanent). It was left running, so the PC screen did not '
                         'start.')
PAUSE_KINDS = ('picture', 'web360', 'play360')     # the Goggles 3 PC screen sessions (the launcher's coexist path C)
PAUSE_YES_S = 120.0     # the person's yes holds for the next start within this time, and for that one start only
# 172 item 1: goggles with Analog FPV (Permanent) this PC's panel never saw (put on by another PC: no Keep fact) pass the
# gate; deploy asks P1 through WindowHooks.ask_pause, which says no (nobody was asked) and marks the end
# ANALOG_PAUSE_CODE. That end is the person's choice point, not a failure: clean, P1 text (never the console's P1_win
# words with --cli), the page asks P1 on session_end and Continue (home.pause_analog(True)) runs the same start again.
PAUSE_ANALOG_FLAG = '--pause-analog'   # shramko_goggles_link.PAUSE_ANALOG_FLAG: the console's yes; the window asks itself


def _analog_gate(bus=None, pause_ok=False):
    """gui/analog.py pc_screen_gate(bus): None, or why the PC screen must not start now. `bus`: this session's
    --goggles bus name (D2 key), None when not chosen. `pause_ok`: the person's yes to P1 for this start. A build
    without the panel has no analog run to wait for; a gate that fails otherwise keeps the goggles to the panel."""
    try:
        from gui import analog
    except ImportError:
        return None
    try:
        return analog.pc_screen_gate(bus, pause_ok=True) if pause_ok is True else analog.pc_screen_gate(bus)
    except Exception:  # noqa: BLE001
        return 'analog_busy'


def _pause_scope(on):
    """The session thread's P1 consent (gui/analog.py pause_consent): the launcher's own gate in main() sees it."""
    try:
        from gui import analog
    except ImportError:
        return contextlib.nullcontext()
    return analog.pause_consent(on is True)
EXIT_WAIT_TEXT = ('Stopping: the goggles finish their current step safely, then the program closes. '
                  'Keep the cable in.')
EXIT_WAIT_SLICE_S = 0.5
EXIT_WAIT_MAX_S = 90.0        # review of b99dae91 item 3: then the window-close wait goes on only while it must


def clock_text(t=None):
    """Wall-clock time with milliseconds for the stop trace lines (HH:MM:SS.mmm)."""
    t = time.time() if t is None else t
    return time.strftime('%H:%M:%S', time.localtime(t)) + '.%03d' % int((t % 1) * 1000)


_MASK = {}       # the masking context of this process (feedback.make_ctx: user and PC names, home folders, a salt)
MASK_FAILED = '(text not kept: it could not be masked)'


def prepare_mask():
    """183-stopfix review 5: the full masking context (feedback.make_ctx asks Windows for the account's display name,
    GetUserNameExW, which can wait on a domain controller) is built at the session's start in the session thread
    (Session._worker), never in the Stop path. Never raises."""
    try:
        import feedback
        if _MASK.get('ctx') is None:
            _MASK['ctx'] = feedback.make_ctx()
    except Exception:  # noqa: BLE001
        pass


def masked(text):
    """183-stopfix item 4 (review of 182-stopreconnect): a stop trace line carries a step's error text (adb's words, an
    exception), which may hold a serial, a user path or the PC name. It goes through the report's own masking first
    (orchestrator/feedback.sanitise, the rules every report line passes). Never raises; if masking fails the text is
    left out, never written as it was."""
    try:
        import feedback
        ctx = _MASK.get('ctx') or _MASK.get('quick')
        if ctx is None:      # review 5: before prepare_mask() ran: no display-name call here (full_name given)
            ctx = _MASK['quick'] = feedback.make_ctx(full_name='')
        return feedback.sanitise(str(text), ctx)
    except Exception:  # noqa: BLE001
        return MASK_FAILED
WAITING_TEXT = 'Waiting for the goggles...'
PICTURE_TEXT = 'The goggles are showing your screen.'

# U4 (plan section 13): every session 'status' event also says which step runs. step = plain words, step_id = stable
# id, step_n of steps_total, since = time.monotonic() when the step began (HomeApi.status() adds `now` for elapsed).
# `state` and `text` keep their stage-1 meaning: text is the state's own sentence below, not the step.
STATE_TEXT = {'starting': STARTING_TEXT, 'waiting': WAITING_TEXT, 'picture': PICTURE_TEXT, 'stopping': STOPPING_TEXT}
STEPS = {                     # step_id: (state, step_n, steps_total, plain words)
    'starting': ('starting', 0, 5, 'Starting'),
    'looking': ('waiting', 1, 5, 'Looking for the goggles'),
    'service': ('waiting', 2, 5, 'Switching the goggles to service mode'),
    'install': ('waiting', 3, 5, 'Installing the receiver in the goggles'),
    'picture': ('waiting', 4, 5, 'Starting the picture'),
    'confirmed': ('picture', 5, 5, 'Picture confirmed'),
    'switch_on': ('waiting', 1, 5, 'Waiting for the goggles to answer'),    # texts.AT_THE_MOMENT (u161-ux item 4)
    'no_driver': ('waiting', 2, 5, "Waiting for Windows to set up the goggles' USB connection"),   # B-075
    'request': ('stopping', 1, 3, 'Asking the goggles to stop'),
    'receiver': ('stopping', 2, 3, 'Stopping the receiver'),
    'selinux': ('stopping', 3, 3, 'Returning the goggles to their own state'),
}
STOP_STEPS = ('request', 'receiver', 'selinux')
# 1.10.4 (lane 1103-remove-button): the two removal sessions have no picture and no receiver install, so their own rows
UNINSTALL_STEPS = {
    'starting': ('starting', 0, 3, 'Starting'),
    'looking': ('waiting', 1, 3, 'Looking for the goggles'),
    'switch_on': ('waiting', 1, 3, 'Waiting for the goggles to answer'),
    'no_driver': ('waiting', 1, 3, "Waiting for Windows to set up the goggles' USB connection"),
    'service': ('waiting', 2, 3, 'Switching the goggles to service mode'),
    'remove': ('waiting', 3, 3, "Removing this program's files from the goggles"),
    'request': STEPS['request'], 'receiver': STEPS['receiver'], 'selinux': STEPS['selinux'],
}
RESTORE_STEPS = {
    'starting': ('starting', 0, 2, 'Starting'),
    'looking': ('waiting', 1, 2, "Looking at the goggles' USB driver"),
    'windows': ('waiting', 2, 2, 'Windows asks for permission: click Yes. Then it takes a few seconds.'),
    'request': ('stopping', 1, 2, BRIDGE_STOPPING_TEXT),
    'receiver': ('stopping', 2, 2, BRIDGE_STOPPING_TEXT),
}
# The calm line stage 3b's progress block shows once a step runs longer than its usual time (its default 20 s; no
# per-step `usual_s` is sent: none was measured). Owner's U4 words for the start; the stop's from STOP_LATE_TEXT.
FIRST_START_HINT = 'The first start can take up to ~40 s.'
STOP_HINT = 'If this takes long, the goggles return to their own state by themselves within about 20 s.'
# B-075 (1.8.4): the launcher's NO_DRIVER_TEXT / NO_INTERFACE_TEXT state (on USB, no MI_04): its own step and hint, so
# the step's timer never runs under "The first start can take up to ~40 s." while Windows has no driver for the goggles
NO_DRIVER_HINT = ('Plug the cable into another USB port on the PC itself, then switch the goggles off and on again. '
                  'If that does not help, restart the PC.')
STEP_HINT = {'looking': 'Switch the goggles on and connect them to this PC with a USB cable.',
             'service': FIRST_START_HINT, 'install': FIRST_START_HINT, 'picture': FIRST_START_HINT,
             'request': STOP_HINT, 'receiver': STOP_HINT, 'selinux': STOP_HINT, 'switch_on': texts.SWITCH_ON_HINT,
             'no_driver': NO_DRIVER_HINT}
# what to do now (the "at the moment" hint), not a "taking long" line: shown after 1 s, not the block's default 20 s
# B-075 (lead, review of 595c72f0): 'no_driver' begins with the launcher's first line after ~30 s of settling; its
# advice (NO_DRIVER_HINT) shows 60 s later, at the launcher's NO_DRIVER_ADVICE_S (90 s without MI_04), not at once
STEP_USUAL_S = {'switch_on': 1, 'no_driver': 60}
# The launcher's own milestone lines (say() / log_only(), leading spaces stripped) that begin a step. The other
# steps come from the hooks: looking = instance guard, service = stream_rounds begins (reach_service_mode),
# confirmed = on_picture, request / receiver = the window's stop (S1 steps 1 and 2).
LINE_STEPS = (
    ('Waiting for the goggles', 'looking'),              # AbsentWait; also after a lost cable
    ('Goggles found on USB', 'service'),
    ('Windows shows the goggles on USB, but', 'no_driver'),      # B-075: NO_DRIVER_TEXT, NO_INTERFACE_TEXT
    ('Still waiting for Windows to set up the goggles', 'no_driver'),   # NO_DRIVER_STILL_TEXT
    ('The goggles are back on USB', 'service'),
    ('Service mode is on. Installing the receiver', 'install'),
    ('Receiver is running. Starting the picture', 'picture'),
    ('bridge stopped', 'selinux'),                       # deploy_goggles3.stop_receiver, then restore_enforcing
)
UNINSTALL_LINE_STEPS = tuple(r for r in LINE_STEPS if r[1] not in ('install', 'picture')) + (
    ('Service mode is on. Removing the receiver files', 'remove'),)       # shramko_goggles_link.main, --uninstall
RESTORE_LINE_STEPS = (('Windows will now ask', 'windows'),)               # shramko_goggles_link.ELEVATION_WAIT_LINE
# kind: (steps, hints, usual times, line steps, the state's sentence per step)
REMOVAL_TABLES = {
    'uninstall': (UNINSTALL_STEPS, {k: v for k, v in STEP_HINT.items() if k not in ('service', 'install', 'picture')},
                  STEP_USUAL_S, UNINSTALL_LINE_STEPS, {k: UNINSTALL_STEPS[k][3] for k in ('service', 'remove')}),
    'restore_usb': (RESTORE_STEPS, {}, {}, RESTORE_LINE_STEPS,
                    {k: RESTORE_STEPS[k][3] for k in RESTORE_STEPS if k != 'starting'}),
}
# F3 / U5 (lead 26, G8 B): the Goggles 2 / Integra session ('bridge', orchestrator/bridge_goggles2.py) has no service
# mode, receiver or SELinux step; its own lines say where it is. Same step ids where the meaning is the same (looking,
# confirmed, the window's stop steps request / receiver), so the stop logic above is shared.
BRIDGE_KIND = 'bridge'
BRIDGE_WAIT_HINT = 'On the goggles open More > DJI Virtual Flight and keep that screen.'
# 185-b082-d6: bridge_goggles2.SESSION_HELD_TEXT (the goggles refuse a new session after a capture end). Its 13 non-English
# values, and those of step 'held', are machine translations until a native speaker checks them
BRIDGE_HELD_HINT = ('The goggles do not accept a new picture connection yet. The program waits and tries again by itself, '
                    'for about a minute; leave the goggles connected.')
# Train 1.6.1 (lane u161-f1, owner 05.12: "the window acted as if it works, the goggles kept the DJI Virtual Flight
# screen"): the bridge only knows that it SENDS; no packet of the goggles says "displayed". So no 'confirmed' step and
# never PICTURE_TEXT on this path: 'sending' (state 'picture', so Stop works) with BRIDGE_SENDING_TEXT, and after
# BRIDGE_CHECK_S the same step with BRIDGE_CHECK_HINT added ('sending_check'); nothing can take that hint back.
BRIDGE_SENDING_TEXT = 'Sending the picture to the goggles…'
BRIDGE_CHECK_HINT = 'If the goggles still show the Virtual Flight screen, press Stop and Start again.'
BRIDGE_CHECK_S = 5.0
BRIDGE_STEPS = {
    'starting': ('starting', 0, 3, 'Starting'),
    'encoder_test': ('starting', 0, 3, 'Testing the video encoder on this PC'),   # stage C prewarm, before USB
    'looking': ('waiting', 1, 3, 'Waiting for DJI Virtual Flight on the goggles'),
    'held': ('waiting', 1, 3, 'Waiting for the goggles to accept the picture'),
    'usb': ('waiting', 1, 3, 'Waiting for the goggles on USB'),
    'answered': ('waiting', 2, 3, 'Starting the picture'),
    'sending': ('picture', 3, 3, 'Sending the picture to the goggles'),
    'sending_check': ('picture', 3, 3, 'Sending the picture to the goggles'),
    'switch_on': ('waiting', 1, 3, 'Waiting for the goggles to answer'),    # texts.AT_THE_MOMENT
    'request': ('stopping', 1, 2, 'Stopping the picture'),
    'receiver': ('stopping', 2, 2, 'Closing the link to the goggles'),
}
BRIDGE_STEP_TEXT = {'sending': BRIDGE_SENDING_TEXT, 'sending_check': BRIDGE_SENDING_TEXT,
                    'request': BRIDGE_STOPPING_TEXT, 'receiver': BRIDGE_STOPPING_TEXT}   # the hint is shown once (u164 I1)
BRIDGE_STEP_HINT = {'looking': BRIDGE_WAIT_HINT, 'usb': STEP_HINT['looking'], 'sending': BRIDGE_CHECK_HINT,
                    'sending_check': BRIDGE_CHECK_HINT, 'switch_on': texts.SWITCH_ON_HINT, 'held': BRIDGE_HELD_HINT}
BRIDGE_USUAL_S = {'looking': 1, 'held': 1,   # what to do now, not a "taking long" line: shown after 1 s, not 20 s
                  'sending': int(BRIDGE_CHECK_S), 'sending_check': int(BRIDGE_CHECK_S), 'switch_on': 1}
BRIDGE_LINE_STEPS = (            # bridge_goggles2 say() / log_only() lines (leading spaces stripped)
    ('Testing the video encoder on this PC', 'encoder_test'),   # bridge_goggles2.PREWARM_TEXT (stage C)
    ('Waiting for the goggles on USB', 'usb'),           # wait_for_device, Reporter.on_waiting before the 1st session
    ('Still waiting for the goggles on USB', 'usb'),
    ('The goggles left USB', 'usb'),                     # LOST_TEXT
    ('The USB link ended', 'looking'),                   # the link failed, the device may still be on USB (R5)
    ('The goggles are back on USB', 'looking'),          # BACK_TEXT
    ('On the goggles, open More > DJI Virtual Flight', 'looking'),   # VIRTUAL_FLIGHT_HINT
    ('Still waiting for More > DJI Virtual Flight', 'looking'),
    # SESSION_HELD_TEXT, by the engine's row: the window line itself is said once per run
    ("[bridge] {'event': 'waiting', 'message': 'The goggles do not accept a new picture connection yet", 'held'),
    ("[bridge] {'event': 'ready'", 'answered'),          # the identity answered E3T ZV900 / ZV901
    ('The picture is back', 'sending'),                  # sent again after a reconnect; not seen on the goggles
    ('Stopped. Nothing more is sent to the goggles', 'receiver'),   # STOP_TEXT (the run ended)
    ('Stopped after ', 'receiver'),                      # SECONDS_STOP_TEXT
)
# B-130 (1.10.4): the N3 sessions (goggles.n3_stream, n3_analog) have their own lines ("[n3] ..."); no row above matches one
# of them, so the window said "Looking for the goggles, step 1 of 5" while the picture ran. Their steps, by those lines.
# As on the bridge path the PC knows that it sends, not what the goggles show: N3_PICTURE_TEXT says that much.
N3_PICTURE_TEXT = 'The picture is running: this PC sends its screen to the goggles.'
N3_ACCESS_HINT = 'The goggles leave USB for a moment and come back by themselves. Keep the cable in.'
N3_STEPS = {
    'starting': STEPS['starting'],
    'looking': STEPS['looking'],
    'windows': ('waiting', 1, 5, RESTORE_STEPS['windows'][3]),
    'access': ('waiting', 2, 5, 'Turning on developer access in the goggles'),
    'encoder_test': ('waiting', 2, 5, BRIDGE_STEPS['encoder_test'][3]),
    'install': ('waiting', 3, 5, 'Starting the receiver in the goggles'),
    'picture': ('waiting', 4, 5, STEPS['picture'][3]),
    'again': ('waiting', 4, 5, 'The connection was lost, connecting again'),
    'confirmed': ('picture', 5, 5, 'The picture is running'),
    'request': ('stopping', 1, 3, BRIDGE_STEPS['request'][3]), 'receiver': STEPS['receiver'], 'selinux': STEPS['selinux'],
}
N3_STEP_HINT = {k: v for k, v in STEP_HINT.items() if k in N3_STEPS}
N3_STEP_HINT.update(access=N3_ACCESS_HINT, again=STEP_HINT['looking'])
N3_USUAL_S = {'access': 3, 'again': 5}
N3_LINE_STEPS = (('Windows will now ask', 'windows'),)        # shramko_goggles_link.ELEVATION_WAIT_LINE, first start only
N3_PREFIX = '[n3] '
N3_LINES = (                           # what follows the prefix (tests/test_1104_n3_window.py runs the real chain for them)
    ('turning developer access on', 'access'),
    ('developer access enable sent', 'access'),
    ('encoder test:', 'encoder_test'),
    ('the goggles block ', 'install'),                        # a fresh N3: its folder is unlocked first
    ('stopping the DJI screen', 'install'),
    ('launching the receiver', 'install'),
    ('USB ADB forward active', 'picture'),
    ('PC screen -> ', 'picture'),
    ('the first picture is on its way', 'confirmed'),         # the sender's own line, or the launcher's (FFmpeg)
    ('restoring the DJI screen', 'selinux'),
)
N3_ANALOG_STEPS = dict(N3_STEPS, confirmed=('picture', 5, 5, 'Analog FPV runs on the goggles'))
N3_ANALOG_LINES = (                                           # orchestrator/n3_onebutton.py
    ('USB mode before the change', 'access'),
    ('USB adb is up', 'picture'),
    ('analog runs on the goggles', 'confirmed'),
    ('stopping: ending analog', 'selinux'),
)
N3_TABLES = {'n3_stream': (N3_STEPS, N3_LINES, {'confirmed': N3_PICTURE_TEXT}),
             'n3_analog': (N3_ANALOG_STEPS, N3_ANALOG_LINES, {'confirmed': N3_ANALOG_STEPS['confirmed'][3]})}
N3_PLAN = re.compile(r'PC screen -> \S+\s+\d+x\d+@(\d+)fps\s+\S+\s+(\S+)')         # fps, encoder
N3_WHY = re.compile(r"(?:the stream didn't start: |(?=FFmpeg \([^)]*\) gave no picture))(.+)")
N3_CUT = re.compile(r'the stream stopped: (.+)|the receiver on the goggles keeps closing the connection')
N3_SENDER_END = re.compile(r'the sender ended with code -?[1-9]')

# Train 1.6.1 lane u161-i18n 1c: the sentences the window SHOWS, each with its key in gui/ui/i18n/en.json (test (b) checks
# them). Only the shown fields go through shown(); log lines, step ids and the text the launcher matches stay English.
_KNOWN = {BUSY_TEXT: 'busy', STOPPING_BUSY_TEXT: 'stopping_busy', STARTING_TEXT: 'starting', STOPPING_TEXT: 'stopping',
          STOPPED_TEXT: 'stopped', BRIDGE_STOPPING_TEXT: 'stopping_bridge', BRIDGE_STOPPED_TEXT: 'stopped_bridge',
          NOTHING_RUNS: 'nothing_runs', STOP_LATE_TEXT: 'stop_late', ENDED_TEXT: 'ended',
          CLOSING_TEXT: 'closing', EXIT_WAIT_TEXT: 'exit_wait', WAITING_TEXT: 'waiting', PICTURE_TEXT: 'picture',
          FIRST_START_HINT: 'first_start', STOP_HINT: 'stop_hint', NO_DRIVER_HINT: 'no_driver_hint', STEP_HINT['looking']: 'looking_hint',
          N3_PICTURE_TEXT: 'n3_picture', N3_ACCESS_HINT: 'n3_access_hint',                    # B-130
          BRIDGE_WAIT_HINT: 'bridge_wait', BRIDGE_HELD_HINT: 'bridge_held', BRIDGE_SENDING_TEXT: 'sending', BRIDGE_CHECK_HINT: 'check',
          PROBLEM_TEXT: 'problem', STOP_UNCONFIRMED_TEXT: 'stop_unconfirmed',
          NOT_STARTED_TEXT: 'nothing_started',
          ANALOG_BUSY_TEXT: 'analog_busy', ANALOG_AFTER_TRY_TEXT: 'analog_after_try',
          ANALOG_KEEP_TEXT: 'analog_keep', ANALOG_KEEP_MODEL_TEXT: 'analog_keep_model',
          ANALOG_POWER_CYCLE_TEXT: 'analog_power_cycle',   # lane 171-analog 6a item 1
          RAVEN_RUNNING_TEXT: 'raven_running',                                                # lane 190 H1
          WTFOS_RUNNING_TEXT: 'wtfos_running',                                                # B-001
          ANALOG_PAUSE_TEXT: 'analog_pause',                                                  # 172-keep-screen
          ANALOG_PAUSE_END_TEXT: 'analog_pause_end',                                          # 172-c m5
          AR_BUSY_TEXT: 'ar_busy',
          RECEIVING_TEXT: 'receiving'}                                                        # lane 181-recv
for _pre, _tbl in (('step.g3.', STEPS), ('step.br.', BRIDGE_STEPS), ('step.un.', UNINSTALL_STEPS),
                   ('step.usb.', RESTORE_STEPS), ('step.n3.', N3_STEPS), ('step.n3a.', N3_ANALOG_STEPS)):
    for _sid, _row in _tbl.items():
        _KNOWN.setdefault(_row[3], _pre + _sid)
_KNOWN = {_k: 'py.stream.' + _v for _k, _v in _KNOWN.items()}


_LANG = [0.0, 'en']        # [when read, language]: the language is looked up at most twice a second (disk), not per text
LANG_TTL_S = 0.5


def _language():
    now = time.monotonic()
    if now - _LANG[0] > LANG_TTL_S or _LANG[0] == 0.0:
        _LANG[1], _LANG[0] = i18n.current(), now
    return _LANG[1]


def _receiving():
    """Lane 181-recv: True while the Goggles -> PC tab receives (gui/recv/session.receiving)."""
    try:
        from gui.recv import session as recv_session
    except Exception:  # noqa: BLE001 - no receiver in this build: nothing receives
        return False
    return recv_session.receiving()


def shown(text):
    """A fixed sentence of this file in the window's language; any other text (launcher lines, errors) comes back
    unchanged. Called only where the text leaves for the page, never on what the code matches."""
    key = _KNOWN.get(text) if isinstance(text, str) else None
    if key:
        return i18n.tr(key, text, lang=_language())
    return texts.localize(text) if hasattr(texts, 'localize') else text


def shown_pair(text):
    """{'text': the shown sentence} plus 'text_en': the English, only when the two differ. The page keeps text_en for
    the report prefill (the report payload stays English: review 28 R1-7)."""
    out = {'text': shown(text)}
    if isinstance(text, str) and out['text'] != text:
        out['text_en'] = text
    return out


BRIDGE_READY = 'READY: the first frame was sent to the goggles'     # bridge_goggles2.READY_TEXT
BRIDGE_SENT = re.compile(r'\[bridge\] sent (\d+(?:\.\d+)?) fps\b')  # Reporter.on_stats, logged every 6th stats row
BRIDGE_PLAN = re.compile(r': picture at (\d+) fps, \d+ Mbps, (\w+) \+ (\w+)\.')   # the plan line before the run
TAP_BUF = 4096                # LineTap keeps at most this much of an unfinished line
# u161-quality B1 item 2: the 'settings' event from the session's own run-log lines (never guessed numbers)
TUNING_LINE = re.compile(r'Automatic tuning: (\w+) preset, (\d+) fps ([\d.]+) Mbit/s, first try (\w+) \(')  # autotune.plan
STEP_LINE = re.compile(r'(autotune step-down|autotune step-up|picture of \d+ bytes over [^:;]*): (\d+) fps ([\d.]+) '
                       r'Mbit/s -> (\d+) fps ([\d.]+) Mbit/s, restarting')            # eyepiece_pc session(): a plan step
CAP_LINE = re.compile(r'picture of \d+ bytes over [^:;]*; bitrate ([\d.]+) -> ([\d.]+) Mbit/s, restarting')  # no plan
# F9 (1.6.7): the launcher's line for a start the sender refused (sender_args); it ends with exit code 2 and no text
REFUSED_LINE = re.compile(r'(?:.+?: error: )?(.+): nothing was started$')     # 'Program (1).exe: error: why: ...'
STEP_WHY = {'autotune step-down': 'step_down', 'autotune step-up': 'step_up'}            # else 'idr_cap'
BRIDGE_NUMBERS = re.compile(r': picture at (\d+) fps, (\d+) Mbps, (\w+) \+ (\w+)\.')   # BRIDGE_PLAN with its Mbps
PREWARM_TEXTS = {   # = bridge_goggles2.PREWARM_FALLBACK_TEXT, PREWARM_SLOW_TEXT (tests check they are equal)
    'bridge_fallback': 'The encoder could not run at %d fps, %d Mbps on this PC; using %d fps, %d Mbps.',
    'bridge_slow': 'The encoder test at %d fps, %d Mbps did not finish in time on this PC; using %d fps, %d Mbps.'}
PREWARM_LINES = {why: re.compile(re.escape(t).replace('%d', r'(\d+)')) for why, t in PREWARM_TEXTS.items()}
# m4 (review 29): the sender's chain line (eyepiece_pc._stream_one): the capture and whether the picture stays on the
# screen's GPU ('gpu') or is copied to the encoder ('copy')
CHAIN_LINE = re.compile(r"Streaming with .+ \((\w+)(, on the screen's GPU, no copy)?\), \d+ frames per second\.")
# u164-q Q2: the web360 session's slow-draw line (web360.session.SLOW_DRAW_LINE) -> ONE 'notice' event per session
# {kind, id 'slow_draw', n, gpu (None = unknown), text (English)}; the 360 screen words it in the window's language
# (video360.slow_draw / video360.slow_draw_nogpu). Not a dialog, not a status: the picture state stays as it is.
SLOW_REFRESH = re.compile(r"web360: this screen runs at (\d+) Hz, so the 360 page")     # Q2b: the refresh is the limit
SLOW_DRAW = re.compile(r"web360: the 360 page draws only (\d+) pictures per second on (.+?), so the picture")
# u166-8k: web360.display.FILM_LINE (the refresh went down for a heavy film) -> ONE 'notice' event {kind, id
# 'heavy_film', n = the new refresh, fps, dropped, gpu None, text}; the 360 screen shows video360.heavy_film
HEAVY_FILM = re.compile(r"web360: the (\d+) fps film loses (\d+) % of its frames on this PC, so the monitor .+? goes "
                        r"from .+? to \d+x\d+ at (\d+) Hz")
# 1.6.7 F2: eyepiece_pc.NVENC_DRIVER_LINE -> ONE 'notice' event {kind, id 'nvenc_driver', n = the driver to update to,
# gpu None, text}; Home shows home.nvenc_driver
NVENC_DRIVER_LINE = re.compile(r'The NVIDIA driver on this PC is older than this program needs.*? to (\d+)[\d.]* or newer')
# 1.6.9 C1 (review fixa M1): eyepiece_pc.MODE_CHANGE_HINT (a game in exclusive fullscreen changed the screen mode, the
# capture restarted) -> ONE 'notice' event {kind, id 'mode_change', n 0, gpu None, text}; Home shows home.mode_change
MODE_CHANGE_LINE = 'A game in exclusive fullscreen changed the screen mode, so the picture restarted.'
# Train 1.7.0 lane 3 (triage-170 I6, I14, I3): sender lines -> ONE 'notice' event each per session {kind, id, n, gpu
# None, text, ...}; Home shows home.<id>. game_load: an autotune step-down for a send rate under the 55 fps floor
# (autotune.STEP_FLOOR_FPS; not for late pictures, not with the capture helper busy), n = the measured rate, fps = the
# new one; processor: the x264 chain line, n = its fps; encoder_stall: eyepiece_pc.STALL_HINT; nvenc_old_card:
# eyepiece_pc.NVENC_OLD_CARD_LINE (NVENC_DRIVER_LINE does not match it), n = the driver it needs, card = the card.
GAME_LOAD_LINE = re.compile(r'autotune step-down: \d+ fps [\d.]+ Mbit/s -> (\d+) fps [\d.]+ Mbit/s, restarting[^\n]*?'
                            r'\(reason: low send fps ([\d.]+)/55 over ')
BUSY_REASON = 'the capture helper busy'
# B-132 (1.10.4): the step from 50 to 30 fps because capturing and encoding gave far fewer pictures (autotune._down_even) ->
# ONE 'notice' event {kind, id 'capture_low', n = the pictures a second it gave, of = the rate asked, fps = the new one,
# gpu None, text}; Home shows home.capture_low in place of home.game_load
CAPTURE_LOW_LINE = re.compile(r'autotune step-down: \d+ fps [\d.]+ Mbit/s -> (\d+) fps [\d.]+ Mbit/s, restarting[^\n]*?'
                              r'\(reason: capturing and encoding the screen gave only ([\d.]+) of (\d+) pictures a second over ')
# Lane 182-b006 (B-006): eyepiece_pc.low_rate_line -> ONE 'notice' event {kind, id 'low_fps', n = pictures a second
# that reach the goggles, fps = the asked rate, cause 'link', gpu None, text}; Home shows home.low_fps_link. It speaks
# between 55 and 95 fps too (no step there). Only the measured link is named (adversary review, lead's decision): a
# game_load step-down stays its own notice with the advice to cap the game's frame rate, as in 1.8.1.
LOW_RATE_LINE = re.compile(r'Low picture rate: (\d+) of (\d+) pictures a second reach the goggles; measured cause: '
                           r'(link) ')
PROCESSOR_LINE = re.compile(r'Streaming with processor \(x264\) \(\w+[^)]*\), (\d+) frames per second\.')
STALL_LINE = 'The encoder gave no picture for '
NVENC_OLD_CARD_LINE = re.compile(r"This program's FFmpeg needs NVIDIA driver (\d+)[\d.]* or newer for NVENC, and "
                                 r"NVIDIA's drivers for the (.+?) end before that version(?: \(installed: [^)]*\))?, so "
                                 r'a driver update does not help and the processor encodes')
# Lane 186-bridge-x264: bridge_goggles2.X264_TEXT with its advice -> ONE 'notice' event {kind, id 'bridge_processor', n = the
# fps, advice None | 'driver' (need = the NVIDIA driver) | 'amd' | 'busy' | 'again', gpu None, text}; Home shows home.bridge_processor and, with
# an advice, home.bridge_processor_<advice> after it. The 13 non-English values are machine translations until a native
# speaker checks them
BRIDGE_PROCESSOR_LINE = re.compile(r'The graphics card could not encode the picture, so the processor does it now '
                                   r'\((\d+) fps, \d+ Mbps\)\.[^\n]*?game may lose frames\.'
                                   r'(?: With (?:NVIDIA driver (\d+)[\d.]* or newer|the current (AMD) driver)'
                                   r"| The graphics card's encoder was (busy)| The graphics card did not pass its (test))?")
SLOW_GPU_UNKNOWN = "this PC's graphics"     # = web360.session.SLOW_GPU_UNKNOWN (tests check they are equal)
SETTINGS_KEYS = ('preset', 'fps', 'mbit', 'vbv_frames', 'vbv_ms', 'vbv_cut', 'encoder', 'encoder_preset', 'capture',
                 'chain', 'encoder_mbit', 'vbv_bytes')

STATS_KEYS = ('shown', 'dropped', 'decode_us', 'lat_p50_ms', 'lat_p95_ms', 'send_fps', 'paused', 'health')
POSE_EVERY_S = 0.2            # the 'pose' event: at most this often, only when the sender read a new head pose
GOGGLES_ENV = 'SHRAMKO_GOGGLES'   # the launcher's --goggles: set by main(), cleared around every window session


def _jsonable(v):
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return round(v, 2)
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    return str(v)


def stats_payload(stats, line=''):
    """The 'stats' event: the sender's stats keys the console prints (gui/jsapi.EVENTS), plus the console line."""
    out = {k: _jsonable(stats.get(k)) for k in STATS_KEYS}
    out['line'] = str(line)
    return out


def picture_payload(capture, encoder, fps, stats):
    return {'capture': str(capture), 'encoder': str(encoder), 'fps': int(fps or 0),
            'shown': int((stats or {}).get('shown') or 0)}


def pose_payload(stats, now):
    """The 'pose' event from the sender's stats (eyepiece_pc: stats['pose'] = {'yaw','pitch','roll'} in degrees,
    stats['pose_t'] = its monotonic read time), or None when there is no pose. age_ms = now - pose_t."""
    pose = (stats or {}).get('pose')
    if not isinstance(pose, dict):
        return None
    try:
        out = {k: round(float(pose[k]), 2) for k in ('yaw', 'pitch', 'roll')}
        t = stats.get('pose_t')
        out['age_ms'] = round(max(0.0, (now - float(t)) * 1000.0), 1) if t is not None else 0.0
        return out
    except (KeyError, TypeError, ValueError):
        return None


class Events:
    """What the core reports from inside the session thread; turned into gui/jsapi.EVENTS pushes. Never raises."""

    timer = staticmethod(threading.Timer)   # the bridge's BRIDGE_CHECK_S hint (tests put a fake here)

    def __init__(self, session, kind):
        self._s, self.kind = session, kind
        self.pause_ok = False              # 172: the person's yes to P1 for this one start (WindowHooks.ask_pause)
        self.checked = threading.Event()   # the launcher's own checks passed (it reached the instance guard)
        self.step_id = self.since = None
        self._slock = threading.Lock()
        self._gen = 0                # +1 per new step: a delayed check belongs to the step it was armed for
        self._closed = False         # the session ended (Session._ended / _stop): no status of it reaches the window
        self.end_code = None         # a code for the window on session_end / the end status (C1 consent refusal)
        self.answered = False        # 172 item 1: run_session gave its answer (ok) to the page for this start
        self.pause_refused = False   # 172 item 1: P1 said no before that answer: run_session's answer asks P1
        bridge = kind == BRIDGE_KIND
        self._steps = BRIDGE_STEPS if bridge else STEPS
        self._hints = BRIDGE_STEP_HINT if bridge else STEP_HINT
        self._usual = BRIDGE_USUAL_S if bridge else STEP_USUAL_S
        self._lines = BRIDGE_LINE_STEPS if bridge else LINE_STEPS
        self._texts = BRIDGE_STEP_TEXT if bridge else {}
        if kind in REMOVAL_TABLES:
            self._steps, self._hints, self._usual, self._lines, self._texts = REMOVAL_TABLES[kind]
        self._n3_lines = ()          # B-130: an N3 session's own lines
        self._n3_up = False          # its picture ran in this session
        self._n3_n = 0               # the last start step it reached (own_end says it)
        self._n3_cut = False         # it ended by itself after its picture ran, not by Stop
        self._n3_plan = ('', 0)      # (encoder, fps) of its plan line, for the 'picture' event
        if kind in N3_TABLES:
            self._hints, self._usual, self._lines = N3_STEP_HINT, N3_USUAL_S, N3_LINE_STEPS
            self._steps, self._n3_lines, self._texts = N3_TABLES[kind]
        self.result = None           # 1.10.4: (rank, sentence, ok) of a removal session's own result line (result_line)
        self._plan = None            # bridge: (capture, encoder, fps) from its plan line, for the 'picture' event
        self._now = dict.fromkeys(SETTINGS_KEYS)   # u161-quality B1 item 2: the 'settings' event's numbers
        self._change = None
        self._buffer_for = None      # u164-hz F2: (plan, encoder) of the first picture: a bitrate step re-sizes the buffer
        self._slow_said = False      # u164-q Q2: the slow-draw notice went out (once per session)
        self._film_said = False      # u166-8k: the heavy-film refresh notice went out (once per session)
        self.refused = ''            # F9: why the sender refused this start, for the end of the session
        self._driver_said = False    # 1.6.7 F2: the NVIDIA driver notice went out (once per session)
        self._mode_said = False      # 1.6.9 C1: the exclusive-fullscreen mode change notice went out (once per session)
        self._noticed = set()        # 1.7.0 lane 3: the ids of notice_line's notices that went out (once per session)
        self._foreign = {}           # lane 190: the other programs' mods named in this session, by their id
        self._hint = None            # the hint of the last status (a hint line re-sends the same step with its hint)

    def _emit(self, name, payload):
        try:
            self._s._emit(name, payload)
        except Exception:  # noqa: BLE001 - the window never breaks the stream
            pass

    def status(self, step_id):
        """U4: one 'status' event for a new step (the same step again sends nothing; once the stop began, a start
        step never comes back). Old keys: state, kind, text (the state's sentence); new: step, step_id, step_n,
        steps_total, since."""
        self._status(step_id)

    def _status(self, step_id, armed=None, hint=None):
        """status(); `armed` = the step generation a delayed check was armed for: it emits only while that very
        step still runs (checked under the same lock as the session's end, so it never follows the end)."""
        if step_id not in self._steps:
            if not (self._steps is BRIDGE_STEPS and step_id == 'service'):
                return                # e.g. a Goggles 3 line in a bridge session: it has no such step
            self._goggles3()          # R4: the launcher took the Goggles 3 path (bridge_path() False): its steps
        state, n, total, words = self._steps[step_id]
        with self._slock:
            if self._closed:
                return                # review 28 R1: the session ended; its last word (an error) stays
            if armed is not None and (armed != self._gen or self.step_id != 'sending'
                                      or getattr(self._s, '_events', self) is not self):
                return                # another step, or another session's Events, came first
            same = step_id == self.step_id     # 1.7.0 lane 3: the same step again only with a new hint (HINT_LINES)
            if (same and not (hint and hint != self._hint)) or (self.step_id in STOP_STEPS and step_id not in STOP_STEPS):
                return
            if step_id == 'encoder_test' and self.step_id in self._steps:   # R3: after the USB wait it is part of
                n = max(n, self._steps[self.step_id][1])                    # that wait: the number never goes back
            if not same:
                self._gen += 1
                self.step_id, self.since = step_id, round(time.monotonic(), 3)
            gen, self._hint = self._gen, hint
            payload = {'state': state, 'kind': self.kind, 'step': shown(words),
                       **shown_pair(self._texts.get(step_id) or STATE_TEXT[state]),
                       'step_id': step_id, 'step_n': n, 'steps_total': total, 'since': self.since, 'now': self.since}
            if hint or step_id in self._hints:
                payload['hint'] = shown(hint or self._hints[step_id])
            if step_id in self._usual:
                payload['usual_s'] = self._usual[step_id]
            self._emit('status', payload)
        if step_id == 'sending':
            self._arm_check(gen)

    def _arm_check(self, gen):
        """BRIDGE_CHECK_S after 'sending': the same step with the Stop + Start hint, only if this session is still
        live and still in the 'sending' step of generation `gen` (review 28 R1)."""
        def check():
            self._status('sending_check', armed=gen)
        try:
            t = self.timer(BRIDGE_CHECK_S, check)
            t.daemon = True
            t.start()
        except Exception:  # noqa: BLE001 - the window never breaks the stream
            pass

    def line(self, text):
        """A line of the session's run log (LineTap): a launcher milestone begins its step. Never raises."""
        try:
            s = str(text).strip()
            if texts.CONSENT_CODE in s:
                self.end_code = texts.CONSENT_CODE     # the bridge's refused row (C1): the end carries the code
            m = REFUSED_LINE.match(s)
            if m:
                self.refused = m.group(1)
            self.result_line(s)
            try:                                       # u161-quality: numbers only, no step or text changes here;
                self.settings_line(s)                  # B (review 29): its failure never skips the line's own step
            except Exception:  # noqa: BLE001
                pass
            self.notice_line(s)                        # 1.7.0 lane 3: a notice only; the line's own step still follows
            self.foreign_line(s)
            if (self.slow_draw_line(s) or self.heavy_film_line(s) or self.nvenc_driver_line(s)
                    or self.mode_change_line(s)):
                return
            if self._steps is BRIDGE_STEPS and self._bridge_line(s):
                return
            if self._n3_lines and s.startswith(N3_PREFIX):
                self._n3_line(s[len(N3_PREFIX):])
                return
            for part, step_id, hint in getattr(texts, 'STEP_HINT_LINES', ()):    # B-084: a step with its own hint
                if s.startswith(part):
                    self._status(step_id, hint=hint)
                    return
            for part, hint in texts.AT_THE_MOMENT:      # anywhere in the line: the engine's row carries it inside
                if part in s:
                    self._status('switch_on', hint=hint)
                    return
            for hint in texts.HINT_LINES:               # 1.7.0 lane 3: I1's words while the program waits for them
                if s.startswith(hint):
                    self._status('looking', hint=hint)
                    return
            for prefix, step_id in self._lines:
                if s.startswith(prefix):
                    if step_id == 'selinux' and self._lost_path_stop():
                        return                          # 183-stopfix 3b: a reconnect follows, not the end
                    self.status(step_id)
                    return
        except Exception:  # noqa: BLE001
            pass

    def result_line(self, s):
        """1.10.4: a removal session's result as the launcher said it (RESULT_LINES): kept for own_end(). Several can
        come (one per USB interface): the row nearest the top of the table wins, a failure before a success."""
        for rank, (rx, words, ok) in enumerate(RESULT_LINES.get(self.kind, ())):
            m = rx.match(s)
            if m:
                if self.result is None or rank < self.result[0]:
                    self.result = (rank, words.format(**m.groupdict()) if m.groupdict() else words, ok)
                return

    def _lost_path_stop(self):
        """183-stopfix 3b (G8 1.8.2 A/B, 20.12): True when a 'bridge stopped' line is the receiver stop of a lost
        connection, not the session's end: the launcher still runs its rounds (core phase 'stream': eyepiece_pc.run's
        own finally calls stop_once on GogglesLost, and a setup round's unwind stops too) and the window's stop has not
        begun (no stop step yet). Then stream_rounds reconnects, and a stop step here hid the reconnect's install,
        picture and confirmed steps and took Stop away until the window closed. The window's stop (request, receiver)
        and main()'s own stop after the rounds (phase 'stop') still show 'selinux', and no start step follows them
        (_status). A core without a phase (tests' fakes) keeps the old mapping."""
        core = getattr(self._s, '_core', None)
        with self._slock:
            began = self.step_id in STOP_STEPS
        return not began and getattr(core, 'phase', None) == 'stream'

    def slow_draw_line(self, s):
        """u164-q Q2: True for the session's slow-draw line; the first one while the session runs becomes the
        'notice' event. Never raises."""
        try:
            m = SLOW_DRAW.search(s)
            r = None if m else SLOW_REFRESH.search(s)
            if not m and not r:
                return False
            with self._slock:
                if self._closed or self._slow_said:
                    return True
                self._slow_said = True
            if r:
                self._emit('notice', {'kind': self.kind, 'id': 'slow_refresh', 'n': int(r.group(1)), 'gpu': None,
                                      'text': s[r.start():].split(': ', 1)[1]})
                return True
            gpu = m.group(2).strip()
            self._emit('notice', {'kind': self.kind, 'id': 'slow_draw', 'n': int(m.group(1)),
                                  'gpu': None if gpu == SLOW_GPU_UNKNOWN else gpu,
                                  'text': s[m.start():].split(': ', 1)[1]})
            return True
        except Exception:  # noqa: BLE001
            return False

    def heavy_film_line(self, s):
        """u166-8k: True for the session's heavy-film refresh line; the first one while the session runs becomes the
        'notice' event. Never raises."""
        try:
            m = HEAVY_FILM.search(s)
            if not m:
                return False
            with self._slock:
                if self._closed or self._film_said:
                    return True
                self._film_said = True
            self._emit('notice', {'kind': self.kind, 'id': 'heavy_film', 'n': int(m.group(3)),
                                  'fps': int(m.group(1)), 'dropped': int(m.group(2)), 'gpu': None,
                                  'text': s[m.start():].split(': ', 1)[1]})
            return True
        except Exception:  # noqa: BLE001
            return False

    def nvenc_driver_line(self, s):
        """1.6.7 F2: True for the sender's line that the NVIDIA driver is too old to encode; the first one becomes the
        'notice' event. Never raises."""
        try:
            m = NVENC_DRIVER_LINE.search(s)
            if not m:
                return False
            with self._slock:
                if self._closed or self._driver_said:
                    return True
                self._driver_said = True
            self._emit('notice', {'kind': self.kind, 'id': 'nvenc_driver', 'n': int(m.group(1)), 'gpu': None, 'text': s})
            return True
        except Exception:  # noqa: BLE001
            return False

    def notice_line(self, s):
        """1.7.0 lane 3: the first game_load / processor / encoder_stall / nvenc_old_card / bridge_processor / capture_low line of the
        session becomes its 'notice' event (GAME_LOAD_LINE and the others above). Returns the id or None; never raises."""
        try:
            found = None
            m = GAME_LOAD_LINE.search(s)
            low = LOW_RATE_LINE.search(s)
            if low:
                found = ('low_fps', {'n': int(low.group(1)), 'fps': int(low.group(2)), 'cause': low.group(3)})
            elif m and BUSY_REASON not in s:
                found = ('game_load', {'n': int(float(m.group(2))), 'fps': int(m.group(1))})
            elif CAPTURE_LOW_LINE.search(s):
                fps, got, of = CAPTURE_LOW_LINE.search(s).groups()
                found = ('capture_low', {'n': int(float(got)), 'of': int(of), 'fps': int(fps)})
            elif PROCESSOR_LINE.search(s):
                found = ('processor', {'n': int(PROCESSOR_LINE.search(s).group(1))})
            elif STALL_LINE in s:
                found = ('encoder_stall', {'n': 0})
            elif BRIDGE_PROCESSOR_LINE.search(s):
                fps, need, amd, busy, again = BRIDGE_PROCESSOR_LINE.search(s).groups()
                found = ('bridge_processor', {'n': int(fps), 'advice': 'driver' if need else 'amd' if amd else
                                              'busy' if busy else 'again' if again else None,
                                              'need': int(need) if need else None})
            else:
                m = NVENC_OLD_CARD_LINE.search(s)
                if m:
                    found = ('nvenc_old_card', {'n': int(m.group(1)), 'card': m.group(2)})
            if not found:
                return None
            with self._slock:
                if self._closed or found[0] in self._noticed:
                    return found[0]
                self._noticed.add(found[0])
            self._emit('notice', dict({'kind': self.kind, 'id': found[0], 'gpu': None, 'text': s}, **found[1]))
            return found[0]
        except Exception:  # noqa: BLE001
            return None

    def foreign_line(self, s):
        """Lane 190: a note of orchestrator/foreign_mods.py (another program's mod on the goggles) -> 'notice' {id
        'foreign_mod', n = how many, mods = every one named so far [{mod, name, state, how}]}; Home builds the sentence
        in the window's language. Returns the mod's id or None; never raises."""
        try:
            if ' on these goggles. It and the PC screen can disturb each other' not in s:
                return None
            import foreign_mods
            found = foreign_mods.note_of(s)
            if found is None:
                return None
            with self._slock:
                if self._closed or found['mod'] in self._foreign:
                    return found['mod']
                self._foreign[found['mod']] = found
                mods = list(self._foreign.values())
            self._emit('notice', {'kind': self.kind, 'id': 'foreign_mod', 'n': len(mods), 'gpu': None, 'text': s, 'mods': mods})
            return found['mod']
        except Exception:  # noqa: BLE001
            return None

    def mode_change_line(self, s):
        """1.6.9 C1: True for the sender's line that a game in exclusive fullscreen changed the screen mode and the
        picture restarted; the first one of the session becomes the 'notice' event. Never raises."""
        try:
            if MODE_CHANGE_LINE not in s:
                return False
            with self._slock:
                if self._closed or self._mode_said:
                    return True
                self._mode_said = True
            self._emit('notice', {'kind': self.kind, 'id': 'mode_change', 'n': 0, 'gpu': None, 'text': s})
            return True
        except Exception:  # noqa: BLE001
            return False

    def close(self):
        """The session's end is about to be shown: from here no status of this session reaches the window."""
        with self._slock:
            self._closed = True

    def _goggles3(self):
        self._steps, self._hints, self._usual, self._lines, self._texts = (STEPS, STEP_HINT, STEP_USUAL_S,
                                                                            LINE_STEPS, {})

    def _n3_line(self, s):
        """B-130: one line of an N3 session (without its '[n3] '): its step, why it did not start, and whether the picture
        ran. A step never goes back while the start tries another encoder; once the picture ran, anything before
        'confirmed' is a lost connection that comes back by itself."""
        m = N3_PLAN.match(s)
        if m:
            self._n3_plan = (m.group(2), int(m.group(1)))
        m = N3_WHY.match(s)
        if m:
            self.refused = m.group(1).strip()
        m = N3_CUT.match(s)
        if m:
            self._n3_cut = True
            self.refused = texts.N3_LOST_TEXT + ('\n  (%s)' % m.group(1).strip() if m.group(1) else '')
        elif N3_SENDER_END.match(s):
            self._n3_cut = True
        elif s.startswith('trying the next encoder'):
            self._n3_cut, self.refused = False, ''
        if s.startswith('sender: LINK state='):               # its own link: it connects again by itself
            step_id = ('confirmed' if s.endswith('connected') else 'again') if self._n3_up else None
        else:
            step_id = next((sid for part, sid in self._n3_lines if s.startswith(part)), None)
            if self._n3_up and step_id in ('access', 'encoder_test', 'install', 'picture'):
                step_id = 'again'
        if step_id is None:
            return
        n = self._steps[step_id][1]
        if step_id not in STOP_STEPS:
            if n < self._n3_n and step_id != 'again':
                return
            self._n3_n = max(n, self._n3_n)
        first = step_id == 'confirmed' and not self._n3_up
        self._n3_up = self._n3_up or first
        self.status(step_id)
        if first and self._n3_plan[0]:                        # after the status: Home shows it only while a picture runs
            self._emit('picture', dict(picture_payload('', *self._n3_plan, stats={}), shown=None))

    def _bridge_line(self, s):
        """The bridge's numbers and picture: its fps line -> 'stats' (send_fps), its plan line -> remembered for the
        'picture' event, READY -> 'picture' + 'sending' (never 'confirmed': the PC only knows that it sends). True
        when the line was one of these."""
        m = BRIDGE_SENT.match(s)
        if m:
            self.stats(s, {'send_fps': float(m.group(1))})
            return True
        m = BRIDGE_PLAN.search(s)
        if m:
            self._plan = (m.group(2), m.group(3), int(m.group(1)))
            self.status('looking')    # R3: said after the encoder test, before the goggles: now the wait begins
            return True
        if s.startswith(BRIDGE_READY):
            capture, encoder, fps = self._plan or ('', '', 0)
            # R3: the bridge counts no shown frames: 'shown' None (Details shows a dash, not "0 frames shown")
            self._emit('picture', dict(picture_payload(capture, encoder, fps, {}), shown=None))
            self.status('sending')
            return True
        return False

    def _settings(self, change=False, **values):
        if isinstance(change, dict) and change.get('why') == 'idr_cap':
            self._cap_steps = getattr(self, '_cap_steps', 0) + 1      # review 34 m2: the encoder's cut shrinks per event
        if self._buffer_for is not None and 'mbit' in values and 'vbv_ms' not in values:
            try:        # u164-hz F2: a step to another bitrate gets another buffer (the 1 MiB cut depends on it)
                from gui.home import _buffer_values
                values.update(_buffer_values(*self._buffer_for, mbit=values['mbit'],
                                             cap_steps=getattr(self, '_cap_steps', 0),
                                             fps=values.get('fps') or self._now.get('fps')))
            except Exception:  # noqa: BLE001 - the window never breaks the stream
                pass
        self._now.update(values)
        if self._steps is not BRIDGE_STEPS:
            try:        # lane 182-b006: the NVENC per-fps cap (the run log's `encoder bitrate` line), None = not cut
                from gui.home import _encoder_mbit
                self._now['encoder_mbit'] = _encoder_mbit(self._now.get('fps'), self._now.get('mbit'),
                                                          self._now.get('encoder'))
            except Exception:  # noqa: BLE001 - the window never breaks the stream
                self._now['encoder_mbit'] = None
        if change is not False:
            self._change = change
        payload = dict(self._now, path='bridge' if self._steps is BRIDGE_STEPS else 'receiver', change=self._change)
        self._emit('settings', payload)

    def settings_line(self, s):
        """u161-quality B1 item 2: a run-log line that names the session's numbers -> one 'settings' event. The plan
        line (a new round starts from it: the last change is cleared), a plan step or the 1 MiB picture cap (with
        its reason), the bridge's plan line (with Mbps) and its encoder-test fallback, the sender's chain line. True
        when it was one; never raises (B, review 29: False on a number it cannot read)."""
        try:
            return self._settings_line(s)
        except Exception:  # noqa: BLE001
            return False

    def bridge_chip(self, opts):
        """m4 (review 29): the Quality chip a bridge start passed (gui/home.bridge_flags in its options), '' = Auto
        (none passed: the bridge's own numbers). Shown with the bridge's 'settings' event; never raises."""
        try:
            from gui.home import BRIDGE_CHIPS, bridge_flags
            opts = [str(o) for o in opts or ()]
            self._now['preset'] = next((p for p in BRIDGE_CHIPS if all(f in opts for f in bridge_flags(p))), '')
        except Exception:  # noqa: BLE001
            pass

    def _settings_line(self, s):
        m = CHAIN_LINE.search(s)
        if m:
            self._settings(capture=m.group(1), chain='gpu' if m.group(2) else 'copy')
            return True
        m = TUNING_LINE.search(s)
        if m:
            self._settings(None, preset=m.group(1), fps=int(m.group(2)), mbit=float(m.group(3)), encoder=m.group(4))
            return True
        m = STEP_LINE.search(s)
        if m:
            why = STEP_WHY.get(m.group(1), 'idr_cap')
            old, new = (int(m.group(2)), float(m.group(3))), (int(m.group(4)), float(m.group(5)))
            self._settings({'why': why, 'from': {'fps': old[0], 'mbit': old[1]}, 'to': {'fps': new[0], 'mbit': new[1]}},
                           fps=new[0], mbit=new[1])
            return True
        m = CAP_LINE.search(s)
        if m:
            fps = self._now.get('fps')
            old, new = float(m.group(1)), float(m.group(2))
            self._settings({'why': 'idr_cap', 'from': {'fps': fps, 'mbit': old}, 'to': {'fps': fps, 'mbit': new}},
                           mbit=new)
            return True
        m = BRIDGE_NUMBERS.search(s)
        if m:
            self._settings(fps=int(m.group(1)), mbit=float(m.group(2)), capture=m.group(3), encoder=m.group(4))
            return True
        for why, rx in PREWARM_LINES.items():
            m = rx.search(s)
            if m:
                a, b, c, d = (int(x) for x in m.groups())
                self._settings({'why': why, 'from': {'fps': a, 'mbit': float(b)}, 'to': {'fps': c, 'mbit': float(d)}},
                               fps=c, mbit=float(d))
                return True
        return False

    def plan_settings(self, plan, capture, encoder, fps, mbit=None):
        """The first picture (Goggles 3): the encoder that opened and the plan's buffer and encoder preset for it
        (eyepiece_pc.plan_encoder_numbers: `plan.encoder_preset[encoder]`, `plan.vbv_frames`). `encoder_preset` is
        what the sender really passes (eyepiece_pc.encoder_words, M1); `mbit` the encoder's own (`args.mbit`, m1:
        after the sender's 1 MiB cap step it is lower than the plan's), else the plan's. Never raises."""
        try:
            values = {'capture': str(capture), 'encoder': str(encoder)}
            if fps:
                values['fps'] = int(fps)
            if plan is not None:
                from gui.home import encoder_words
                self._buffer_for = (plan, str(encoder))     # _settings sizes the buffer at the final mbit
                values.update(preset=getattr(plan, 'preset', None) or self._now.get('preset'),
                              vbv_frames=int(getattr(plan, 'vbv_frames', 0) or 0) or None,
                              encoder_preset=encoder_words(str(encoder), str(
                                  (getattr(plan, 'encoder_preset', None) or {}).get(encoder) or '')))
                if getattr(plan, 'mbit', None):
                    values['mbit'] = float(plan.mbit)
            if isinstance(mbit, (int, float)) and not isinstance(mbit, bool) and mbit > 0:
                values['mbit'] = float(mbit)
            if plan is not None:
                from gui.home import _buffer_values     # 182-b006: the window shows vbv_bytes, not vbv_ms
                values.update(_buffer_values(plan, str(encoder), values.get('mbit'), fps=values.get('fps')))
            self._settings(**values)
        except Exception:  # noqa: BLE001 - the window never breaks the stream
            pass

    def checks_passed(self):
        self.checked.set()
        if self._steps is not BRIDGE_STEPS:   # review 28 R3: a bridge session waits after the encoder test (plan line)
            self.status('looking')

    def stats(self, line, stats):
        if stats:
            self._emit('stats', stats_payload(stats, line))

    def picture(self, capture, encoder, fps, stats):
        self._emit('picture', picture_payload(capture, encoder, fps, stats))
        self.status('confirmed')

    def goggles_log(self, line):
        self._emit('goggles_log', {'line': str(line)})

    def pose(self, payload):
        self._emit('pose', payload)


CONSENT_REFUSED_PART = 'open the Goggles screen and confirm the risk box'   # bridge_goggles2.GOGGLES2_CONSENT_TEXT


def end_extra(events, text):
    """Keys the end events add (u161-ux request b): `code` of the C1 consent refusal, from the bridge's refused row
    (Events.end_code) or, when only the end text came, from its refusal sentence. Empty for every other end."""
    code = getattr(events, 'end_code', None)
    if not code and CONSENT_REFUSED_PART in str(text or ''):
        code = texts.CONSENT_CODE
    if not code and RECONNECT_LIMIT_PART in str(text or ''):
        code = RECONNECT_LIMIT_CODE      # B-001: the page asks "Try again" (shell.html, same start as the bar's)
    if not code and SERVICE_MODE_LIMIT_PART in str(text or ''):
        code = SERVICE_MODE_LIMIT_CODE   # review-39 F1: the same Try again, its own reason and advice
    return {'code': code} if code else {}


# 1.10.4 (lane 1103-remove-button): the launcher ends both removal sessions with an exit code and says the result only in
# its log lines; the window showed "The session ended." or "The session stopped with a problem." kind: (the first words of
# the launcher's line, the window's sentence, success). No line of these = no claim: today's words for that exit code.
RESULT_LINES = {
    'uninstall': (
        (re.compile(r'Uninstall finished: the receiver files were removed from the goggles\.'), texts.UNINSTALL_DONE_TEXT,
         True),),                                                                  # notices.UNINSTALL_DONE
    'restore_usb': (                                                               # shramko_goggles_link.restore_usb
        (re.compile(r'Nothing was changed: the goggles (?P<name>.+) are not on USB now\.'), texts.REMOVAL_GONE_TEXT, False),
        (re.compile(r'The Windows confirmation was declined'), texts.RESTORE_DECLINED_TEXT, False),
        (re.compile(r'The Windows confirmation got no answer'), texts.RESTORE_NO_ANSWER_TEXT, False),
        (re.compile(r'The step with administrator rights did not finish'), texts.RESTORE_UNFINISHED_TEXT, False),
        (re.compile(r'Windows could not start the step'), texts.RESTORE_NOT_STARTED_TEXT, False),
        (re.compile(r'Not changed: the step failed \(exit code (?P<n>\d+)\)'), texts.RESTORE_FAILED_TEXT, False),
        (re.compile(r'Still on WinUSB after the rescan'), texts.RESTORE_STILL_TEXT, False),
        (re.compile(r'After the rescan .* is not listed'), texts.RESTORE_UNLISTED_TEXT, False),
        (re.compile(r'Nothing to restore: no DJI goggles'), texts.RESTORE_NO_GOGGLES_TEXT, True),
        (re.compile(r'Nothing to restore: the goggles .* are not in their normal mode'), texts.RESTORE_OTHER_MODE_TEXT,
         True),
        (re.compile(r'Nothing to restore: none of the interfaces'), texts.RESTORE_NOTHING_TEXT, True),
        (re.compile(r'Done, but Windows has no DJI driver|Restored: .*\(driver now: none\)'), texts.RESTORE_NO_DRIVER_TEXT, True),
        (re.compile(r'Done\. DJI Assistant 2 can use the goggles again'), texts.RESTORE_DONE_TEXT, True),
        (re.compile(r'Restored: '), texts.RESTORE_DONE_TEXT, True)),               # this program ran as administrator
}
# deploy_goggles3.UninstallFailed: every reason it raises (its commands ran, files or the watchdog may be left)
UNINSTALL_LEFT_PARTS = ('some receiver files are still on the goggles', 'the receiver stop did not finish',
                        'the receiver folder /vendor/natartos', 'the goggles did not answer the last check')


def n3_end(events, code, text):
    """B-130: an N3 session that ended by itself. Not started: the launcher's reason and the step it stopped at. Its picture
    ran and then the link or the sender ended: the exit code is 0 there, and the window called that a normal end."""
    if text == STOPPED_TEXT:                       # the person's Stop
        return code, text
    if not code and getattr(events, '_n3_cut', False):
        return 1, getattr(events, 'refused', '') or PROBLEM_TEXT
    n = getattr(events, '_n3_n', 0)
    if code and text and 0 < n < 5:
        return code, '%s\n  %s' % (text, texts.N3_STEP_TEXT.format(n=n))
    return code, text


def own_end(events, kind, code, text):
    """(code, text) of a session's end; for a removal session the launcher's own result in window words. Success only
    from the launcher's success line together with exit code 0; an exit code 0 beside "Still on WinUSB" is not one."""
    if kind in N3_TABLES:
        return n3_end(events, code, text)
    if kind not in RESULT_LINES:
        return code, text
    if text == STOPPED_TEXT:                       # the person's Stop, confirmed by the launcher's own checked stop
        return code, stop_texts(kind)[1]
    if text:                                       # a refusal or a problem, in the launcher's words; what is left
        left = kind == 'uninstall' and code and str(text).startswith(UNINSTALL_LEFT_PARTS)
        return code, '%s\n  (%s)' % (texts.UNINSTALL_LEFT_TEXT, text) if left else text
    result = getattr(events, 'result', None)
    if result is None or (code and result[2]):
        return code, text
    return code or (0 if result[2] else 1), result[1]


class Session(js.Session):
    """The only owner of a live session in this process and of the S1 exit path."""

    def __init__(self, core, emit=None, join_s=JOIN_S, start_wait_s=START_WAIT_S):
        self._core = core
        self._emit_fn = emit
        self._join_s, self._start_wait_s = join_s, start_wait_s
        self._lock = threading.Lock()
        self._thread = None
        self._kind = None
        self._events = None
        self._stop_evt = None         # set while (and after, until the next start) a stop of this session runs
        self._end = None              # (code, text) of the session thread
        self.last_options = []        # the options of the latest session (lane C records them in a report)
        self.stops = 0               # how many times the S1 sequence ran (tests; one per session)
        self._closing = False         # FA2-2a: the program is ending; run_session starts nothing from here
        self._pause_yes = None        # 172: monotonic time of the person's yes to P1 (allow_pause), for one start
        self._pause_redo = None       # 172 item 1: (kind, options) of a start that ended at P1 (ANALOG_PAUSE_CODE)

    def allow_pause(self, yes):
        """gui/home.py pause_analog: the person's answer in the window's P1 question. True: the next run_session (the
        next start, within PAUSE_YES_S) carries the yes; it is used or dropped by that one start. Else: dropped.
        172 item 1: after a session that ended at P1 (session_end code ANALOG_PAUSE_CODE) the yes also starts that
        same session again (same kind and options) and answers its run_session result with armed and restarted.
        Any answer forgets that session; the next run_session forgets it too."""
        with self._lock:
            self._pause_yes = time.monotonic() if yes is True else None
            redo, self._pause_redo = self._pause_redo, None
            armed = self._pause_yes is not None
        if not (armed and redo):
            return js.ok(armed=armed)
        return dict(self.run_session(*redo), armed=True, restarted=True)

    def _take_pause_yes(self, kind):
        """Under self._lock: the yes for this start (a PC screen kind, given within PAUSE_YES_S); always used up."""
        t, self._pause_yes = self._pause_yes, None
        return t is not None and kind in PAUSE_KINDS and 0 <= time.monotonic() - t <= PAUSE_YES_S

    def emit(self, name, payload):
        """Push one gui/jsapi.EVENTS event to the window (the same `emit` lanes B and C get); never raises."""
        if self._emit_fn is not None:
            try:
                self._emit_fn(name, payload)
            except Exception:  # noqa: BLE001
                pass

    _emit = emit

    def emit_idle(self, name, payload):
        """Emit only while no session runs or stops (Home's device check, U3); True when emitted. Under the session
        lock, so a Start that begins meanwhile sends its 'starting' after this event, never before it."""
        with self._lock:
            if self._thread is not None:
                return False
            self._emit(name, payload)
            return True

    # -- the contract ---------------------------------------------------------------------------------------
    def busy(self):
        with self._lock:
            return self._thread is not None

    def run_session(self, kind, options):
        if kind not in js.SESSION_KINDS:
            return js.fail('unknown_kind', 'Unknown session kind %r.' % (kind,))
        opts = [str(o) for o in (options or [])]
        if any(o in ('--gui', '--cli') for o in opts):
            return js.fail('refused', '--gui and --cli are not session options: nothing was started')
        if any(o == PAUSE_ANALOG_FLAG or o.startswith(PAUSE_ANALOG_FLAG + '=') for o in opts):
            with self._lock:
                self._pause_yes = self._pause_redo = None
            return js.fail('refused', '%s is not a session option (the window asks before it pauses Analog FPV): '
                                      'nothing was started' % PAUSE_ANALOG_FLAG)
        with self._lock:
            self._pause_redo = None                   # 172 item 1: a new start forgets the one that ended at P1
            pause_ok = self._take_pause_yes(kind)     # 172: one start, whatever answers it
            if self._closing:
                return js.fail('closing', shown(CLOSING_TEXT))
            if self._thread is not None:
                return js.fail('busy', shown(STOPPING_BUSY_TEXT if self._stop_evt is not None else BUSY_TEXT))
            if _receiving():        # lane 181-recv: the Goggles -> PC tab receives; one use of the goggles at a time
                return js.fail('receiving', shown(RECEIVING_TEXT))
            if argates_goggles.flying():
                return js.fail('ar_busy', shown(AR_BUSY_TEXT))
            import shramko_goggles_link  # noqa: F401 - puts orchestrator/ on sys.path
            import winpnp
            try:
                running = winpnp.dji_assistant_processes()
            except winpnp.AssistantUnknown:        # lead decision A1: unknown is handled as open; no question to close
                return js.fail('assistant_unknown', shown(texts.ASSISTANT_OPEN_TEXT))
            if running:                            # every kind talks to the goggles; the page asks the person
                names = ', '.join(winpnp.program_names(running))      # A5: file names only, no new i18n key
                return js.fail('assistant_open', '%s\n  (%s)' % (shown(texts.ASSISTANT_OPEN_TEXT), names))
            # 1.7.1 lead item 1: never while the Analog FPV panel uses the goggles (D2: keyed by --goggles)
            bus = opts[opts.index('--goggles') + 1] if '--goggles' in opts[:-1] else None
            gate = _analog_gate(bus, pause_ok=True) if pause_ok else _analog_gate(bus)
            if gate == 'keep' and kind in PAUSE_KINDS and not pause_ok:
                # 172-c m3: a yes would still meet a Try, a power-cycle fact or facts that cannot be read: that refusal
                # now, with its own text, never the question first
                gate = _analog_gate(bus, pause_ok=True)
                if gate is None:
                    # 172-keep-screen: Analog FPV (Keep) on these goggles: the P1 question, not the Remove text
                    return js.fail(ANALOG_PAUSE_CODE, shown(ANALOG_PAUSE_TEXT))
            if gate is not None:
                return js.fail('analog_busy', shown(ANALOG_GATE_TEXTS.get(gate, ANALOG_BUSY_TEXT)))
            events = Events(self, kind)
            events.pause_ok = pause_ok
            if kind == 'bridge':
                events.bridge_chip(opts)   # m4 (review 29): the bridge's 'settings' event names the chip it started
            self.last_options = list(opts)
            th = threading.Thread(target=self._worker, args=(kind, opts, events), name='ggl-session', daemon=True)
            self._thread, self._kind, self._events, self._stop_evt, self._end = th, kind, events, None, None
            events.status('starting')   # before the thread runs: its first step ('looking') always comes after this
            th.start()
        done = threading.Event()
        threading.Thread(target=lambda: (th.join(), done.set()), daemon=True).start()
        waited = 0.0
        while waited < self._start_wait_s and not events.checked.is_set() and not done.is_set():
            events.checked.wait(0.05)
            waited += 0.05
        with self._lock:                 # 172 item 1: an end at P1 from here is the page's session_end question
            events.answered = True
            pause_refused = events.pause_refused
        if pause_refused:                # it ended at P1 before this answer: the answer asks it (shell.html analogPause)
            return js.fail(ANALOG_PAUSE_CODE, shown(ANALOG_PAUSE_TEXT))
        if done.is_set() and not events.checked.is_set():
            code, text = self._end or (1, '')
            return js.fail('refused', shown(text or NOT_STARTED_TEXT))
        return js.ok(kind=kind)

    def note(self, text):
        """182-stopreconnect (re-review item 2): one stamped 'stop trace' line in the session's run log, for the next
        live run (G8 T1's lost Stop). 183-stopfix item 4: a step's error text in it is masked (masked()). Never raises,
        never waits on the session."""
        log = getattr(self._core, '_log', None)
        if log is not None:
            self._call(log, 'stop trace %s: %s' % (clock_text(), masked(text)))

    def clean_stop(self, reason):
        self.note('clean_stop(%s) arrived' % (reason,))
        with self._lock:
            th, kind = self._thread, self._kind
            if th is None:
                self.note('clean_stop(%s): nothing runs' % (reason,))
                return js.ok(clean=True, code=NOTHING_RUNS_CODE, text=shown(NOTHING_RUNS))
            if self._stop_evt is not None:
                evt, owner = self._stop_evt, False
            else:
                evt, owner = threading.Event(), True
                evt.result = None
                self._stop_evt = evt
        self.note('clean_stop(%s): %s' % (reason, 'runs the stop' if owner else
                                          'joins the stop already running (or given up)'))
        if not owner:
            evt.wait(self._join_s + REQUEST_BUDGET_S + 5)
            self.note('clean_stop(%s): the joined stop %s' % (reason, 'answered' if evt.is_set() else 'did not answer'))
            return evt.result or js.ok(clean=False, text=shown(late_text(kind)))
        result = js.ok(clean=False, text=shown(late_text(kind)))
        try:
            result = self._stop(th, kind, reason)
        finally:
            with self._lock:
                if self._thread is th and (not th.is_alive() or self._end is not None):
                    self._thread = None        # ready for the next Start; a hung thread keeps it busy until it ends
                evt.result = result
                evt.set()                      # under the lock: _ended sees this stop either running or given up
        return result

    # -- the program's exit (FA2-2a) ---------------------------------------------------------------------------
    def close_for_exit(self):
        """The program is ending: from here run_session refuses. Under the session lock, so a start either made its
        thread before this (and the exit's clean_stop sees it) or starts nothing."""
        with self._lock:
            self._closing = True

    def wait_ended(self, slice_s=EXIT_WAIT_SLICE_S, max_s=None):
        """Block until no session thread of this process is alive. Every exit calls it after clean_stop: a stop
        that gave up (STOP_LATE: a launcher step, e.g. an adb call inside a deploy step, has not reached its own
        safe point) is never followed by a process exit that kills that thread mid-step (rule 5: a killed run
        leaves permissive, /vendor rw). No upper bound: the launcher's own steps end by their own time-outs; while
        it waits the window shows 'stopping' with EXIT_WAIT_TEXT. Returns True when it had to wait.
        Review of b99dae91 item 3, re-review item 1 (never leave people's devices changed): after EXIT_WAIT_MAX_S the
        window says it again and the run log says why; the exit goes on early only when the core says nothing on the
        goggles can be left half-done (`exit_safe`: the picture runs with this session's watchdog watching, or main()
        returned). While the closed order's pre-guard window is open (SESSION['wd_pending']: SELinux permissive, no
        watchdog yet, e.g. in permissive_first on a slow link), a setup step or a stop step runs, it keeps waiting:
        those steps end by their own time-outs (adb 60 s each) and the park points."""
        told = late = False
        limit = EXIT_WAIT_MAX_S if max_s is None else max_s
        end = time.monotonic() + limit
        while True:
            with self._lock:
                th, kind = self._thread, self._kind
            if th is None or not th.is_alive() or th is threading.current_thread():
                return told
            if not told:
                told = True
                self._emit('status', {'state': 'stopping', 'kind': kind, 'text': shown(EXIT_WAIT_TEXT),
                                      'step': shown(EXIT_WAIT_TEXT)})
            if time.monotonic() >= end:
                safe, why = self._exit_safe()
                if safe:
                    self.note('window exit: the session thread still runs after %.0f s, nothing on the goggles is '
                              'mid-step (%s): the exit goes on' % (limit, why))
                    self._emit('status', {'state': 'error', 'kind': None, **shown_pair(STOP_LATE_TEXT)})
                    return told
                if not late:
                    late = True
                    self.note('window exit: still waiting after %.0f s: %s' % (limit, why))
                    self._emit('status', {'state': 'stopping', 'kind': kind, 'text': shown(EXIT_WAIT_TEXT),
                                          'step': shown(EXIT_WAIT_TEXT), 'since': round(time.monotonic(), 3)})
            th.join(slice_s)

    def _exit_safe(self):
        """(safe, why) from the core's exit_safe(); a core without it, or any error, is never safe."""
        check = getattr(self._core, 'exit_safe', None)
        if check is None:
            return False, 'this core cannot say whether a step on the goggles runs'
        try:
            safe, why = check()
            return safe is True, str(why)
        except Exception as e:  # noqa: BLE001 - doubt keeps the wait
            return False, 'the check failed (%s)' % (str(e)[:120],)

    # -- internals ------------------------------------------------------------------------------------------
    def _call(self, fn, *a):
        try:
            return fn(*a)
        except Exception as e:  # noqa: BLE001 - a stop step never stops the next one
            return 'failed: %s' % (str(e)[:200],)

    def _stop(self, th, kind, reason):
        self.stops += 1
        ev = self._events
        if ev is not None:
            ev.status('request')                        # U4 stop step 1
        else:
            self._emit('status', {'state': 'stopping', 'kind': kind, 'text': shown(stop_texts(kind)[0])})
        begin = getattr(self._core, 'begin_stop', None)
        if begin is not None:
            self.note('step 0 begin_stop: start')
            self._call(begin)                           # 0. no new round, no adb query after a lost connection
            self.note('step 0 begin_stop: end')
        self.note('step 1 request_stop: start')
        req = self._call(self._core.request_stop)       # 1. dead-man stop request (only while ours runs)
        self.note('step 1 request_stop: end: %s' % (req,))
        if ev is not None:
            ev.status('receiver')                       # U4 stop step 2; 'bridge stopped' in the log = step 3
        self.note('step 2 interrupt: start')
        if th.is_alive():
            got = self._call(self._core.interrupt, th)  # 2. = console Ctrl+C
        else:
            got = 'skipped: the session thread already ended'
        self.note('step 2 interrupt: end: %s' % (got,))
        t0 = time.monotonic()
        th.join(self._join_s)                           # 3. the launcher's own finally: stop_once, web360_stop
        joined = not th.is_alive()
        self.note('step 3 join: %s after %.1f s' % ('the session thread ended' if joined else
                                                    'the session thread still runs', time.monotonic() - t0))
        if joined:                                      # 4. never concurrently with the launcher's own stop
            self.note('step 4 stop_once, web360_stop: start')
            self._call(self._core.stop_once)
            self._call(self._core.web360_stop)
            self.note('step 4 stop_once, web360_stop: end')
        code, text = self._end or (0, '')
        clean = joined and not code
        out = stop_texts(kind)[1] if clean else (text or late_text(kind))
        if kind in RESULT_LINES and text:       # 1.10.4: it may have finished before the Stop reached it: its own result
            out = text
        elif kind == 'restore_usb':             # still waiting for Windows: nothing about the goggles (STOP_LATE_TEXT);
            out = stop_texts(kind)[1]           # the driver step's end comes later, with _ended()
        if ev is not None:
            ev.close()                                  # nothing of this session follows its end (review 28 R1)
        extra = end_extra(ev, out)
        if extra.get('code') == ANALOG_PAUSE_CODE:      # 172 item 1: the person pressed Stop: no P1 question after it
            extra = {}
        self._emit('session_end', dict({'kind': kind, 'reason': str(reason), 'clean': clean, **shown_pair(out)}, **extra))
        # 'ended' (not 'idle'): the result stays on Home until the next Start (home.IDLE_STATES; G8 A, lead 26)
        self._emit('status', dict({'state': 'ended' if clean else 'error', 'kind': None, **shown_pair(out)}, **extra))
        self.note('end message queued: clean=%s, state %s' % (clean, 'ended' if clean else 'error'))
        return js.ok(clean=clean, text=shown(out))

    def _worker(self, kind, options, events):
        code, text = 1, ''
        prepare_mask()                 # 183-stopfix review 5: in the session thread, before any Stop can need it
        try:
            try:
                with _pause_scope(getattr(events, 'pause_ok', False)):
                    code, text = self._core.run(options, events)
            except KeyboardInterrupt:
                code, text = self._stop_end(kind)
            except Exception as e:  # noqa: BLE001 - a session never takes the window down
                code, text = 1, 'Unexpected problem: %s' % (e,)
                try:
                    sys.stderr.write(traceback.format_exc())
                except Exception:  # noqa: BLE001
                    pass
        except KeyboardInterrupt:      # the stop's Ctrl+C landed in a handler above
            code, text = self._stop_end(kind)
        finally:
            self._ended(kind, *own_end(events, kind, code, text), events)

    def _stop_end(self, kind):
        """(code, text) of a session the stop's Ctrl+C ended outside the core's own run(): the core's verdict
        (LauncherCore.stop_end, 183-stopfix R1 / 5c) when it has one, else the kind's stopped words. Never raises."""
        end = getattr(self._core, 'stop_end', None)
        if end is not None and kind != BRIDGE_KIND:
            try:
                return end()
            except BaseException:  # noqa: BLE001 - a late Ctrl+C or an error: the verdict below is not claimed
                return 1, STOP_UNCONFIRMED_TEXT
        return 0, stop_texts(kind)[1]

    def _ended(self, kind, code, text, events=None):
        # 172 item 1: P1 said no (WindowHooks.ask_pause: nobody was asked) and the launcher refused P1_win: the person's
        # choice point, so a clean end with the P1 text; the page asks P1 (code) and Continue runs this start again
        pause = kind in PAUSE_KINDS and getattr(events, 'end_code', None) == ANALOG_PAUSE_CODE
        if pause:
            code, text = 0, ANALOG_PAUSE_END_TEXT       # 172-c m5: a statement; the page's dialog asks the question
        asked_by_answer = False
        with self._lock:
            self._end = (code, text)
            # a stop that gave up (STOP_LATE: clean_stop returned while this thread ran on) left the end to us
            stopping = self._stop_evt is not None and not self._stop_evt.is_set()
            if not stopping and self._thread is threading.current_thread():
                self._thread = None
            if pause and not stopping:
                # the start answers (or answered) ok: checks passed, or the page has its answer: session_end asks P1
                if getattr(events, 'answered', True) or events.checked.is_set():
                    self._pause_redo = (kind, list(self.last_options))
                else:                    # run_session still waits: its answer asks P1 (no restart kept here)
                    events.pause_refused = asked_by_answer = True
        if not stopping:                 # ended by itself (an error, --once, Back) or after a stop that gave up
            if events is not None:
                events.close()           # its pending 5-s check never follows this end (review 28 R1)
            clean = not code
            out = text or (ENDED_TEXT if clean else PROBLEM_TEXT)
            extra = end_extra(events, out)
            if asked_by_answer:          # one question: run_session's answer carries the code, not this event
                extra = {}
            self._emit('session_end', dict({'kind': kind, 'reason': 'ended', 'clean': clean, **shown_pair(out)}, **extra))
            self._emit('status', dict({'state': 'ended' if clean else 'error', 'kind': None, **shown_pair(out)}, **extra))


# -- the real core: the launcher in this process ------------------------------------------------------------

class LineTap:
    """The session's run-log file with a reader: every write goes to the file unchanged (its errors too); each
    complete line also goes to on_line, which never breaks a write."""

    def __init__(self, fh, on_line):
        self.fh, self.on_line = fh, on_line
        self._buf = ''
        self._lock = threading.Lock()

    def write(self, s):
        n = self.fh.write(s)
        try:
            with self._lock:
                *lines, rest = (self._buf + str(s)).split('\n')
                self._buf = rest[-TAP_BUF:]
            for ln in lines:
                self.on_line(ln)
        except Exception:  # noqa: BLE001
            pass
        return n

    def flush(self):
        return self.fh.flush()

    def close(self):
        return self.fh.close()

    def __getattr__(self, name):
        return getattr(self.fh, name)


OPTIONS_LINE = 'window session: %s; options: %s'


def options_text(options):
    """The session's launcher options as one command-line string (Windows quoting), '(none)' when empty."""
    import subprocess
    return subprocess.list2cmdline([str(o) for o in options or ()]) or '(none)'


def _flush():
    """A Python call and a loop: CPython raises a pending async exception at these points."""
    for _ in range(3):
        pass


def _interrupt_thread(th):
    import ctypes
    ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(th.ident), ctypes.py_object(KeyboardInterrupt))


class WindowHooks:
    """The window's side of the launcher's hook object (`shramko_goggles_link.Hooks`, lead decision 1): passed as
    `main(options, hooks)`, so no launcher function and no `sys.argv` is swapped. One per session.
      instance_guard: marks "the launcher's own checks passed" and reuses the one-copy guard the window process
                      took at start (takes it only when the window has none).
      stream:         keeps `args`, `adb`, `deploy` for the stop, chains the window's pushes after the console's own
                      on_stats / on_picture / on_goggles_log, runs the launcher's stream_rounds with these hooks.
      park:           after Stop began: KeyboardInterrupt (= console Ctrl+C), so no new round and no adb query."""

    def __init__(self, core, launcher, events):
        self.core, self.sl, self.events = core, launcher, events

    def instance_guard(self, argv):
        self.core._tap_log(self.events)  # main()'s start_log() ran just before: its milestone lines become steps
        # FA2-3 (G8 A2, lead 26): the run log says what this session was started with (the table's --goggles etc.)
        self.core._log(OPTIONS_LINE % (self.events.kind, options_text(argv)))
        self.events.checks_passed()
        if self.core.guard is None:
            self.core.guard = self.sl.take_instance_guard(argv)
        return self.core.guard

    def stream(self, argv, adb, args, deploy, eyepiece_pc):
        core = self.core
        core.args, core.adb, core.deploy, core._ep = args, adb, deploy, eyepiece_pc
        core._chain(args, self.events)
        self.events.status('service')    # stream_rounds begins with reach_service_mode
        with core._plock:
            core.phase = 'stream'
        try:
            return self.sl.stream_rounds(argv, adb, args, deploy, eyepiece_pc, hooks=self)
        finally:
            with core._plock:
                core.phase = 'stop'      # main()'s finally (stop_once, web360_stop) runs next: never interrupted
            _flush()                     # a Ctrl+C sent just before lands here, not inside that finally

    @property
    def reach_cancel(self):
        """Review of b99dae91 item 3: the service-mode wait of stream_rounds (reach_within's `cancel`) ends at its next
        check once the window's stop began (ServiceModeCancelled, then this park point), with no time limit there."""
        return self.core.stopping

    def park(self):
        if self.core.stopping.is_set() and self.core.phase in ('setup', 'stream'):
            self.core.requested.wait(REQUEST_BUDGET_S + 0.5)   # the dead-man request first, then the launcher's stop
            raise KeyboardInterrupt      # the window's stop began: no new round, no adb query (as Ctrl+C)
        self.sl.park_if_deadman_stopping()

    def ask(self, prompt):
        """A question main() would put to the console (today only the N3 report's consent, `input()` there). The
        window asked before the start: GogglesApi.n3_report(risk_ack) starts the 'n3_report' session only after the
        person accepted the consent text the window shows (gui/jsapi.py), so that session answers 'y'. Any other
        question answers '' (= no, stop): a session never waits on a console nobody sees."""
        answer = 'y' if self.events.kind == 'n3_report' else ''
        self.core._log('window answer to the question %r: %r' % (str(prompt)[:80], answer))
        return answer

    def ask_pause(self, prompt):
        """171 coexist C2b: P1 (pause Analog FPV Permanent until the next power-on), asked by deploy after its reads.
        172-keep-screen: the window asks P1 before the start (a start on goggles with a Keep fact answers
        'analog_pause'; Continue = home.pause_analog(True), then the same start): only a start that carries that yes
        answers True here (`events.pause_ok`, this one session). Any other start was not asked: no, so deploy refuses
        P1_win with zero writes and `tgd stop` is never sent without the person's yes."""
        if getattr(self.events, 'pause_ok', False) is True:
            self.core._log('window answer to P1 %r: yes (Continue pressed in the window before this start)'
                           % (str(prompt)[:80],))
            return True
        self.core._log('window answer to P1 %r: no (not asked before this start; the window asks it now)'
                       % (str(prompt)[:80],))
        if getattr(self.events, 'kind', None) in PAUSE_KINDS:   # 172 item 1: only a start a yes can carry
            self.events.end_code = ANALOG_PAUSE_CODE   # Session._ended turns this end into the P1 question
        return False
    # review minor 2: nobody was asked, so the refusal is P1_win (the window cannot pause it yet; --cli --pause-analog),
    # not P1_no ("was left running"); tg_coexist.handover reads this mark
    ask_pause.no_dialog = True


class LauncherCore:
    """`shramko_goggles_link.main(options, WindowHooks(...))` in the session thread: the console's own path with
    the window's hooks; nothing in the launcher module is replaced for the run."""

    def __init__(self, guard=None, launcher=None, eyepiece=None):
        self.guard = guard
        self._sl, self._ep = launcher, eyepiece
        self.args = self.adb = self.deploy = None
        self.phase = 'idle'           # idle | setup | stream | stop
        self.stopping = threading.Event()
        self.requested = threading.Event()   # the window's dead-man request ended (or none was due): park may stop
        self.requested.set()
        self.finished = False         # main() returned: its own finally (stop_once, web360_stop) has run
        self._plock = threading.Lock()   # phase changes and the Ctrl+C injection never interleave
        self._owner = None            # the thread that runs main() (the stream's park point acts only there)
        self._stream_parked = False   # the stream's park point raised for this session's stop (once)

    def begin_stop(self):
        self.requested.clear()        # Session._stop sends the dead-man request right after this
        self.stopping.set()

    def launcher(self):
        if self._sl is None:
            import shramko_goggles_link as sl
            self._sl = sl
        return self._sl

    def _chain(self, args, events):
        base_stats, base_pic = args.on_stats, args.on_picture
        base_log = getattr(args, 'on_goggles_log', None)
        held = {}

        def on_stats(line):
            base_stats(line)
            self._park_in_stream()       # 182-stopreconnect: a stream after a lost Ctrl+C ends at its next stats line
            try:
                events.stats(line, held.get('stats'))
            except Exception:  # noqa: BLE001
                pass

        def on_picture(capture, encoder, fps, stats):
            base_pic(capture, encoder, fps, stats)
            held['stats'] = stats
            try:
                events.picture(capture, encoder, fps, stats)
            except Exception:  # noqa: BLE001
                pass
            events.plan_settings(getattr(args, 'plan', None), capture, encoder, fps,   # u161-quality B1 item 2
                                 getattr(args, 'mbit', None))                         # m1: the encoder's own
            if not held.get('pump'):
                held['pump'] = True
                threading.Thread(target=self._pose_pump, args=(held, events), name='ggl-pose', daemon=True).start()

        def on_goggles_log(line):
            if base_log is not None:
                base_log(line)
            try:
                events.goggles_log(line)
            except Exception:  # noqa: BLE001
                pass

        args.on_stats, args.on_picture, args.on_goggles_log = on_stats, on_picture, on_goggles_log

    def _park_in_stream(self):
        """182-stopreconnect (G8 train T1): the stream's park point. The stop's Ctrl+C is one asynchronous exception;
        CPython drops one raised inside a finalizer or callback ("Exception ignored in"), and then the session
        streamed on after Stop until the window closed. Once the stop began, the session thread's next stats line
        raises KeyboardInterrupt (= console Ctrl+C) after the dead-man request; other threads are never touched.
        Review of b99dae91 item 2: once per stop, and never from a line of the stream's own cleanup (eyepiece_pc
        in_cleanup: ffmpeg's end, the reader, the pan thread and the socket are always ended)."""
        if (self.stopping.is_set() and not self._stream_parked and self.phase in ('setup', 'stream')
                and threading.current_thread() is self._owner):
            cleaning = getattr(self._ep, 'in_cleanup', None)
            if cleaning is not None and cleaning():
                return
            self._stream_parked = True
            self.requested.wait(REQUEST_BUDGET_S + 0.5)
            raise KeyboardInterrupt

    def _pose_pump(self, held, events, every_s=None):
        """Section 12 item 1: the 'pose' event for the 360 indicator from the sender's stats dict (the one on_picture
        got; the sender updates it in place), at most every POSE_EVERY_S and only for a new pose (pose_seq). Ends
        with the stream (phase leaves 'setup' / 'stream'). Reads only; never raises."""
        last = None
        while self.phase in ('setup', 'stream') and not self.stopping.is_set():
            try:
                stats = held.get('stats') or {}
                seq = stats.get('pose_seq')
                if seq is not None and seq != last:
                    payload = pose_payload(stats, time.monotonic())
                    if payload is not None:
                        last = seq
                        events.pose(payload)
            except Exception:  # noqa: BLE001 - the indicator never breaks the stream
                pass
            time.sleep(POSE_EVERY_S if every_s is None else every_s)

    def _tap_log(self, events):
        """U4: the session's run log (main() opened it with start_log() just before the instance guard) gets a
        LineTap, so the launcher's own milestone lines (say() through the Tee, log_only(), the stop's lines) become
        status steps. Nothing in the launcher changes; _close_log closes the tap with the log. No log = no tap."""
        try:
            log = getattr(self.launcher(), 'LOG', None)
            fh = log.get('fh') if isinstance(log, dict) else None
            if fh is None or isinstance(fh, LineTap):
                return None
            tap = LineTap(fh, events.line)
            log['fh'] = tap
            for s in (sys.stdout, sys.stderr):
                if getattr(s, 'fh', None) is fh:
                    s.fh = tap
            return tap
        except Exception:  # noqa: BLE001 - steps are a display; the session goes on without them
            return None

    def _close_log(self, streams):
        """Section 12 item 5: one log per session. The launcher's start_log() opens a run log and wraps sys.stdout /
        sys.stderr in a Tee at every start; the window starts many sessions in one process, so after each session
        the streams go back to what they were before it and its log file is closed. LOG['path'] stays (lane C
        reports on the last session's log)."""
        sys.stdout, sys.stderr = streams
        log = getattr(self.launcher(), 'LOG', None)
        fh = log.get('fh') if isinstance(log, dict) else None
        if fh is not None:
            log.update(fh=None, console=None)
            try:
                fh.close()
            except Exception:  # noqa: BLE001
                pass

    def run(self, options, events):
        sl = self.launcher()
        hooks = WindowHooks(self, sl, events)
        self.args = self.adb = self.deploy = None
        self.stopping.clear()
        self.requested.set()
        self.finished = False
        self._owner = threading.current_thread()
        self._stream_parked = False
        self.phase = 'setup'
        code, text = 0, ''
        streams = (sys.stdout, sys.stderr)
        os.environ.pop(GOGGLES_ENV, None)    # section 12 item 3: only this session's --goggles reaches main()
        try:
            sl.main(list(options), hooks)
        except KeyboardInterrupt:
            code, text = self.stop_end()     # 183-stopfix R1 / 5c: the success words only from a confirmed stop
        except SystemExit as e:
            if isinstance(e.code, int) or e.code is None:
                code = e.code or 0
                text = getattr(events, 'refused', '') if code else ''
                if text:
                    self._problem_line(text)
            else:
                code, text = 1, str(e.code)
                self._problem_line(text)
        except getattr(sl, 'AssistantUnchecked', ()):    # lead decision A1: the console's words have no i18n key
            code, text = 1, texts.ASSISTANT_OPEN_TEXT
            self._problem_line(text)
        except sl.Fatal as e:
            code, text = 1, str(e)
            self._problem_line(text)
        except Exception as e:  # noqa: BLE001
            code, text = 1, 'Unexpected problem: %s' % (e,)
            self._log(traceback.format_exc())
        finally:
            self.phase = 'idle'
            self.finished = True
            os.environ.pop(GOGGLES_ENV, None)    # and it never targets a later session or a device-table read
        self._after(code)
        self._close_log(streams)
        return code, text

    def stop_end(self):
        """183-stopfix R1 / 5c: (code, text) of a session that the window's stop (= console Ctrl+C) ended. STOPPED_TEXT
        only when the launcher's own checked stop confirmed the goggles are back; else (1, STOP_UNCONFIRMED_TEXT) and
        the reason in the run log. Since 1bad9107 every Ctrl+C end said "back to their own state", also when the stop
        logged "receiver not stopped ... switch the goggles off and on" (adb offline) or RECOVERY (the watchdog did
        not finish, SELinux still permissive). The reason is the stop's own verdict (shramko_goggles_link
        stop_unconfirmed), never a log line; a launcher without it keeps the old words."""
        verdict = getattr(self.launcher(), 'stop_unconfirmed', None)
        try:
            why = verdict() if verdict is not None else ''
        except Exception as e:  # noqa: BLE001 - doubt is not a confirmed stop
            why = 'the stop verdict could not be read (%s)' % (masked(str(e)[:120]),)
        if not why:
            return 0, STOPPED_TEXT
        self._log('window stop: the goggles could not be confirmed back to their own state (%s); the end says so'
                  % (masked(why),))
        return 1, STOP_UNCONFIRMED_TEXT

    def _problem_line(self, text):
        """The console's `Problem: ...` line (run() in the launcher) for a session the window runs: the run log and the
        report signature need it; without it an adb that is not found left an error exit with no reason (08.12)."""
        self._log('\nProblem: %s' % text)

    def _log(self, text):
        try:
            self.launcher().log_only(text)
        except Exception:  # noqa: BLE001
            pass

    def _after(self, code):
        """What run() does after main() returned, minus the console's offers and Enter prompt (R20-S1)."""
        sl = self.launcher()
        for step in (lambda: sl.keys_stop(), lambda: sl.set_phase('ended'),
                     lambda: sl.feedback_end(code, sl.stop_trouble())):
            try:
                step()
            except BaseException:  # noqa: BLE001 - a late Ctrl+C or a feedback error never escapes
                pass

    # -- S1 steps -------------------------------------------------------------------------------------------
    def interrupt(self, th):
        # never once main()'s finally may have begun (phase 'stop' / 'idle'); bounded (182-stopreconnect): a stop
        # step never waits without end, the park points end the session when this Ctrl+C is not sent
        if not self._plock.acquire(timeout=REQUEST_BUDGET_S):
            return 'lock not taken in %.1f s (phase %s): interrupt skipped' % (REQUEST_BUDGET_S, self.phase)
        try:
            fb = getattr(self.launcher(), 'FB', None)
            if isinstance(fb, dict) and fb.get('stop_open'):
                # 183-stopfix review 4: the launcher's checked stop runs (the lost path's stop_once inside eyepiece_pc.run's
                # finally, phase 'stream'): a Ctrl+C would cut it part-way. It is waited for, as main()'s own stop is
                # (phase 'stop'); right after it the rounds' park point (begin_stop ran) raises KeyboardInterrupt
                return ('lock taken, phase %s: interrupt skipped: the checked stop of the receiver runs; the park point '
                        'after it ends the session' % self.phase)
            if self.phase in ('setup', 'stream') and th.ident is not None:
                _interrupt_thread(th)
                return 'lock taken, phase %s: interrupt sent' % self.phase
            return 'lock taken, phase %s: interrupt skipped' % self.phase
        finally:
            self._plock.release()

    def exit_safe(self):
        """Re-review of a0a40bb8 item 1: (True, why) only when ending the process now leaves nothing on the goggles
        half-done: main() returned (its own stop ran), or the picture runs (launcher phase 'stream', between the
        rounds' steps) with this session's watchdog watching (no SESSION['wd_pending']) and no stop step open
        (FB['stop_open']). Else (False, why): main()'s steps before the rounds or its finally, a setup step (service
        mode, deploy, permissive_first, its unwind), or the closed order's pre-guard window."""
        phase = self.phase
        if phase == 'idle':
            return True, "main() returned: the launcher's own stop ran"
        if phase != 'stream':
            return False, 'launcher phase %s (its own steps before the rounds, or its stop)' % phase
        session = getattr(self.deploy, 'SESSION', None) or {}
        fb = getattr(self._sl, 'FB', None) or {}
        if session.get('wd_pending'):
            return False, 'SELinux is permissive and no watchdog of this session watches yet (wd_pending)'
        if fb.get('stop_open'):
            return False, 'the checked stop of the receiver runs'
        if fb.get('phase') != 'stream':
            return False, 'a setup step runs (launcher phase %s)' % (fb.get('phase'),)
        return True, "the picture runs and this session's watchdog watches"

    def active(self):
        if self.deploy is None:
            return False
        import deadman
        return deadman.session_active(self.deploy.SESSION)

    def request_stop(self):
        try:
            return self._request_stop()
        finally:
            self.requested.set()

    def _request_stop(self):
        if self.adb is None:
            return 'request skipped: adb not known yet'
        if not self.active():
            return 'request skipped: session inactive'
        result = {}

        def send():
            try:
                self.deploy.request_stop(self.adb, timeout=REQUEST_TIMEOUT_S)
                result['ok'] = True
            except Exception as e:  # noqa: BLE001 - the watchdog's time-out is the fallback
                result['err'] = str(e)[:200]

        th = threading.Thread(target=send, name='ggl-stop-request', daemon=True)
        th.start()
        th.join(REQUEST_BUDGET_S)
        self._log('window stop: dead-man stop request %s' % ('sent' if result.get('ok') else
                                                             'not taken (%s)' % masked(result.get('err', 'no answer'))))
        return 'sent' if result.get('ok') else 'failed'

    def stop_once(self):
        """The launcher's stop_once (args.on_stop) when main()'s own finally did not run it; after main() returned
        it already ran there, so on_stop is called once per session."""
        stop = getattr(self.args, 'on_stop', None) if self.args is not None else None
        if stop is not None and not self.finished:
            stop()

    def web360_stop(self):
        if self.args is not None and self._ep is not None:
            self._ep.web360_stop(self.args)
