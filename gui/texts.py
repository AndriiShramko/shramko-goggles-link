"""The window's words for what the launcher says (lane u161-ux S2, train 1.6.1).

Item 2 (owner): the window never tells people to run command-line keys ("Run with ...", `--...`). The launcher keeps
its console texts (the console and the run log need them; README's developer section lists the keys); every event to
the page goes through `window_payload()` in `gui/host.Bus.emit`, which rewrites the known texts into window words and
drops any other sentence that still names a key.

Item 10 (lead 27): the bridge (lane u161-f1) refuses a device whose identity answer says Goggles 2 without the risk-box
consent, with the code `goggles2_needs_consent`. Any status / session_end that carries that code (as `code`, or in its
text, or the refusal sentence itself) leaves here with `code: CONSENT_CODE` and CONSENT_TEXT; the Goggles screen then
shows the risk box for that device (gui/goggles.py remembers it) and its Start adds `--goggles2-consent`.

Item 4: the words the window shows before Start and at the moment the program sees a wrong state. The two "at the
moment" hints need gui/stream.py (lane u161-f1) to map the launcher's log lines AT_THE_MOMENT to a step with the hint.
"""
import re

from gui import i18n

KEY = re.compile(r'(?<![\w-])--[a-z][a-z0-9-]*(?:=\S+)?')
GENERIC = 'The program stopped here. The run log has the details: Report a problem attaches it.'
RULES = (
    (re.compile(r'choose one with --goggles <name>'), 'choose them on the Goggles screen'),
    (re.compile(r'\s*\(no --goggles given\)'), ''),
    (re.compile(r'--experimental-bridge is not available in this build\.'),
     'The Goggles 2 / Integra path is not available in this build.'),
    (re.compile(r"--play360 ('[^']*'|\"[^\"]*\"|\S+) is not a file"), r'The video \1 is not a file'),
    (re.compile(r'Unknown --monitor (\S+): nothing was started \(see --list-monitors\)\.'),
     r'Unknown monitor \1: nothing was started.'),
    (re.compile(r'--tinkerglass runs in the console version for now: start the program with --cli --tinkerglass\.'),
     'The tinkerglass mode runs only in the console version for now (see docs/TINKERGLASS.md).'),
    # 1.10.4: step 2 of notices.RECOVERY; without it the page showed a bare "2."
    (re.compile(r'Run the program with --uninstall to remove our files from the goggles\.'),
     'Press "Remove from the goggles" on the Goggles screen.'),
    (re.compile(r'\s*\([^()]*--[a-z][^()]*\)'), ''),          # a bracket that names a key goes
)
TEXT_KEYS = ('text', 'hint', 'step', 'before')
TEXT_EVENTS = ('status', 'session_end', 'report_offer')

CONSENT_CODE = 'goggles2_needs_consent'
CONSENT_TEXT = ('These goggles answered as DJI Goggles 2 (experimental). Read the risk box and confirm to '
                'continue.')
# the refusal sentence of u161-f1's spec ("... open the Goggles screen and confirm the risk box first.")
CONSENT_SENTENCE = re.compile(r'(?i)DJI Goggles 2 \(experimental\):? open the Goggles screen and confirm the risk box')
# review 28 M1/A2: a Goggles 2 (by its USB name, or one that answered as a Goggles 2) starts only behind the Goggles
# screen's risk box; every other Start (the bar, Home, the Simulator tab) says so and starts nothing
BOX_START_TEXT = ('DJI Goggles 2 start only on the Goggles screen: read the risk box there, tick it and press '
                  '"Start Goggles 2". Nothing was started.')

# item 4: before Start, per detected model (diag-a.md section 9, "Minimal steps that really matter")
BEFORE_START_G3 = 'Before Start: switch the goggles on (screen lit) and connect the cable.'
BEFORE_START_BRIDGE = ('Before Start: switch the goggles on, connect a data cable, then on the goggles open '
                       'More > DJI Virtual Flight. If DJI Assistant 2 is running, close it first.')
