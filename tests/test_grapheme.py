"""Tests for grapheme cluster segmentation."""

# std imports
import os
import re

# 3rd party
import pytest

# local
from wcwidth import list_versions, iter_graphemes, iter_graphemes_reverse, grapheme_boundary_before
from wcwidth.grapheme import GCB, _grapheme_cluster_break

try:
    chr(0x2fffe)
    NARROW_ONLY = False
except ValueError:
    NARROW_ONLY = True


def parse_grapheme_break_test_line(line):
    """Parse a line from GraphemeBreakTest.txt."""
    data, _, _ = line.partition('#')
    data = data.strip()
    if not data:
        return None, None

    parts = []
    current_cluster = []

    for token in data.split():
        if token == '÷':
            if current_cluster:
                parts.append(current_cluster)
                current_cluster = []
        elif token == '×':
            pass
        else:
            try:
                current_cluster.append(int(token, 16))
            except ValueError:
                continue

    if current_cluster:
        parts.append(current_cluster)

    all_codepoints = []
    expected_clusters = []
    for cluster in parts:
        cluster_str = ''.join(chr(cp) for cp in cluster)
        expected_clusters.append(cluster_str)
        all_codepoints.extend(cluster)

    if not all_codepoints:
        return None, None

    input_str = ''.join(chr(cp) for cp in all_codepoints)
    return input_str, expected_clusters


def read_grapheme_break_test_version():
    """Return the Unicode version named by the GraphemeBreakTest.txt header."""
    test_file = os.path.join(os.path.dirname(__file__), 'GraphemeBreakTest.txt')
    with open(test_file, encoding='utf-8') as f:
        header = f.readline()
    # '# GraphemeBreakTest-18.0.0.txt' -> '18.0.0'
    match = re.match(r'#\s*GraphemeBreakTest-(\d+\.\d+\.\d+)\.txt', header)
    assert match is not None, (
        f"Cannot determine Unicode version from {test_file!r}, "
        f"first line is {header.strip()!r}")
    return match.group(1)


def read_grapheme_break_test():
    """Read and parse GraphemeBreakTest.txt."""
    test_file = os.path.join(os.path.dirname(__file__), 'GraphemeBreakTest.txt')
    if not os.path.exists(test_file):
        return []

    test_cases = []
    with open(test_file, encoding='utf-8') as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            input_str, expected = parse_grapheme_break_test_line(line)
            if input_str is not None:
                test_cases.append(pytest.param(input_str, expected, id=f"line{line_num}"))

    return test_cases


@pytest.mark.parametrize(("input_str", "expected"), [
    ('', []),
    ('a', ['a']),
    ('abc', ['a', 'b', 'c']),
    ('cafe\u0301', ['c', 'a', 'f', 'e\u0301']),
    ('\u00ad\u0301', ['\u00ad', '\u0301']),
    ('\u00ad\u200d', ['\u00ad', '\u200d']),
    ('\r\n', ['\r\n']),
    ('ok\r\nok', ['o', 'k', '\r\n', 'o', 'k']),
    ('\r', ['\r']),
    ('ok\rok', ['o', 'k', '\r', 'o', 'k']),
    ('\n', ['\n']),
    ('ok\nok', ['o', 'k', '\n', 'o', 'k']),
    ('\r\r', ['\r', '\r']),
    ('ok\r\rok', ['o', 'k', '\r', '\r', 'o', 'k']),
])
def test_core_grapheme(input_str, expected):
    """Basic grapheme cluster segmentation."""
    assert list(iter_graphemes(input_str)) == expected


@pytest.mark.parametrize("ucs", [-1, 0x110000])
def test_grapheme_cluster_break_out_of_range(ucs):
    """Codepoints outside the paged class table return GCB.OTHER."""
    assert _grapheme_cluster_break(ucs) is GCB.OTHER


