# SPDX-License-Identifier: AGPL-3.0-or-later
"""Our own files in /vendor/natartos on Goggles 3, and which of them --uninstall may remove (lane 190, H3b).

/vendor/natartos is natartos' folder name (grom-labs/natartos `deploy/inject.sh`), and toolya or g3-console install
other mods there. So the folder is never removed as a whole: only the files below, each by its literal path, and a
folder only when it is empty (rmdir). natartos has files of the same names (its loader, start file, overlay and menu),
so the name alone proves nothing: a file goes only when its SHA-256 is one that a version of this program shipped.
An unknown hash stays.

FILES is what goggles-mods/dist held in every commit and every release tag, the N3 test builds included;
tests/test_190_receiver_files.py reads the tags again and fails when a released name or hash is missing here.
A new receiver build adds its hash here and never drops an old one.

Nothing in this file talks to the goggles: deploy_goggles3 sends LOOK (read-only) and remove_command().
"""
import re

DIR = '/vendor/natartos'
LOADER = DIR + '/natartos_loader.so'
START = DIR + '/inject.sh'          # byte for byte natartos' own deploy/inject.sh (82f1a7d)
FILES = {
    START: ('c7f9fbf8ffed428d87336cb307773c1d54c72eb568c4193bc1d60d46efeb30f5',),
    LOADER: ('fd27b876a6f72faf1ab587605d53f3ca7e1ea6077d26f7a891b4692dc55ac03a',),
    DIR + '/mods/hook_overlay.so': ('f7694142bd48a8bf3153cefcecdf2ca4b087cd1c30e1675ca3923101ea09d247',),
    DIR + '/mods/hook_menu.so': ('f16e997d0623298c5a1d36cf95e25f95a38e1f559beab2c97c6bbf4bdd4c452c',),
    DIR + '/mods/mod_zuim_eyepiece.so': ('9597d47b2c69fa561877a1964a46d0638a449efbca530dc9263267c4268865ea',),
    DIR + '/apps/eyepiece/eyepiece_bridge': (
        '1f2dc24341766e5a0ab935bacf0047f7492e431990dbff61c34e21e69b17cce2',        # until 1.6.1
        'b298f831cd203aa6daa395a63eaf4b6a45602c54f0b00b8322e5a6f2299550cc',        # N3 test builds (1.6.6-n3-test-6 ...)
        'e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43')}       # since 1.6.2
# the empty marks deploy makes with `touch`, by the mod they belong to
MARKS = {p.replace('/mods/', '/enabled/'): p for p in FILES if '/mods/' in p}
# push_verified's upload name: only this program makes it, and a cut upload has no hash to compare
UPLOADS = tuple(p + '.tmp' for p in FILES)
DIRS = (DIR + '/apps/eyepiece', DIR + '/apps', DIR + '/enabled', DIR + '/mods', DIR)

# Read-only: is the folder there, the hash of each file of our names, every file and every folder in it, an end marker.
# An answer without the marker, or with a hash that could not be read, is no answer (adb gone, cut output, refused).
LOOK = (f'if [ -d {DIR} ]; then echo dir=1; else echo dir=0; fi; '
        f'for f in {" ".join([*FILES, *UPLOADS])}; do [ -e $f ] && '
        'echo "sha $f $(sha256sum $f 2>/dev/null | cut -d " " -f 1)"; done; '
        f'find {DIR} ! -type d 2>/dev/null | sed "s/^/file /"; '
        f'find {DIR} -type d 2>/dev/null | sed "s/^/folder /"; echo look=done')
# B-133, outside the folder: what the loader writes at every start of the goggles' screen program (natartos_loader.c:
# STATUS_PATH, BOOTCOUNT_PATH). natartos' own loader writes the same two, so they go only when nothing in DIR is foreign.
# /data/.natartos_disabled is not ours: the loader only reads it, a person or natartos puts it there.
STATE = ('/data/.natartos_status', '/data/.natartos_bootcount')
# Read-only: which of them are there. The end mark comes only when /data could be listed: a refusal is no answer.
STATE_LOOK = (f'ls -a /data >/dev/null 2>&1 && {{ for f in {" ".join(STATE)}; do [ -e $f ] && echo $f; done; '
              'echo state=done; }')
STATE_REMOVE = f'rm -f {" ".join(STATE)}; sync'
# natartos ships files of these two names too; ours take their place at every deploy
REPLACED = (DIR + '/mods/hook_overlay.so', DIR + '/mods/hook_menu.so')

NAMES_SHOWN = 5


class Look:
    """What /vendor/natartos holds. `ours`: files this program shipped (by hash) and its cut uploads; `unknown`: our
    names with another content; `others`: names this program never used; `folders`: folders this program never makes;
    `there`: the folder exists."""

    def __init__(self, there, ours, unknown, others, marks, folders=()):
        self.there, self.ours, self.unknown, self.others, self.marks = there, ours, unknown, others, marks
        self.folders = list(folders)

    @property
    def shared(self):
        """Our own files that stay: the start file and the loader, while another program's mods are in the folder or
        the start file, the loader or a mod there has another content than ours (natartos' own build under the same name;
        its start file has the same bytes as ours). natartos' mods start only through these two, and a start file
        without its loader stops the goggles' own screen program and cannot start it again until the next power-on
        (LD_PRELOAD of a missing library)."""
        if self.others or any(p in (START, LOADER) or '/mods/' in p for p in self.unknown):
            return [p for p in (START, LOADER) if p in self.ours]
        return []

    @property
    def remove(self):
        """The literal paths to remove, the start file first (never a moment with a start file and no loader)."""
        gone = [p for p in [*FILES, *UPLOADS] if p in self.ours and p not in self.shared]
        # a mark goes with its mod: when the mod goes now, or is not there at all
        marks = [m for m in self.marks if MARKS[m] in gone or MARKS[m] not in [*self.ours, *self.unknown]]
        return gone + marks

    @property
    def stays(self):
        """True when something in the folder is not ours to remove, so the folder stays."""
        return bool(self.others or self.unknown or self.shared)

    @property
    def foreign(self):
        """True when something in the folder is not this program's, an empty folder of another program included."""
        return self.stays or bool(self.folders)

    def left(self):
        """After the removal: our files that are still there. A folder alone is no file of ours: stays_line names it."""
        return self.remove