SWITCH_ON_HINT = 'Switch the goggles on (screen lit). The program goes on by itself once they answer.'
BRIDGE_PICTURE_HINT = 'If the goggles still show the Virtual Flight screen, press Stop and Start again.'
# the launcher's own sentences that end a session (F5 and F7 of lead 37): the same words as shramko_goggles_link's
# constants of the same names (tests/test_adb_not_seen.py, tests/test_screen_held.py compare them)
ADB_NOT_SEEN_TEXT = ('Windows sees the goggles, but adb on this PC does not reach them.\n'
                     '  Close phone-mirroring and remote-control programs (many of them bring their own adb), unplug the '
                     'USB cable,\n  plug it in again and run this program again.')
# C3 (1.6.9): every adb row offline and only this program's adb runs (shramko_goggles_link.ADB_OFFLINE_TEXT)
ADB_OFFLINE_TEXT = ('Windows sees the goggles, but adb on this PC lists them as offline.\n'
                    '  Switch the goggles off and on, plug the cable into a USB port on the PC itself (not a hub or '
                    'the front panel),\n  then try again.')
SCREEN_HELD_TEXT = ("It looks like the goggles' own video holds the screen, so the picture could not start.\n"
                    '  Switch the drone or the air unit off, or leave the live view on the goggles, then start again.')
# for u161-f1 (gui/stream.py): launcher / bridge log lines -> the window's hint at that moment
AT_THE_MOMENT = (
    ('The goggles are connected but not answering yet', SWITCH_ON_HINT),      # Goggles 3, shramko_goggles_link.py
    ('Control handshake timed out', SWITCH_ON_HINT),                         # Integra / Goggles 2, bridge engine
)

# F9 (1.6.7): the sender's refusal of a 360 start on a PC without Chrome and Edge (eyepiece_pc.web360_check)
NO_CHROME = 'This 360 mode needs Google Chrome or Microsoft Edge on this PC. Install Chrome and start again'

# the fixed sentences above that reach the page, each with its key in gui/ui/i18n/en.json (test (b) checks them)
_KNOWN = {GENERIC: 'py.texts.generic', CONSENT_TEXT: 'py.texts.consent', BOX_START_TEXT: 'py.texts.box_start',
          BEFORE_START_G3: 'py.texts.before_g3', BEFORE_START_BRIDGE: 'py.texts.before_bridge',
          NO_CHROME: 'py.texts.no_chrome', SWITCH_ON_HINT: 'py.texts.switch_on', BRIDGE_PICTURE_HINT: 'py.texts.bridge_picture'}


# Train 1.7.0 lane 3: the stop and hint texts of lanes 1 and 2 (docs/wip/170-l1.md, 170-l2.md "Texts for lane 3"),
# without the launcher's leading spaces and with `{name}` where its constant has %d / %s
# (tests/test_window_texts_170.py formats both and compares). localize() finds them at a line start of a longer text.
# I2: adb lists nothing and only this program's adb runs (shramko_goggles_link.ADB_NOT_LISTED_TEXT)
ADB_NOT_LISTED_TEXT = ('Windows sees the goggles, but adb on this PC does not list them.\n'
                       '  Switch the goggles off and on, plug the cable into a USB port on the PC itself (not a hub or '
                       'the front panel),\n  then try again.')
SETUP_FAILED = 'Setting up the receiver in the goggles failed:'      # the 1.6.9 head of a failed setup (its reason follows)
SETUP_AGAIN = 'Switch the goggles off and on, connect them again and run this program again.'
SETUP_LINK_LOST_TEXT = ('The goggles went away from this PC during setup, so the receiver was not installed.\n'
                        '  Plug the cable into a USB port on the PC itself (not a hub or the front panel), try another '
                        'USB-C cable,\n  switch the goggles off and on, then run this program again.')
SETUP_LOST_LINE = 'The goggles went away from this PC during this setup (times: {n}).'
REPORT_FW_LINE = 'If it repeats, send us the report file named below - it has the firmware version.'
REPORT_LINE = 'If it repeats, send us the report file named below.'
LINK_DROP_HINT = ('The connection to the goggles keeps ending soon after the start. Plug the cable into a USB port '
                  'on the PC itself (not a hub or the front panel), try another USB-C cable, and switch the goggles '
                  'off and on.')