@pytest.mark.parametrize(("ucs", "expected"), [
    (0x000D, GCB.CR),
    (0x000A, GCB.LF),
    (0x0000, GCB.CONTROL),
    (0x007F, GCB.CONTROL),
    (0x00AD, GCB.CONTROL),   # SOFT HYPHEN
    (0x200D, GCB.ZWJ),
    (0x0301, GCB.EXTEND),
    (0x0903, GCB.SPACING_MARK),
    (0x0600, GCB.PREPEND),
    (0x1100, GCB.L),
    (0x1160, GCB.V),
    (0x11A8, GCB.T),
    (0xAC00, GCB.LV),
    (0xAC01, GCB.LVT),
    (0x1F1E6, GCB.REGIONAL_INDICATOR),
    (0x0041, GCB.OTHER),     # 'A'
])
def test_grapheme_cluster_break_classification(ucs, expected):
    """The break class lookup returns the UAX #29 value for representative codepoints."""
    assert _grapheme_cluster_break(ucs) is expected


@pytest.mark.skipif(NARROW_ONLY, reason="requires wide Unicode")
@pytest.mark.parametrize("ucs", [0xE1000, 0xF0000, 0x100000])
def test_iter_graphemes_above_class_table_max(ucs):
    """Codepoints above the grapheme class table maximum are their own clusters."""
    text = 'a' + chr(ucs) + 'b'
    assert list(iter_graphemes(text)) == ['a', chr(ucs), 'b']


@pytest.mark.skipif(NARROW_ONLY, reason="requires wide Unicode")
@pytest.mark.parametrize("ucs", [0xE1000, 0xF0000, 0x100000])
def test_grapheme_backward_scan_above_class_table_max(ucs):
    """The backward scan treats a codepoint above the class table maximum as its own cluster."""
    text = 'a' + chr(ucs) + 'b'
    assert grapheme_boundary_before(text, 2) == 1
    assert list(iter_graphemes_reverse(text)) == ['b', chr(ucs), 'a']


@pytest.mark.parametrize(("input_str", "start", "end", "expected"), [
    ('abcdef', 2, None, ['c', 'd', 'e', 'f']),
    ('abcdef', 0, 4, ['a', 'b', 'c', 'd']),
    ('abcdef', 1, 4, ['b', 'c', 'd']),
    ('abc', 10, None, []),
    ('abc', 0, 10, ['a', 'b', 'c']),
    ('abcdef', -3, None, ['a', 'b', 'c', 'd', 'e', 'f']),
    ('-\u094d\u0300\u0915\u00a4', 2, 5, ['\u0300', '\u0915', '\u00a4']),
    ('a' * 200, 100, 200, ['a'] * 100),
])
def test_iter_graphemes_slice(input_str, start, end, expected):
    """Grapheme iteration with start/end parameters."""
    assert list(iter_graphemes(input_str, start=start, end=end)) == expected


HANGUL_LV = '\u1100\u1161'
HANGUL_LVT = '\uAC00\u11A8'
FLAG_US = '\U0001F1FA\U0001F1F8'
FLAG_AU = '\U0001F1E6\U0001F1FA'
RI_A = '\U0001F1E6'
FAMILY = '\U0001F468\u200D\U0001F469\u200D\U0001F467'
WAVE_SKIN = '\U0001F44B\U0001F3FB'
HEART_EMOJI = '\u2764\uFE0F'


