"""The files that steer agents (AGENTS.md, AGENT_SETUP.md, CLAUDE.md, llms.txt) lead a person's agent to the own copy first.

Text checks only, beside tests/test_1103_own_copy_docs.py, which holds the guide itself."""
import re

import pytest

from test_1103_own_copy_docs import GUIDE, OURS, STEERING, read, section


def test_agents_md_begins_with_the_question_and_the_own_copy_comes_first():
    text = read('AGENTS.md')
    first = re.search(r'^## (.+)$', text, re.M).group(1)
    assert first == 'First question: repair it for yourself, or send a change?'
    assert text.index(GUIDE) < text.index('#helping-a-first-time-contributor') < text.index('## Helping a first-time')
    assert 'The first does not need the second' in section(text, first)


@pytest.mark.parametrize('name', STEERING)
def test_every_steering_file_leads_to_the_guide_and_names_no_folder_of_our_computer(name):
    text = read(name)
    assert 'your-own-copy.md' in text and not OURS.search(text)


def test_the_set_up_page_has_no_versions_of_its_own_and_no_ndk_step():
    text = read('AGENT_SETUP.md')
    assert 'docs/your-own-copy.md#what-you-need' in text
    assert not re.search(r'pyusb *(?:>=|==) *\d', text)
    prompt = re.search(r'```\n(You are setting up.*?)```', text, re.S).group(1)
    assert 'build.sh' not in prompt and 'fetch_upstreams' not in prompt