LINK_DROP_TEXT = ('The connection to the goggles kept ending soon after the start, so this program stopped '
                  '(times in a row: {n}).\n'
                  '  Plug the cable into a USB port on the PC itself (not a hub or the front panel), try another '
                  'USB-C cable,\n  switch the goggles off and on, then run this program again.')
LINK_DROP_LAST = ('Leave this window open: when the goggles are back, this program stops the receiver on them and '
                  'ends. It does not start the picture again.')
# B-135: shramko_goggles_link.WTFOS_LINK_LOST_TEXT. Its 14 non-English values are machine translations until a native
# speaker checks them
WTFOS_LINK_LOST_TEXT = ('wtfosG3 / ThirdParty is running on these goggles, and it can cut the connection, so this program '
                        'stopped.\n  Close other programs for the goggles on this PC, also those next to the clock.\n'
                        '  Then switch the goggles off and on and press Start.\n'
                        '  If it comes back, remove wtfosG3 / ThirdParty from the goggles with its own uninstaller. '
                        'Switching off only its Visor plugin is not enough.')
# review-39 F1: shramko_goggles_link.SERVICE_MODE_STOP_TEXT ({n} = deploy_goggles3.REACH_AGAIN_S)
SERVICE_MODE_STOP_TEXT = ('The goggles are on USB but did not go into service mode within {n} s, so this program '
                          'stopped.\n  Switch the goggles off and on, then run this program again.')
# B-084 (1.8.5): shramko_goggles_link.NO_ANSWER_TEXT (no answer to the USB handshake after its tries), and the hint
# for its wait line NO_ANSWER_WAIT_TEXT (the goggles told their firmware, so never "Switch the goggles on"; gui/stream.py
# Events.line reads STEP_HINT_LINES). Their 13 non-English values in gui/ui/i18n are machine translations until a
# native speaker checks them
NO_ANSWER_TEXT = ('The goggles are on USB but did not answer the USB handshake, so this program stopped.\n'
                  '  Switch the goggles off and on, plug the cable into a USB port on the PC itself (not a hub or the '
                  'front panel),\n  then run this program again.')
STILL_STARTING_HINT = 'The goggles answered but are still starting. The program waits and goes on by itself.'
STEP_HINT_LINES = (('The goggles answered but are still starting', 'service', STILL_STARTING_HINT),)  # line, step, hint
# Train 1.8.6: bridge_goggles2.SESSION_HELD_END_TEXT (Integra, Goggles 2: the link was lost and every new session refused).
# Its 13 non-English values are machine translations until a native speaker checks them
SESSION_HELD_END_TEXT = ('The USB connection to the goggles was lost, and the goggles did not accept a new picture '
                         'connection for about a minute.\n  Wait a minute and press Start again. If that does not help, '
                         'switch the goggles off and on first.')
# B-009 (1.10.1): bridge_goggles2's texts of the same names (Integra, Goggles 2: MI_04 without a USB driver, the person
# said No to Windows, or the interface did not come back after the setup). Their 14 non-English values, and the last
# sentence of py.home.e3t_nodriver, are machine translations until a native speaker checks them
NO_USB_DRIVER_TEXT = ("Windows has no USB driver for the goggles' control connection yet, so this program cannot talk to "
                      'them.\n  Press Start again and click Yes when Windows asks for permission: the program sets the '
                      'driver up by itself.')
NOTHING_CHANGED_TEXT = 'No driver was changed on this PC and nothing was sent to the goggles.'
USB_BACK_LATE_TEXT = ('The USB driver for the goggles is set up, but their control connection has not come back yet.\n'
                      '  Unplug the USB cable, plug it in again and press Start again.')
SILENT_BLOCK_TEXT = ('SELinux: the goggles stopped answering right after the one write, so this PC could not check '
                     'it; nothing more was written. It may stay permissive until the goggles restart: switch the '
                     'goggles off and on.')