@pytest.mark.skipif(NARROW_ONLY, reason="requires wide Unicode")
@pytest.mark.parametrize(("input_str", "expected"), [
    (HANGUL_LV, [HANGUL_LV]),
    ('ok' + HANGUL_LV + 'ok', ['o', 'k', HANGUL_LV, 'o', 'k']),
    (HANGUL_LVT, [HANGUL_LVT]),
    ('ok' + HANGUL_LVT + 'ok', ['o', 'k', HANGUL_LVT, 'o', 'k']),
    (FLAG_US, [FLAG_US]),
    ('ok' + FLAG_US + 'ok', ['o', 'k', FLAG_US, 'o', 'k']),
    (FLAG_US + RI_A, [FLAG_US, RI_A]),
    ('ok' + FLAG_US + RI_A + 'ok', ['o', 'k', FLAG_US, RI_A, 'o', 'k']),
    (FLAG_US + FLAG_AU, [FLAG_US, FLAG_AU]),
    ('ok' + FLAG_US + FLAG_AU + 'ok', ['o', 'k', FLAG_US, FLAG_AU, 'o', 'k']),
    ('\n' + FLAG_US, ['\n', FLAG_US]),
    ('\t' + FLAG_US, ['\t', FLAG_US]),
    ('\r' + FLAG_US, ['\r', FLAG_US]),
    ('\x00' + FLAG_US, ['\x00', FLAG_US]),
    ('\x1b' + FLAG_US, ['\x1b', FLAG_US]),
    ('\n' + FLAG_US + FLAG_AU, ['\n', FLAG_US, FLAG_AU]),
    ('\u0600' + FLAG_US, ['\u0600' + FLAG_US]),
    ('\u0600' + FLAG_US + FLAG_AU, ['\u0600' + FLAG_US, FLAG_AU]),
    (FAMILY, [FAMILY]),
    ('ok' + FAMILY + 'ok', ['o', 'k', FAMILY, 'o', 'k']),
    (WAVE_SKIN, [WAVE_SKIN]),
    ('ok' + WAVE_SKIN + 'ok', ['o', 'k', WAVE_SKIN, 'o', 'k']),
    (HEART_EMOJI, [HEART_EMOJI]),
    ('ok' + HEART_EMOJI + 'ok', ['o', 'k', HEART_EMOJI, 'o', 'k']),
])
def test_wide_unicode_graphemes(input_str, expected):
    """Grapheme segmentation for wide Unicode characters."""
    assert list(iter_graphemes(input_str)) == expected


# Precomposed Hangul syllable GAG (U+AC01) has Grapheme_Cluster_Break=LVT, unlike the
# decomposed HANGUL_LVT above (LV followed by T).
HANGUL_LVT_PRECOMPOSED = '\uAC01'

# HANGUL JONGSEONG KIYEOK, Grapheme_Cluster_Break=T
HANGUL_T = '\u11A8'


@pytest.mark.parametrize(("input_str", "expected"), [
    (HANGUL_LVT_PRECOMPOSED, [HANGUL_LVT_PRECOMPOSED]),
    ('ok' + HANGUL_LVT_PRECOMPOSED + 'ok',
     ['o', 'k', HANGUL_LVT_PRECOMPOSED, 'o', 'k']),
    # GB8: LVT x T
    (HANGUL_LVT_PRECOMPOSED + HANGUL_T, [HANGUL_LVT_PRECOMPOSED + HANGUL_T]),
    # GB8: T x T
    (HANGUL_LVT_PRECOMPOSED + HANGUL_T * 2, [HANGUL_LVT_PRECOMPOSED + HANGUL_T * 2]),
    # GB5/GB4: LVT is broken from surrounding control characters
    (HANGUL_LVT_PRECOMPOSED + '\n', [HANGUL_LVT_PRECOMPOSED, '\n']),
])
def test_precomposed_hangul_graphemes(input_str, expected):
    """GB8 joins T to a precomposed LVT syllable."""
    assert list(iter_graphemes(input_str)) == expected


@pytest.mark.skipif(NARROW_ONLY, reason="requires wide Unicode")
@pytest.mark.parametrize(("input_str", "expected"), [
    # GB11: ExtPict ZWJ x ExtPict, no Extend between
    ('\U0001F600\u200D\U0001F600', ['\U0001F600\u200D\U0001F600']),
    # GB11: ExtPict Extend* ZWJ x ExtPict, lookback skips the Extend
    ('\U0001F600\u0301\u200D\U0001F600', ['\U0001F600\u0301\u200D\U0001F600']),
    ('\U0001F600\u0301\u0300\u200D\U0001F600',
     ['\U0001F600\u0301\u0300\u200D\U0001F600']),
    # not GB11: lookback halts on a non-Extend, non-ExtPict codepoint
    ('a\u200D\U0001F600', ['a\u200D', '\U0001F600']),
    ('ok\u200D\U0001F600ok', ['o', 'k\u200D', '\U0001F600', 'o', 'k']),
    # not GB11: lookback runs off the start of the string
    ('\u200D\U0001F600', ['\u200D', '\U0001F600']),
    ('\u0301\u200D\U0001F600', ['\u0301\u200D', '\U0001F600']),
])
def test_gb11_emoji_zwj_lookback(input_str, expected):
    """GB11 joins emoji across ZWJ only when the lookback reaches an Extended_Pictographic."""
    assert list(iter_graphemes(input_str)) == expected