def parse(text):
    """The answer to LOOK as a Look, or None when it is not complete."""
    lines = [ln.strip() for ln in text.splitlines()] if isinstance(text, str) else []
    there = [ln for ln in lines if ln in ('dir=1', 'dir=0')]
    if 'look=done' not in lines or not there:
        return None
    if there[0] == 'dir=1' and 'folder ' + DIR not in lines:
        return None                                     # find lists the folder itself: without it nothing was listed
    sha, found, folders = {}, [], []
    for ln in lines:
        kind, _, rest = ln.partition(' ')
        if kind == 'sha':
            path, _, digest = rest.partition(' ')
            sha[path] = digest.strip().lower()
            if not re.match(r'[0-9a-f]{64}\Z', sha[path]) and path not in UPLOADS:
                return None                             # there, but not readable: neither ours nor another's is known
        elif kind == 'file' and rest.startswith(DIR + '/'):
            found.append(rest)
        elif kind == 'folder' and rest.startswith(DIR + '/') and rest not in DIRS:
            folders.append(rest)
    if any(p not in found for p in sha):
        return None                                     # the list of the folder is not complete: decide nothing
    ours = [p for p in FILES if sha.get(p) in FILES[p]] + [p for p in UPLOADS if p in sha]
    unknown = [p for p in FILES if p in found and p not in ours]
    others = sorted({p for p in found if p not in FILES and p not in UPLOADS and p not in MARKS})
    return Look(there[0] == 'dir=1', ours, unknown, others, [m for m in MARKS if m in found], sorted(set(folders)))


def remove_command(look):
    """The one command that removes our files: explicit literal paths (never a pattern, never -r), then the folders
    that are empty (rmdir refuses the others). While another program's files are in the folder its `mods` and
    `enabled` stay even when empty: natartos writes its marks there."""
    dirs = DIRS[:2] if look.others else DIRS
    rm = f'rm -f {" ".join(look.remove)}; ' if look.remove else ''
    return f'{rm}rmdir {" ".join(dirs)} 2>/dev/null; sync'


def state_there(text):
    """The answer to STATE_LOOK as the list of the state files that exist, or None when /data was not listed."""
    lines = [ln.strip() for ln in text.splitlines()] if isinstance(text, str) else []
    return [p for p in STATE if p in lines] if lines[-1:] == ['state=done'] else None


def state_line(there):
    """The one line about state files left on purpose; `there` None: the goggles did not say what is there."""
    if there is None:
        return (f'The state files {" and ".join(STATE)} were not touched: the goggles did not answer the check that '
                'shows whether they may be removed.')
    return (f'{" and ".join(there)} stay{"s" if len(there) == 1 else ""} too: natartos writes files of the same names, '
            f'and not everything in {DIR} is from this program.')


def _names(paths):
    short = [re.sub(r'[^\w.+@/-]', '?', p[len(DIR) + 1:])[:60] for p in paths]
    more = len(short) - NAMES_SHOWN
    return ', '.join(short[:NAMES_SHOWN]) + (' and %d more' % more if more > 0 else '')


def stays_line(look, before=None):
    """The one line --uninstall says about what it left in the folder, or '' when nothing stays. `before`: the look
    before the removal, for the natartos files whose place ours had taken."""
    parts = []
    if look.there and not look.stays and not look.remove:
        return (f'The folder {DIR} stays: it holds folders of another program and none of our files: {_names(look.folders)}.'
                if look.folders else f'The folder {DIR} stays, empty.')
    if look.others:
        parts.append('%d file%s of another program (natartos) stay%s in the folder this program used: %s.' % (
            len(look.others), '' if len(look.others) == 1 else 's', 's' if len(look.others) == 1 else '',
            _names(look.others)))
        parts.append('This program did not install them'
                     + (', and it left the loader and the start file they need.' if look.shared else '.'))
    if look.unknown:
        parts.append('%d file%s with a receiver name but a content this program never shipped stay%s too: %s.' % (
            len(look.unknown), '' if len(look.unknown) == 1 else 's', 's' if len(look.unknown) == 1 else '',
            _names(look.unknown)))
        if look.shared and not look.others:
            parts.append('What starts them stays with them: %s.' % _names(look.shared))
    if look.others:
        if any(p in before.ours and p not in look.ours for p in REPLACED) if before else False:
            parts.append("While the PC screen was installed, its overlay and menu took the place of natartos' own, and they are "
                         "gone now: to use natartos' mods again, install them again with toolya.")
        parts.append('To remove natartos, open toolya and press "Uninstall".')
    return ' '.join(parts)
