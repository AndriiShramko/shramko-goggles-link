"""Merge check 1314 (train-171, F1): a locale file never holds the same key twice. json.loads keeps the last value, so
an earlier duplicate is dead text that a later edit can silently diverge from (fr.json at 8b871fd: 10 duplicated
community.* keys, community.tier_area_lead with two different values)."""
import json
from collections import Counter
from pathlib import Path

import pytest

I18N = Path(__file__).resolve().parent.parent / 'gui' / 'ui' / 'i18n'


@pytest.mark.parametrize('path', sorted(I18N.glob('*.json')), ids=lambda p: p.stem)
def test_locale_has_no_duplicate_keys(path):
    dups = []

    def hook(pairs):
        dups.extend(k for k, n in Counter(k for k, _ in pairs).items() if n > 1)
        return dict(pairs)
    json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=hook)
    assert not dups, '%s: duplicate keys %s' % (path.name, sorted(dups))


def test_fr_area_lead_is_the_lead_of_a_part_of_the_project():
    fr = json.loads((I18N / 'fr.json').read_text(encoding='utf-8'))
    assert fr['community.tier_area_lead'] == 'Responsable de domaine'