@pytest.mark.skipif(NARROW_ONLY, reason="requires wide Unicode")
@pytest.mark.parametrize(("input_str", "expected"), [
    ('\u094D\u0915', ['\u094D\u0915']),
    # GB9c: the linker lookback skips intervening InCB=Extend codepoints
    ('\u094D\u0300\u0915', ['\u094D\u0300\u0915']),
    ('ok\u094D\u0300\u0915ok', ['o', 'k\u094D\u0300\u0915', 'o', 'k']),
    ('\u1CF5\u0915', ['\u1CF5\u0915']),
    ('ok\u1CF5\u0915ok', ['o', 'k', '\u1CF5\u0915', 'o', 'k']),
    ('a\u094D\u0924', ['a\u094D\u0924']),
    ('\u1B05\u1B44\u1B33', ['\u1B05\u1B44\u1B33']),
    ('ok\u1B05\u1B44\u1B33ok', ['o', 'k', '\u1B05\u1B44\u1B33', 'o', 'k']),
    ('\U00011A3A\U00011A0B', ['\U00011A3A\U00011A0B']),
    ('ok\U00011A3A\U00011A0Bok', ['o', 'k', '\U00011A3A\U00011A0B', 'o', 'k']),
])
def test_indic_conjunct_graphemes(input_str, expected):
    """GB9c joins a linker to the following consonant without a preceding consonant."""
    assert list(iter_graphemes(input_str)) == expected


@pytest.mark.skipif(not os.path.exists(os.path.join(os.path.dirname(__file__), 'GraphemeBreakTest.txt')),
                    reason="GraphemeBreakTest.txt is missing; run bin/update-tables.py")
def test_grapheme_break_test_fixture_version():
    """GraphemeBreakTest.txt must match the Unicode version of our tables."""
    fixture_version = read_grapheme_break_test_version()
    table_version = list_versions()[-1]
    assert fixture_version == table_version, (
        f"tests/GraphemeBreakTest.txt is Unicode {fixture_version} but the "
        f"shipped tables are Unicode {table_version}. Re-run "
        f"bin/update-tables.py so both sides agree; otherwise the failures "
        f"below are version skew, not bugs.")


@pytest.mark.skipif(NARROW_ONLY, reason="requires wide Unicode")
@pytest.mark.skipif(not os.path.exists(os.path.join(os.path.dirname(__file__), 'GraphemeBreakTest.txt')),
                    reason="GraphemeBreakTest.txt is missing; run bin/update-tables.py")
@pytest.mark.parametrize(("input_str", "expected"), read_grapheme_break_test())
def test_unicode_grapheme_break_test(input_str, expected):
    """Validate against official Unicode GraphemeBreakTest.txt."""
    assert list(iter_graphemes(input_str)) == expected


# Prepend: Arabic Number Sign
PREPEND_CHAR = '\u0600'
LONG_CLUSTER = 'a' + '\u0301' * 50
WINDOW_CLUSTER = 'a' + '\u0301' * 100
# Multiple combining marks: e + acute + grave
MULTI_COMBINE = 'e\u0301\u0300'