ADB_LOST_SETUP = 'adb lost the goggles during setup ({where}): {words}'     # deploy_goggles3; adb's words stay English
LOADER_FAILED = 'dji_glasses did not come up with the loader'                # the facts after it stay English
NVENC_OLD_CARD_TEXT = ("This program's FFmpeg needs NVIDIA driver {need} or newer for NVENC, and NVIDIA's drivers for "
                       'the {card} end before that version{installed}, so a driver update does not help. This version '
                       'cannot encode on this card for Goggles 2 / Integra; please tell us with "Report a problem".')
INSTALLED = ' (installed: {v})'    # the {installed} of NVENC_OLD_CARD_TEXT (bridge_goggles2: ' (installed: %s)' or '')
_INSTALLED_RX = re.compile(r' \(installed: ([^()\n]+)\)\Z')


def _installed(value):
    """review-l3 n2: the driver this PC has, said in the window's language; anything else stays as it is."""
    m = _INSTALLED_RX.match(value or '')
    return i18n.tr('py.texts.installed', INSTALLED, v=m.group(1)) if m else value



NO_NVIDIA_AMD_MODEL_TEXT = ('These goggles answered as {model} ({code}). This PC has no NVIDIA or AMD video card that can '
                            'encode (video cards found: {cards}).')
ONLY_IDENTITY_SENT = 'Nothing but the identity request was sent to the goggles.'   # bridge_goggles2, may follow it
# B-130 (1.10.4): how an N3 session ends by itself (gui/stream.py n3_end). The 14 non-English values of these and of the N3
# steps are machine translations until a native speaker checks them
N3_LOST_TEXT = 'The connection to the goggles was lost, so the picture stopped. Check the cable and press Start again.'
N3_STEP_TEXT = 'It stopped at step {n} of 5.'
# launcher lines that are the hint of the 'looking' step (gui/stream.py Events.line)
HINT_LINES = (LINK_DROP_HINT, LINK_DROP_LAST)
FORMS = {ADB_NOT_LISTED_TEXT: 'py.texts.adb_not_listed', SETUP_FAILED: 'py.texts.setup_failed',
         SETUP_AGAIN: 'py.texts.setup_again', SETUP_LINK_LOST_TEXT: 'py.texts.setup_link_lost',
         SETUP_LOST_LINE: 'py.texts.setup_lost_line', REPORT_FW_LINE: 'py.texts.report_fw_line',
         REPORT_LINE: 'py.texts.report_line', LINK_DROP_HINT: 'py.texts.link_drop_hint',
         LINK_DROP_TEXT: 'py.texts.link_drop_stop', LINK_DROP_LAST: 'py.texts.link_drop_last',
         WTFOS_LINK_LOST_TEXT: 'py.texts.wtfos_link_lost',
         SERVICE_MODE_STOP_TEXT: 'py.texts.service_mode_stop', NO_ANSWER_TEXT: 'py.texts.no_answer',
         STILL_STARTING_HINT: 'py.texts.still_starting', SESSION_HELD_END_TEXT: 'py.texts.session_held_end',
         NO_USB_DRIVER_TEXT: 'py.texts.no_usb_driver', NOTHING_CHANGED_TEXT: 'py.texts.nothing_changed',
         USB_BACK_LATE_TEXT: 'py.texts.usb_back_late',
         SILENT_BLOCK_TEXT: 'py.texts.silent_block', ADB_LOST_SETUP: 'py.texts.adb_lost_setup',
         LOADER_FAILED: 'py.texts.loader_failed', NVENC_OLD_CARD_TEXT: 'py.texts.nvenc_old_card',
         N3_LOST_TEXT: 'py.texts.n3_lost', N3_STEP_TEXT: 'py.texts.n3_step',
         NO_NVIDIA_AMD_MODEL_TEXT: 'py.texts.no_nvidia_amd_model', ONLY_IDENTITY_SENT: 'py.texts.only_identity'}
_FIELD = re.compile(r'\{(\w+)\}')


