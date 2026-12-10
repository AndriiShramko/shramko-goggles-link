"""The project's Discord server in both programs, README.md and CONTRIBUTING.md (owner, 10.12.2026).

One invite, the same everywhere; on Windows it opens in the person's browser through community.open, like every other
link. The wall "Everyone who helped" says its order is alphabetical and shows GitHub's ranking beside it.
"""
import json
import re
from pathlib import Path

import pytest

from gui import community
from test_gui_ui_rules import SCREENS, SHELL, STATES, parse, scripts, shown_in

ROOT = Path(__file__).resolve().parents[1]
PAGE = SCREENS / 'community.html'
LANGS = sorted(p.stem for p in (ROOT / 'gui/ui/i18n').glob('*.json'))
INVITE = re.compile(r'https://discord\.gg/[A-Za-z0-9]+')
ANY_INVITE = re.compile(r'https?://(?:www\.)?discord(?:\.gg|(?:app)?\.com/invite)/[^\s"\'<>)]*')


def addresses():
    """Where the invite stands -> every invite found there."""
    files = {'Windows': 'gui/community.py', 'Mac': 'mac-app/app/Sources/GogglesLinkCore/ProjectLink.swift',
             'README': 'README.md', 'CONTRIBUTING': 'CONTRIBUTING.md'}
    return {where: ANY_INVITE.findall((ROOT / name).read_text(encoding='utf-8')) for where, name in files.items()}


def node(root, key, value=None):
    found = [n for n in root.iter() if key in n.attrs and value in (None, n.attrs[key])]
    assert len(found) == 1, (key, value, len(found))
    return found[0]


# ---- the invite: fails until the lead puts the real address in (lane discord-app, 10.12.2026) -----------------------

def test_the_invite_is_one_real_address_in_both_programs_and_in_the_texts():
    found = addresses()
    assert {where: len(urls) for where, urls in found.items()} == {'Windows': 1, 'Mac': 1, 'README': 1,
                                                                   'CONTRIBUTING': 1}, found
    assert len({url for urls in found.values() for url in urls}) == 1, found
    assert found['Windows'] == [community.LINKS['discord']]
    assert INVITE.fullmatch(community.DISCORD) and 'PLACEHOLDER' not in community.DISCORD, community.DISCORD


# ---- the Windows window ---------------------------------------------------------------------------------------------

def test_the_button_is_beside_the_analog_one_on_every_screen_and_calmer():
    root = parse(SHELL)
    b, side = node(root, 'data-discord'), node(root, 'id', 'side')
    assert b.tag == 'button' and b.parent is side and all(shown_in(b, s) for s in STATES)
    buttons = [n for n in side.children if n.tag == 'button']
    assert 'data-analog' in buttons[buttons.index(b) - 1].attrs                    # right under the analog one
    assert b.text() == 'Discord' and 'analogbtn' not in b.cls()                    # no NEW badge, no frame
    assert any(n.tag == 'use' and n.attrs.get('href') == 'icons.svg#discord' for n in b.iter())
    assert b.attrs['aria-label'].startswith('Discord') and b.attrs['data-i18n-aria-label'] == 'shell.discord_aria'
    src = scripts(SHELL)
    assert '#side > [data-discord]' in src                                         # the narrow window's copy
    assert "const db = e.target.closest('[data-discord]');" in src


def test_the_join_block_has_the_button_and_one_sentence():
    root = parse(PAGE)
    b = node(root, 'data-link', 'discord')
    assert b.text() == 'Discord'
    assert node(root, 'data-i18n', 'community.discord_line').text() == 'Ask, show your flight, meet the other pilots.'
    page = PAGE.read_text(encoding='utf-8')
    assert page.index('id="c-join"') < page.index('data-link="discord"') < page.index('id="c-src"')


def test_the_wall_says_it_is_alphabetical_and_the_ranking_of_github_is_next_to_it():
    page = PAGE.read_text(encoding='utf-8')
    wall = page[page.index('community.everyone_who_helped'):page.index('id="c-all"')]
    assert 'community.everyone_order' in wall and 'data-link="contributors"' in wall
    en = json.loads((ROOT / 'gui/ui/i18n/en.json').read_text(encoding='utf-8'))
    assert en['community.everyone_order'] == 'In alphabetical order. GitHub shows how much each of us did.'


@pytest.mark.parametrize('lang', LANGS)
def test_discord_is_not_translated_and_every_language_has_the_lines(lang):
    table = json.loads((ROOT / 'gui/ui/i18n' / (lang + '.json')).read_text(encoding='utf-8'))
    assert table['shell.discord_aria'].startswith('Discord')
    assert 'GitHub' in table['community.everyone_order'] and table['community.discord_line'].strip()


def test_the_invite_opens_through_the_same_door_as_the_other_links_and_no_other_invite_does(tmp_path):
    opened = []
    api = community.CommunityApi(None, None, cache_dir=tmp_path, opener=lambda u: opened.append(u) or True)
    url = api.build_with_us('')['discord']
    assert url == community.LINKS['discord'] == community.DISCORD
    assert api.open(url)['ok'] and opened == [url]                                 # unchanged: no UTM on other hosts
    for foreign in ('https://discord.gg/', 'https://discord.gg/elsewhere', url + '/', url + '?x=1', url.upper(),
                    'http' + url[5:], url.replace('discord.gg', 'discord.gg.evil.example')):
        assert api.open(foreign)['ok'] is False, foreign
    shown = api._show(None, 'snapshot')                                            # the board rebuilds the allowed set
    assert shown['links']['discord'] == url and api.open(url)['ok'] and opened == [url, url]


# ---- the Mac app (it compiles only in CI) ------------------------------------------------------------------------------

def mac(name):
    return (ROOT / 'mac-app/app/Sources/GogglesLink' / name).read_text(encoding='utf-8')


def test_the_mac_window_has_the_chip_the_door_and_both_menus():
    bar = mac('CommunityBar.swift')
    assert 'Link(destination: ProjectLink.discord.url)' in bar and '"bubble.left.and.bubble.right.fill"' in bar
    assert 'link: .discord' in mac('PeopleSheet.swift')
    for menu in ('MenuBarView.swift', 'MainView.swift'):
        assert 'destination: ProjectLink.discord.url' in mac(menu), menu


def test_the_mac_people_sheet_says_alphabetical_and_links_githubs_ranking():
    sheet = mac('PeopleSheet.swift')
    assert 'In alphabetical order, not a ranking.' in sheet and 'ProjectLink.ranking.url' in sheet
    assert sheet.index('In alphabetical order') < sheet.index('ScrollView {')
    assert sheet.index('MacAppAuthor.name') < sheet.index('community.author.name') < sheet.index('peopleBesideMacAuthor')


def test_the_mac_people_sheet_with_its_fifth_door_is_never_higher_than_the_screen():
    sheet = mac('PeopleSheet.swift')                               # measured in Swift: thePeopleFitASmallScreen
    assert 'screen.visibleFrame.height' in sheet and '.frame(width: Self.size.width, height: height)' in sheet
