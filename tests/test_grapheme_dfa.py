"""Tests for the generated grapheme boundary automaton."""

# std imports
import os
import random

# 3rd party
import pytest

# local
from wcwidth import table_grapheme_dfa as dfa
from wcwidth.grapheme import iter_graphemes, _grapheme_cluster_break
# local
from .test_grapheme import read_grapheme_break_test


def _segments(text):
    state = dfa.GRAPHEME_DFA_START
    cluster_start = 0
    result = []
    for index, char in enumerate(text):
        ucs = ord(char)
        if ucs < dfa.GRAPHEME_CLASS_MIN or ucs > dfa.GRAPHEME_CLASS_MAX:
            cls = 0
        else:
            offset = ucs - dfa.GRAPHEME_CLASS_MIN
            cls = dfa.GRAPHEME_CLASS_PAGES[
                (dfa.GRAPHEME_CLASS_INDEX[offset >> dfa.GRAPHEME_CLASS_SHIFT]
                 << dfa.GRAPHEME_CLASS_SHIFT)
                + (offset & dfa.GRAPHEME_CLASS_MASK)
            ]
        value = dfa.GRAPHEME_DFA_TRANSITIONS[cls * dfa.GRAPHEME_DFA_NSTATES + state]
        state = value & dfa.GRAPHEME_DFA_STATE_MASK
        if value & dfa.GRAPHEME_DFA_BREAK_BIT:
            result.append(text[cluster_start:index])
            cluster_start = index
    if text:
        result.append(text[cluster_start:])
    return result


@pytest.mark.parametrize(("input_str", "expected"), read_grapheme_break_test())
def test_dfa_grapheme_break_test(input_str, expected):
    assert _segments(input_str) == expected


def test_dfa_class_table_matches_gcb():
    for ucs in range(0x110000):
        if ucs < dfa.GRAPHEME_CLASS_MIN or ucs > dfa.GRAPHEME_CLASS_MAX:
            cls = 0
        else:
            offset = ucs - dfa.GRAPHEME_CLASS_MIN
            cls = dfa.GRAPHEME_CLASS_PAGES[
                (dfa.GRAPHEME_CLASS_INDEX[offset >> dfa.GRAPHEME_CLASS_SHIFT]
                 << dfa.GRAPHEME_CLASS_SHIFT)
                + (offset & dfa.GRAPHEME_CLASS_MASK)
            ]
        assert dfa.GRAPHEME_DFA_CLASS_GCB[cls] == int(_grapheme_cluster_break(ucs))


def test_dfa_transition_table_shape():
    assert len(dfa.GRAPHEME_DFA_TRANSITIONS) == (
        len(dfa.GRAPHEME_DFA_CLASS_GCB) * dfa.GRAPHEME_DFA_NSTATES
    )
    for value in dfa.GRAPHEME_DFA_TRANSITIONS:
        assert (value & dfa.GRAPHEME_DFA_STATE_MASK) < dfa.GRAPHEME_DFA_NSTATES


def test_dfa_ascii_class_table():
    assert len(dfa.GRAPHEME_CLASS_ASCII) == 0x80
    for ucs in range(0x80):
        offset = ucs - dfa.GRAPHEME_CLASS_MIN
        cls = dfa.GRAPHEME_CLASS_PAGES[
            (dfa.GRAPHEME_CLASS_INDEX[offset >> dfa.GRAPHEME_CLASS_SHIFT]
             << dfa.GRAPHEME_CLASS_SHIFT)
            + (offset & dfa.GRAPHEME_CLASS_MASK)
        ]
        assert dfa.GRAPHEME_CLASS_ASCII[ucs] == cls


def test_dfa_matches_iter_graphemes():
    alphabet = [
        '\r', '\n', '\x01', '\u0301', '\u200d', '\U0001f1fa', '\u0600',
        '\u0903', '\u1100', '\u1161', '\u11a8', '\uac00', '\uac01', '\u0915',
        '\u094d', '\u093c', '\U0001f468', '\U0001f3fb', ' ', '-', '\U0001f600',
        '\u2764', '\ufe0f',
    ]
    rng = random.Random(4)
    for _ in range(2000):
        text = ''.join(rng.choice(alphabet) for _ in range(rng.randrange(0, 14)))
        assert _segments(text) == list(iter_graphemes(text))


def test_dfa_matches_iter_graphemes_udhr():
    filename = os.path.join(os.path.dirname(__file__), 'udhr_combined.txt')
    if not os.path.exists(filename):
        pytest.skip('udhr_combined.txt is missing; run bin/update-tables.py')
    with open(filename, encoding='utf-8') as f:
        lines = [line.rstrip() for line in f if line.strip()]
    text = '\n'.join(line for index, line in enumerate(lines) if index % 100 == 0)
    assert _segments(text) == list(iter_graphemes(text))