def form_rx(english):
    """The regex of a braced FORMS sentence: literal parts as they are, `{n}` digits, a placeholder used before = the
    same text, the last one = the rest of the line, any other the shortest run inside the line. It must end at the
    end, at a line break or before a non-word character ('loader' never matches 'loaders')."""
    parts, seen, out = _FIELD.split(english), set(), []
    for i, part in enumerate(parts):
        if i % 2 == 0:
            out.append(re.escape(part))
        elif part in seen:
            out.append('(?P=%s)' % part)
        elif part == 'n':
            out.append(r'(?P<n>\d+)')
        else:
            out.append(r'(?P<%s>[^\n]+)' % part if i == len(parts) - 2 and not parts[-1] else
                       r'(?P<%s>[^\n]*?)' % part)
        seen.add(part)
    return re.compile(''.join(out) + r'(?=\W|\Z)')


_FORM_RX = tuple((form_rx(en), key, en) for en, key in sorted(FORMS.items(), key=lambda kv: -len(kv[0])))


def _walk(text):
    """`text` with each FORMS sentence that starts a line (after its spaces) or follows another one in the window's
    language; everything else (adb rows, the facts in brackets, log lines) stays as it is. Unchanged when none."""
    out, i, hit, end = [], 0, False, len(text)
    while i < end:
        j = i
        while j < end and text[j] == ' ':
            j += 1
        for rx, key, english in _FORM_RX:
            m = rx.match(text, j)
            if m:
                found = m.groupdict()
                if 'installed' in found:
                    found['installed'] = _installed(found['installed'])
                out.append(text[i:j] + i18n.tr(key, english, **found))
                i, hit = m.end(), True
                break
        else:
            k = text.find('\n', j)
            k = end if k < 0 else k + 1
            out.append(text[i:k])
            i = k
    return ''.join(out) if hit else text


def localize(text):
    """A fixed window sentence of this file in the window's language; any other text comes back unchanged (launcher
    log lines and report payloads stay English). Called where the sentence leaves for the page."""
    key = _KNOWN.get(text) if isinstance(text, str) else None
    for head in (ADB_NOT_SEEN_TEXT, ADB_OFFLINE_TEXT, ADB_NOT_LISTED_TEXT):
        if key is None and isinstance(text, str) and text.startswith(head + '\n'):
            # F5, C3, I2: what adb listed stands under the sentence, as it is
            return i18n.tr(_KNOWN[head], head) + text[len(head):]
    if key:
        return i18n.tr(key, text)
    return _walk(text) if isinstance(text, str) else text


# DJI Assistant 2 may be updating the goggles' firmware: the window asks before a session, the launcher stops one.
# The same words as shramko_goggles_link's constants (tests/test_assistant_safety.py compares them)
ASSISTANT_OPEN_TEXT = ('DJI Assistant 2 is open, so this program does not touch the goggles.\n'
                       '  If it is updating firmware, let the update finish first: cutting it off can leave the '
                       'goggles unusable.\n'
                       '  Then close DJI Assistant 2 and start again.')
ASSISTANT_STAYS_TEXT = ('DJI Assistant 2 is still running and was not forced to close, so this program does not touch '
                        'the goggles.\n'
                        '  Look at its window (it may be asking something, or updating), close it yourself and start '
                        'again.')
ASSISTANT_BACKGROUND_TEXT = 'DJI Assistant 2 has no window left, but a program of it is still running.'
ASSISTANT_NOT_ENDED_TEXT = ('DJI Assistant 2 has no window left, and a program of it is still running: Windows did not '
                            'let this program end it, so this program does not touch the goggles.\n'
                            '  Restart the PC and start again.')
_KNOWN.update({ASSISTANT_OPEN_TEXT: 'py.texts.assistant_open', ASSISTANT_STAYS_TEXT: 'py.texts.assistant_stays',
               ASSISTANT_BACKGROUND_TEXT: 'py.texts.assistant_background',
               ASSISTANT_NOT_ENDED_TEXT: 'py.texts.assistant_not_ended'})