# grapheme_boundary_before(text, pos) returns start of grapheme cluster before pos.
# (text, pos, expected): pos=search from here, expected=where cluster starts
@pytest.mark.parametrize(("text", "pos", "expected"), [
    # 'abc': 0=a, 1=b, 2=c
    ('abc', 3, 2),  # from end -> 'c' at 2
    ('abc', 2, 1),  # from 'c' -> 'b' at 1
    ('abc', 1, 0),  # from 'b' -> 'a' at 0
    # 'a\r\nb': CRLF is one cluster (GB3)
    ('a\r\nb', 3, 1),  # from 'b' -> '\r\n' at 1
    # 'café': e + combining acute is one cluster (GB9)
    ('cafe\u0301', 5, 3),  # from end -> 'é' at 3
    ('cafe\u0301', 4, 3),  # from acute -> still 'é' at 3
    # Multiple combining marks: e + acute + grave (GB9)
    ('a' + MULTI_COMBINE + 'b', 4, 1),  # from 'b' -> e+marks at 1
    # Prepend + char is one cluster (GB9b)
    (PREPEND_CHAR + 'a', 2, 0),  # whole cluster
    # Prepend + Control: control breaks (GB4)
    (PREPEND_CHAR + '\n', 2, 1),  # '\n' separate at 1
    # C1 control (NEL, 0x85) stops backward scan in _find_cluster_start (GB4)
    ('X\x85\u0301', 3, 2),
    ('a\n\u0301', 3, 2),
    (LONG_CLUSTER, len(LONG_CLUSTER), 0),
    ('ab' + LONG_CLUSTER, 2 + len(LONG_CLUSTER), 2),
])
def test_grapheme_boundary_before_basic(text, pos, expected):
    """Basic grapheme_boundary_before tests."""
    assert grapheme_boundary_before(text, pos) == expected


@pytest.mark.skipif(NARROW_ONLY, reason="requires wide Unicode")
@pytest.mark.parametrize(("text", "pos", "expected"), [
    # 'Hi 👋🏻!': 0=H,1=i,2=space,3=wave,4=skin,5=!; wave+skin is one cluster
    ('Hi \U0001F44B\U0001F3FB!', 6, 5),  # from end -> '!' at 5
    ('Hi \U0001F44B\U0001F3FB!', 5, 3),  # from '!' -> wave+skin at 3
    ('Hi \U0001F44B\U0001F3FB!', 3, 2),  # from wave -> space at 2
    # 'a🇺🇸b': 0=a,1-2=flag,3=b; flag is one cluster (GB12/13)
    ('a' + FLAG_US + 'b', 4, 3),  # from end -> 'b' at 3
    ('a' + FLAG_US + 'b', 3, 1),  # from 'b' -> flag at 1
    # Three RIs (🇺🇸🇦): flag + solo RI
    (FLAG_US + RI_A, 3, 2),  # from end -> solo RI at 2
    (FLAG_US + RI_A, 2, 0),  # from solo -> flag at 0
    # 'a👨‍👩‍👧b': 0=a,1-5=family,6=b; ZWJ sequence is one cluster (GB11)
    ('a' + FAMILY + 'b', 7, 6),  # from end -> 'b' at 6
    ('a' + FAMILY + 'b', 6, 1),  # from 'b' -> family at 1
])
def test_grapheme_boundary_before_unicode(text, pos, expected):
    """grapheme_boundary_before with emoji and wide Unicode."""
    assert grapheme_boundary_before(text, pos) == expected


@pytest.mark.parametrize(("input_str", "expected"), [
    ('', []),
    ('abc', ['c', 'b', 'a']),
    # café with combining mark mixed with CRLF
    ('cafe\u0301\r\nok', ['k', 'o', '\r\n', 'e\u0301', 'f', 'a', 'c']),
    (LONG_CLUSTER, [LONG_CLUSTER]),
])
def test_iter_graphemes_reverse_basic(input_str, expected):
    """Basic iter_graphemes_reverse tests."""
    assert list(iter_graphemes_reverse(input_str)) == expected