_KNOWN.update({ADB_NOT_SEEN_TEXT: 'py.texts.adb_not_seen', SCREEN_HELD_TEXT: 'py.texts.screen_held',
               ADB_OFFLINE_TEXT: 'py.texts.adb_offline'})
_KNOWN.update(FORMS)


# 1.10.4 (lane 1103-remove-button): how the two removal sessions end, in window words. The launcher says its results only
# in the run log and the console (orchestrator/notices.py UNINSTALL_DONE, shramko_goggles_link.restore_usb with its
# restore_* texts and elevation_message); gui/stream.py own_end() finds those lines and shows the sentence here. Where the
# launcher's line is already one plain sentence it is the same; a USB path, an interface number and an option name go.
# The 14 non-English values are machine translations until a native speaker checks them
UNINSTALL_DONE_TEXT = ('Uninstall finished: the receiver files were removed from the goggles. Switch the goggles off and '
                       'on now to end the debugging session.')
UNINSTALL_STOPPED_TEXT = ('Stopped. The goggles are back to their own state, but the receiver files may still be on them: '
                          'press "Remove from the goggles" again.')
UNINSTALL_LEFT_TEXT = ('Not finished: the receiver files may still be on the goggles. Switch the goggles off and on, '
                       'connect them and press "Remove from the goggles" again.')
RESTORE_DONE_TEXT = 'Done. DJI Assistant 2 can use the goggles again.'
RESTORE_NO_GOGGLES_TEXT = ('Nothing to restore: no DJI goggles were found on USB. Switch the goggles off and on, connect '
                           'them and try again.')
# 1.10.4: the pair the card named left USB (gui/home.py _removal, shramko_goggles_link.PAIR_GONE_TEXT: the same words)
REMOVAL_GONE_TEXT = 'Nothing was changed: the goggles {name} are not on USB now. Connect them and try again.'
RESTORE_OTHER_MODE_TEXT = ('Nothing to restore: the goggles are not in their normal mode. Switch the goggles off and on, '
                           'connect them and try again.')
RESTORE_NOTHING_TEXT = 'Nothing to restore: there is no driver change of this program to undo on these goggles.'
RESTORE_STILL_TEXT = ('Not finished: Windows still uses the driver this program set up. Unplug the goggles, plug them in '
                      'again and try again.')
RESTORE_UNLISTED_TEXT = ('Windows does not list the goggles after the change. Connect them again and try again to check.')
RESTORE_DECLINED_TEXT = 'The Windows confirmation was declined (No), so nothing was changed.'
RESTORE_NO_ANSWER_TEXT = ('The Windows confirmation got no answer in time and closed by itself, so nothing was changed. '
                          'Try again and click Yes.')
RESTORE_UNFINISHED_TEXT = ('The step with administrator rights did not finish in time. Try again to see what changed.')
RESTORE_NOT_STARTED_TEXT = 'Windows could not start the step with administrator rights, so nothing was changed.'
RESTORE_FAILED_TEXT = ('Not changed: the step failed (exit code {n}). Unplug the goggles, plug them in again and try again. '
                       'If it repeats, press "Report a problem".')
RESTORE_STOPPED_TEXT = ('Stopped. If Windows already started the change, or you still click Yes in its question, the '
                        'change is made: try again to check.')
RESTORE_NO_DRIVER_TEXT = ('Done, but Windows has no DJI driver for the goggles now. '
                          'That driver comes with DJI Assistant 2.')
UNINSTALL_LATE_TEXT = ('The stop has not finished yet. Keep the cable in and wait for the end message, then switch the '
                       'goggles off and on before you fly.')      # late = it may still write: no power cut now
REMOVAL_FORMS = {UNINSTALL_LEFT_TEXT: 'py.texts.uninstall_left', RESTORE_FAILED_TEXT: 'py.texts.restore_failed',
                 REMOVAL_GONE_TEXT: 'py.texts.removal_gone'}
FORMS.update(REMOVAL_FORMS)            # the launcher's own words follow the first; the others hold a number, a name
_KNOWN.update(REMOVAL_FORMS)
_FORM_RX = tuple((form_rx(en), key, en) for en, key in sorted(FORMS.items(), key=lambda kv: -len(kv[0])))
_KNOWN.update({RESTORE_NO_DRIVER_TEXT: 'py.texts.restore_no_driver', UNINSTALL_LATE_TEXT: 'py.texts.uninstall_late'})
_KNOWN.update({UNINSTALL_DONE_TEXT: 'py.texts.uninstall_done', UNINSTALL_STOPPED_TEXT: 'py.texts.uninstall_stopped',
               RESTORE_DONE_TEXT: 'py.texts.restore_done', RESTORE_NO_GOGGLES_TEXT: 'py.texts.restore_no_goggles',
               RESTORE_OTHER_MODE_TEXT: 'py.texts.restore_other_mode', RESTORE_NOTHING_TEXT: 'py.texts.restore_nothing',
               RESTORE_STILL_TEXT: 'py.texts.restore_still', RESTORE_UNLISTED_TEXT: 'py.texts.restore_unlisted',
               RESTORE_DECLINED_TEXT: 'py.texts.restore_declined',
               RESTORE_NO_ANSWER_TEXT: 'py.texts.restore_no_answer',
               RESTORE_UNFINISHED_TEXT: 'py.texts.restore_unfinished',
               RESTORE_NOT_STARTED_TEXT: 'py.texts.restore_not_started',
               RESTORE_STOPPED_TEXT: 'py.texts.restore_stopped'})


def window_text(text):
    """`text` without command-line keys: the known launcher texts in window words, any other sentence that names a
    key dropped (GENERIC when nothing is left). Text without `--` comes back unchanged."""
    if not isinstance(text, str) or '--' not in text:
        return text
    out = []
    for line in text.split('\n'):
        t = line
        for rx, rep in RULES:
            t = rx.sub(rep, t)
        if KEY.search(t):
            lead, kept = t[:len(t) - len(t.lstrip())], []
            for s in re.split(r'(?<=[.!?:])\s+', t.strip()):
                if not KEY.search(s):
                    kept.append(s)
                elif kept and kept[-1].endswith(':'):
                    # review 28 m5: no bare colon left: a one-word head ("Hint:") goes with its sentence, a longer
                    # one ends with a full stop ("Could not start.")
                    head = kept.pop()
                    if len(head.split()) > 1:
                        kept.append(head[:-1].rstrip() + '.')
            t = lead + ' '.join(kept) if kept else ''
        if t.strip() or not line.strip():
            out.append(t.rstrip())
    t = '\n'.join(out).strip()
    return t or GENERIC


def needs_consent(payload):
    """True when a status / session_end payload is the bridge's Goggles 2 consent refusal."""
    if not isinstance(payload, dict):
        return False
    if payload.get('code') == CONSENT_CODE:
        return True
    text = payload.get('text')
    return isinstance(text, str) and (CONSENT_CODE in text or bool(CONSENT_SENTENCE.search(text)))


def window_payload(name, payload):
    """The payload the page gets: texts without keys; the consent refusal with its code and the window's sentence.
    Never raises; other events and non-dict payloads come back as they are."""
    try:
        if name not in TEXT_EVENTS or not isinstance(payload, dict):
            return payload
        out = dict(payload)
        for k in TEXT_KEYS + ('text_en',):
            if isinstance(out.get(k), str):
                out[k] = window_text(out[k])
        if name in ('status', 'session_end') and needs_consent(payload):
            out['code'] = CONSENT_CODE
            out['text'] = CONSENT_TEXT
            out['text_en'] = CONSENT_TEXT
        if isinstance(out.get('text'), str):
            out.setdefault('text_en', out['text'])       # the English for the report prefill (review 28 R1-7)
        for k in TEXT_KEYS:
            if isinstance(out.get(k), str):
                out[k] = localize(out[k])
        if out.get('text_en') == out.get('text'):
            out.pop('text_en', None)                      # nothing differs: English payloads stay as they were
        return out
    except Exception:  # noqa: BLE001 - a text rule never stops an event
        return payload