@pytest.mark.skipif(NARROW_ONLY, reason="requires wide Unicode")
@pytest.mark.parametrize(("input_str", "expected"), [
    # Multiple emoji types in one string
    ('cafe\u0301 ' + WAVE_SKIN + ' ' + FLAG_US + '!',
     ['!', FLAG_US, ' ', WAVE_SKIN, ' ', 'e\u0301', 'f', 'a', 'c']),
    # Two families
    (FAMILY + FAMILY, [FAMILY, FAMILY]),
    # Flag + solo RI + text
    ('Hi' + FLAG_US + RI_A + '!', ['!', RI_A, FLAG_US, 'i', 'H']),
])
def test_iter_graphemes_reverse_unicode(input_str, expected):
    """iter_graphemes_reverse with wide Unicode."""
    assert list(iter_graphemes_reverse(input_str)) == expected


@pytest.mark.skipif(NARROW_ONLY, reason="requires wide Unicode")
@pytest.mark.skipif(not os.path.exists(os.path.join(os.path.dirname(__file__), 'GraphemeBreakTest.txt')),
                    reason="GraphemeBreakTest.txt is missing; run bin/update-tables.py")
@pytest.mark.parametrize(("input_str", "expected"), read_grapheme_break_test())
def test_grapheme_roundtrip_consistency(input_str, expected):
    """Forward and reverse iteration produce identical boundaries."""
    forward = list(iter_graphemes(input_str))
    reverse = list(iter_graphemes_reverse(input_str))[::-1]
    assert forward == reverse


@pytest.mark.parametrize(("text", "pos", "expected"), [
    ('abc', 0, 0),
    ('abc', 100, 2),
    ('', 0, 0),
    ('', 1, 0),
    ('\u00ad\u0301', 2, 1),
])
def test_grapheme_boundary_before_edge_cases(text, pos, expected):
    """Edge cases for grapheme_boundary_before."""
    assert grapheme_boundary_before(text, pos) == expected


@pytest.mark.parametrize(("input_str", "start", "end", "expected"), [
    ('abcdef', 2, 5, ['e', 'd', 'c']),
    ('abc', 0, 100, ['c', 'b', 'a']),
    ('abc', 5, None, []),
    ('abc', 2, 2, []),
    (PREPEND_CHAR + 'a', 1, None, []),
    (PREPEND_CHAR + 'a', 0, None, [PREPEND_CHAR + 'a']),
    ('abc', -5, None, ['c', 'b', 'a']),
    ('\u00ad\u0301', 0, None, ['\u0301', '\u00ad']),
    (LONG_CLUSTER, 0, None, [LONG_CLUSTER]),
])
def test_iter_graphemes_reverse_edge_cases(input_str, start, end, expected):
    """Edge cases for iter_graphemes_reverse."""
    assert list(iter_graphemes_reverse(input_str, start=start, end=end)) == expected


def test_iter_graphemes_reverse_non_str():
    """iter_graphemes_reverse raises TypeError like the Python implementation."""
    with pytest.raises(TypeError):
        list(iter_graphemes_reverse(5))


@pytest.mark.parametrize(("input_str", "start", "expected"), [
    (WINDOW_CLUSTER, 0, [WINDOW_CLUSTER]),
    ('ab' + WINDOW_CLUSTER, 2, [WINDOW_CLUSTER]),
])
def test_iter_graphemes_window_extension(input_str, start, expected):
    """A cluster longer than the iterator's copy window stays whole."""
    assert list(iter_graphemes(input_str, start=start)) == expected


@pytest.mark.parametrize('cluster', [
    '\u0600a\u0301',
    '\u0600\u0600a\u0301',
    '\u0600a\u0301\u0308',
    '\u0600中\u0301',
    '\u0600\U00100000\u0301',
])
def test_reverse_prepend_with_extenders(cluster):
    """Keep prepends with base characters and trailing extenders."""
    text = 'x' + cluster
    assert list(iter_graphemes_reverse(text)) == [cluster, 'x']
    assert grapheme_boundary_before(text, len(text)) == 1


def test_reverse_prepend_before_delete_control():
    """The DELETE control must break even after a prepend character."""
    text = '\u0600\x7f'
    assert list(iter_graphemes_reverse(text)) == ['\x7f', '\u0600']
    assert grapheme_boundary_before(text, 2) == 1
