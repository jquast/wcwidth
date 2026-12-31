"""Tests for sequence-aware text wrapping functions."""

# std imports
import sys
import textwrap
import importlib

# 3rd party
import pytest

# local
import wcwidth
from wcwidth.textwrap import SequenceTextWrapper, wrap


@pytest.fixture(autouse=True)
def mock_hyperlink_ids(monkeypatch):
    """Mock secrets.token_hex to return predictable IDs for testing."""
    counter = 0

    def fake_token_hex(n):
        nonlocal counter
        counter += 1
        return f'{counter:0{n * 2}x}'

    monkeypatch.setattr('secrets.token_hex', fake_token_hex)


SGR_RED = '\x1b[31m'
SGR_BOLD = '\x1b[1m'
SGR_RESET = '\x1b[0m'
ATTRS = ('\x1b[31m', '\x1b[34m', '\x1b[4m', '\x1b[7m', '\x1b[41m', '\x1b[37m', '\x1b[107m')

OSC_HYPERLINK = '\x1b]8;;https://example.com\x07link\x1b]8;;\x07'
CSI_CURSOR = '\x1b[5C'
CTRL_BEL = '\x07'

ZWJ = '\u200d'
WOMAN = '\U0001F469'
GIRL = '\U0001F467'
FAMILY_ZWJ = f'{WOMAN}{ZWJ}{WOMAN}{ZWJ}{GIRL}'
SMILEY_VS16 = '\u263a\ufe0f'
ZWJ_FAMILY = '\U0001F469\u200D\U0001F469\u200D\U0001F467\u200D\U0001F466'
CAFE_COMBINING = 'cafe\u0301'
HANGUL_GA = '\u1100\u1161'


def _strip(text):
    return ''.join(seg for seg, is_seq in wcwidth.iter_sequences(text) if not is_seq)


def _adjust_stdlib_result(expected, kwargs):
    """
    Adjust stdlib textwrap result for known bugs in older Python versions.

    CPython #140627: Older versions leave trailing whitespace and preceding all-whitespace lines
    when drop_whitespace=True. Fixed in 3.13.11+, 3.14.2+, and 3.15+. We always strip to normalize
    across versions.
    """
    if not expected:
        return expected
    if kwargs.get('drop_whitespace', True):
        # Strip trailing whitespace from each line (old Python bug)
        expected = [line.rstrip() for line in expected]
        # Remove leading all-whitespace lines (old Python bug)
        if expected and not expected[0].strip():
            expected = expected[1:]
            if expected and kwargs.get('subsequent_indent'):
                expected[0] = expected[0][len(kwargs['subsequent_indent']):]
    return expected


def _colorize(text):
    return ''.join(
        ATTRS[idx % len(ATTRS)] + char + SGR_RESET if char not in ' -\t' else char
        for idx, char in enumerate(text)
    )


@pytest.mark.parametrize('text,w,expected', [
    ('', 10, []),
    ('   ', 10, []),
    ('\u5973', 1, ['\u5973']),
    (ZWJ_FAMILY, 1, [ZWJ_FAMILY]),
    (HANGUL_GA, 1, [HANGUL_GA]),
])
def test_wrap_edge_cases(text, w, expected):
    assert wrap(text, w) == expected


@pytest.mark.parametrize('width', [0, -1])
def test_wrap_bad_width(width):
    with pytest.raises(ValueError):
        wrap('Whatever, it doesn\'t matter.', width)


def test_wrap_initial_indent():
    assert wrap('hello world', 10, initial_indent='> ') == ['> hello', 'world']


def test_wrap_indent_consumes_full_width():
    """When indent width equals self.width, line_width becomes 0."""
    assert wrap('ab cd', width=3, subsequent_indent='   ') == ['ab', '   c', '   d']


@pytest.mark.parametrize('text,w,break_long,expected', [
    ('abcdefghij', 3, True, ['abc', 'def', 'ghi', 'j']),
    ('abcdefghij', 3, False, ['abcdefghij']),
])
def test_wrap_long_words(text, w, break_long, expected):
    assert wrap(text, w, break_long_words=break_long) == expected


@pytest.mark.parametrize('text,w,break_hyphens,propagate,expected', [
    ('a-b-c-d', 3, True, True, ['a-', 'b-', 'c-d']),
    ('a-b-c-d', 3, False, True, ['a-b', '-c-', 'd']),
    ('---', 2, True, True, ['--', '-']),
    ('a---b', 2, True, True, ['a-', '--', 'b']),
    ('a-\x1b[31mb', 2, True, True, ['a-', '\x1b[31mb\x1b[0m']),
    ('a-\x1b[31mb', 2, True, False, ['a-', '\x1b[31mb']),
    ('古古-1abcdef', 3, True, True, ['古', '古-', '1ab', 'cde', 'f']),
    ('古古-1abcdef', 4, True, True, ['古古', '-1ab', 'cdef']),
    ('古古-1abcdef', 5, True, True, ['古古-', '1abcd', 'ef']),
    ('e\u0301e\u0301-1abcdef', 4, True, True, ['e\u0301e\u0301-', '1abc', 'def']),
    ('\U0001f469\U0001f469-1abc', 4, True, True, ['\U0001f469\U0001f469', '-1ab', 'c']),
    ('\x1b[31m漢漢漢-é', 3, True, False, ['\x1b[31m漢', '漢', '漢-', 'é']),
    ('\x1b[31m漢漢漢-é', 3, True, True,
     ['\x1b[31m漢\x1b[0m', '\x1b[31m漢\x1b[0m', '\x1b[31m漢-\x1b[0m', '\x1b[31mé\x1b[0m']),
    ('a-古古古', 6, True, False, ['a-古古', '古']),
    ('a-古古古', 5, True, False, ['a-古', '古古']),
])
def test_wrap_hyphen_long_words(text, w, break_hyphens, propagate, expected):
    assert wrap(text, w, break_on_hyphens=break_hyphens, propagate_sgr=propagate) == expected


# stdlib test_textwrap expectations: hyphen and em-dash splitting matches
# CPython's wordsep rules exactly.
@pytest.mark.parametrize('text,w,break_hyphens,expected', [
    ('yaba daba-doo', 10, True, ['yaba daba-', 'doo']),
    ('yaba daba-doo', 10, False, ['yaba', 'daba-doo']),
    ('You can also do--this or even---this.', 15, True,
     ['You can also do', '--this or even', '---this.']),
    ('You can also do--this or even---this.', 17, True,
     ['You can also do--', 'this or even---', 'this.']),
    ('You can also do--this or even---this.', 29, True,
     ['You can also do--this or even', '---this.']),
    ('You can also do--this or even---this.', 32, True,
     ['You can also do--this or even---', 'this.']),
    ('aa \xe4\xe4-\xe4\xe4', 7, True, ['aa \xe4\xe4-', '\xe4\xe4']),
    ('Die Empf\xe4nger-Auswahl', 13, True, ['Die', 'Empf\xe4nger-', 'Auswahl']),
    ('This is a sentence with non-breaking\u202fspace.', 20, True,
     ['This is a sentence', 'with non-', 'breaking\u202fspace.']),
    ('This is a sentence with non-breaking\u202fspace.', 20, False,
     ['This is a sentence', 'with', 'non-breaking\u202fspace.']),
    ('This is a sentence with non-breaking\xa0space.', 20, True,
     ['This is a sentence', 'with non-', 'breaking\xa0space.']),
    ('This is a sentence with non-breaking\xa0space.', 20, False,
     ['This is a sentence', 'with', 'non-breaking\xa0space.']),
    ('You should use the -n option, or --dry-run in its long form.', 20, True,
     ['You should use the', '-n option, or --dry-', 'run in its long', 'form.']),
    ('You should use the -n option, or --dry-run in its long form.', 21, True,
     ['You should use the -n', 'option, or --dry-run', 'in its long form.']),
    ('You should use the -n option, or --dry-run in its long form.', 39, True,
     ['You should use the -n option, or --dry-', 'run in its long form.']),
    ('You should use the -n option, or --dry-run in its long form.', 42, True,
     ['You should use the -n option, or --dry-run', 'in its long form.']),
])
def test_wrap_hyphen_breaks(text, w, break_hyphens, expected):
    assert wrap(text, w, break_on_hyphens=break_hyphens, line_break='ascii') == expected


@pytest.mark.parametrize('text,w,expected', [
    ("this-is-a-useful-feature-for-reformatting-posts-from-tim-peters'ly", 40,
     ['this-is-a-useful-feature-for-', "reformatting-posts-from-tim-peters'ly"]),
    ("this-is-a-useful-feature-for-reformatting-posts-from-tim-peters'ly", 42,
     ['this-is-a-useful-feature-for-reformatting-', "posts-from-tim-peters'ly"]),
])
def test_wrap_hyphenated_words(text, w, expected):
    assert wrap(text, w) == expected


def test_wrap_hyphen_break_maps_past_sequences():
    """A hyphen break after a leading sequence maps back to the original position."""
    text = f'succinyl-{SGR_RED}6-hydroxy-2,4-cyclohexadiene-1-carboxylate'
    assert wrap(text, 10, propagate_sgr=False) == [
        f'succinyl-{SGR_RED}', '6-hydroxy-', '2,4-cycloh', 'exadiene-', '1-carboxyl', 'ate']


LONG_WORD_TEXT = (
    'We used enyzme 2-succinyl-6-hydroxy-2,4-cyclohexadiene-1-carboxylate'
    ' synthase.\n')
LONG_OPTION_TEXT = '1234567890-1234567890--this_is_a_very_long_option_indeed-good-bye"\n'


# stdlib test_textwrap.LongWordWithHyphensTestCase expectations, including
# its quirk of checking text2 with default options in every method.
@pytest.mark.parametrize('text,w,kwargs,expected', [
    (LONG_WORD_TEXT, 50, {},
     ['We used enyzme 2-succinyl-6-hydroxy-2,4-',
      'cyclohexadiene-1-carboxylate synthase.']),
    (LONG_WORD_TEXT, 50, {'break_on_hyphens': False},
     ['We used enyzme 2-succinyl-6-hydroxy-2,4-cyclohexad',
      'iene-1-carboxylate synthase.']),
    (LONG_WORD_TEXT, 50, {'break_long_words': False},
     ['We used enyzme',
      '2-succinyl-6-hydroxy-2,4-cyclohexadiene-1-carboxylate',
      'synthase.']),
    (LONG_WORD_TEXT, 50, {'break_long_words': False, 'break_on_hyphens': False},
     ['We used enyzme',
      '2-succinyl-6-hydroxy-2,4-cyclohexadiene-1-carboxylate',
      'synthase.']),
    (LONG_WORD_TEXT, 10, {},
     ['We used', 'enyzme 2-', 'succinyl-', '6-hydroxy-', '2,4-',
      'cyclohexad', 'iene-1-', 'carboxylat', 'e', 'synthase.']),
    (LONG_WORD_TEXT, 10, {'break_on_hyphens': False},
     ['We used', 'enyzme 2-s', 'uccinyl-6-', 'hydroxy-2,',
      '4-cyclohex', 'adiene-1-c', 'arboxylate', 'synthase.']),
    (LONG_WORD_TEXT, 10, {'break_long_words': False},
     ['We used', 'enyzme',
      '2-succinyl-6-hydroxy-2,4-cyclohexadiene-1-carboxylate',
      'synthase.']),
    (LONG_WORD_TEXT, 10, {'break_long_words': False, 'break_on_hyphens': False},
     ['We used', 'enyzme',
      '2-succinyl-6-hydroxy-2,4-cyclohexadiene-1-carboxylate',
      'synthase.']),
    (LONG_OPTION_TEXT, 10, {},
     ['1234567890', '-123456789', '0--this_is', '_a_very_lo',
      'ng_option_', 'indeed-', 'good-bye"']),
    (LONG_OPTION_TEXT, 10, {'break_on_hyphens': False},
     ['1234567890', '-123456789', '0--this_is', '_a_very_lo',
      'ng_option_', 'indeed-goo', 'd-bye"']),
    (LONG_OPTION_TEXT, 10, {'break_long_words': False},
     ['1234567890-1234567890', '--',
      'this_is_a_very_long_option_indeed-', 'good-bye"']),
    (LONG_OPTION_TEXT, 10, {'break_long_words': False, 'break_on_hyphens': False},
     ['1234567890-1234567890--this_is_a_very_long_option_indeed-good-bye"']),
])
def test_wrap_long_hyphenated_words(text, w, kwargs, expected):
    assert wrap(text, w, line_break='ascii', **kwargs) == expected


@pytest.mark.parametrize('text,w,expected', [
    ('I say, chaps! Anyone for "tennis?"\nHmmph!', 20,
     ['I say, chaps!', 'Anyone for "tennis?"', 'Hmmph!']),
    ('And she said, "Go to hell!"\nCan you believe that?', 20,
     ['And she said, "Go to', 'hell!"  Can you', 'believe that?']),
])
def test_wrap_fix_sentence_endings(text, w, expected):
    assert wrap(text, w, fix_sentence_endings=True) == expected


@pytest.mark.parametrize('line_break', ['unicode', 'ascii'])
@pytest.mark.parametrize('text,w,expected', [
    (f'{SGR_RED}Failed.{SGR_RESET} Retry.', 15, [f'{SGR_RED}Failed.{SGR_RESET}  Retry.']),
    (f'{SGR_RED}Failed.{SGR_RESET} Retry.', 14, [f'{SGR_RED}Failed.{SGR_RESET}', 'Retry.']),
    (f'{SGR_RED}OK{SGR_RESET}. Continue.', 15, [f'{SGR_RED}OK{SGR_RESET}. Continue.']),
])
def test_wrap_fix_sentence_endings_sequences(text, w, expected, line_break):
    assert wrap(text, w, fix_sentence_endings=True, line_break=line_break) == expected


def test_wrap_fix_sentence_endings_trailing_escape():
    """A reset at the end keeps its style and drops the trailing space."""
    assert wrap(f'A. {SGR_RESET}', 10, fix_sentence_endings=True) == [f'A.{SGR_RESET}']


# Comprehensive stdlib compatibility
TEXTWRAP_KWARGS = [
    {'break_long_words': False, 'drop_whitespace': False},
    {'break_long_words': False, 'drop_whitespace': True},
    {'break_long_words': True, 'drop_whitespace': False},
    {'break_long_words': True, 'drop_whitespace': True},
    {'break_long_words': True, 'drop_whitespace': False, 'subsequent_indent': ' '},
    {'break_long_words': True, 'drop_whitespace': True, 'subsequent_indent': ' '},
    {'break_long_words': True, 'drop_whitespace': True, 'break_on_hyphens': True},
    {'break_long_words': True, 'drop_whitespace': True, 'break_on_hyphens': False},
    {'break_long_words': True, 'drop_whitespace': False,
     'subsequent_indent': '', 'max_lines': 4, 'placeholder': '~'},
    {'break_long_words': True, 'drop_whitespace': True,
     'max_lines': 3, 'placeholder': '...'},
    {'break_long_words': True, 'drop_whitespace': True,
     'max_lines': 1, 'placeholder': '...'},
    {'expand_tabs': False, 'break_long_words': True, 'drop_whitespace': True},
    {'replace_whitespace': False, 'break_long_words': True,
     'drop_whitespace': True},
    {'fix_sentence_endings': True, 'break_long_words': True,
     'drop_whitespace': True},
]


@pytest.mark.parametrize('kwargs', TEXTWRAP_KWARGS)
@pytest.mark.parametrize('width', [3, 8, 20, 33])
def test_wrap_matches_stdlib(kwargs, width):
    pgraph = ' Z! a bc defghij klmnopqrstuvw<<>>xyz012345678900 ' * 2
    pgraph_colored = _colorize(pgraph)
    expected = _adjust_stdlib_result(
        textwrap.wrap(pgraph, width=width, **kwargs), kwargs
    )
    wrapper = SequenceTextWrapper(width=width, **kwargs)
    assert wrapper.wrap(pgraph) == expected
    colored_result = [_strip(line) for line in wrapper.wrap(pgraph_colored)]
    assert colored_result == expected


@pytest.mark.parametrize('kwargs', TEXTWRAP_KWARGS)
@pytest.mark.parametrize('width', [8, 20, 37])
@pytest.mark.parametrize('tabsize', [4, 5, 8])
def test_wrap_tabsize_matches_stdlib(kwargs, width, tabsize):
    tabsize = min(tabsize, width)
    pgraph = ' Z! a bc\t defghij\t kl mnopqrs\ttuvw<<>>xyz012345678900 ' * 2
    expected = _adjust_stdlib_result(
        textwrap.wrap(pgraph, width=width, tabsize=tabsize, **kwargs), kwargs
    )
    wrapper = SequenceTextWrapper(width=width, tabsize=tabsize, **kwargs)
    assert wrapper.wrap(pgraph) == expected


def test_wrap_multiline_matches_stdlib():
    given = '\n' + 32 * 'A' + '\n' + 32 * 'B' + '\n' + 32 * 'C' + '\n\n'
    assert wrap(given, 30) == textwrap.wrap(given, 30)


@pytest.mark.parametrize('text,w,expected', [
    # CJK (2 cells each)
    ('\u4e2d\u6587\u5b57\u7b26', 4, ['\u4e2d\u6587', '\u5b57\u7b26']),
    ('\u4e2d\u6587\u5b57', 5, ['\u4e2d\u6587', '\u5b57']),
    # Combining characters
    (CAFE_COMBINING + '-latte', 4, ['cafe\u0301', '-lat', 'te']),
    # Emoji (ZWJ, VS16)
    (f'{FAMILY_ZWJ} ab', 4, [FAMILY_ZWJ, 'ab']),
    (f'{SMILEY_VS16} ab', 3, [SMILEY_VS16, 'ab']),
    ('\U0001F469\U0001F467\U0001F466', 4, ['\U0001F469\U0001F467', '\U0001F466']),
])
def test_wrap_unicode(benchmark, text, w, expected):
    kwargs = {'break_on_hyphens': False} if '-' in text else {}
    result = benchmark(wrap, text, w, **kwargs)
    assert result == expected


@pytest.mark.parametrize('text,expected', [
    ('foo\u200bbar', ['foo\u200b', 'bar']),
    ('aaa\u3000bbb', ['aaa', 'bbb']),
    ('aaa\u1680bbb', ['aaa', 'bbb']),
    ('aaa\u2000bbb', ['aaa', 'bbb']),
    ('aaa\u200abbb', ['aaa', 'bbb']),
    ('aaa\u2010bbb', ['aaa\u2010', 'bbb']),
])
def test_wrap_uax14_break_opportunities(text, expected):
    assert wrap(text, 4) == expected


@pytest.mark.parametrize('text', [
    'aaa\u00a0bbb',
    'aaa\u202fbbb',
    'aaa\u2007bbb',
    'aaa\u2060bbb',
    'aaa\ufeffbbb',
])
def test_wrap_uax14_no_break(text):
    assert wrap(text, 4, break_long_words=False) == [text]


def test_wrap_soft_hyphen_break_opportunity():
    assert wrap('aaa\u00adbbb', 4) == ['aaa\u00ad', 'bbb']
    assert wrap('aaaaaaaaaa\u00adbbbbbbbbbb', 8, break_on_hyphens=False) == [
        'aaaaaaaa', 'aa\u00adbbbbb', 'bbbbb']


def test_wrap_line_break_ascii_opt_out():
    assert wrap('foo\u200bbar', 4, line_break='ascii') == ['foo\u200bb', 'ar']
    assert wrap('aaa\u3000bbb', 4, line_break='ascii') == ['aaa', '\u3000bb', 'b']


def test_wrap_invalid_line_break():
    with pytest.raises(ValueError, match='invalid line_break'):
        wrap('x', 5, line_break='bogus')


@pytest.mark.parametrize('control_codes', ['parse', 'strict'])
@pytest.mark.parametrize('text,expected', [
    ('a\nb', ['a', 'b']),
    ('a\r\nb', ['a', 'b']),
    ('a\rb', ['a', 'b']),
    ('a\vb', ['a', 'b']),
    ('a\fb', ['a', 'b']),
    ('a\u0085b', ['a', 'b']),
    ('a\n\nb', ['a', 'b']),
    ('a\u2028b', ['a', 'b']),
    ('a\u2029b', ['a', 'b']),
    ('\n', []),
    ('\r\n', []),
    (f'{SGR_RED}a{SGR_RESET}\nb', [f'{SGR_RED}a{SGR_RESET}', 'b']),
    (f'{SGR_RED}a{SGR_RESET}\r\nb', [f'{SGR_RED}a{SGR_RESET}', 'b']),
    (f'a\r{SGR_RESET}\nb', [f'a{SGR_RESET}', 'b']),
    (f'a\n{SGR_RESET}', ['a', SGR_RESET]),
    (f'a{SGR_RED}\nb', [f'a{SGR_RED}{SGR_RESET}', f'{SGR_RED}b{SGR_RESET}']),
    (f'{SGR_RED}\nb', [f'{SGR_RED}{SGR_RESET}', f'{SGR_RED}b{SGR_RESET}']),
    (f'a\n{SGR_RESET}\nb', ['a', SGR_RESET, 'b']),
    (f'{OSC_HYPERLINK}\ny', [OSC_HYPERLINK, 'y']),
])
def test_wrap_mandatory_breaks(text, expected, control_codes):
    assert wrap(text, 10, replace_whitespace=False, control_codes=control_codes) == expected


@pytest.mark.parametrize('text', [
    'a\nb', 'a\rb', 'a\r\nb', 'a\vb', 'a\fb', 'a\u0085b',
])
def test_wrap_ascii_strict_control_codes_raise(text):
    with pytest.raises(ValueError):
        wrap(text, 10, replace_whitespace=False, line_break='ascii', control_codes='strict')


@pytest.mark.parametrize('text', ['a\u2028b', 'a\u2029b'])
def test_wrap_ascii_strict_unicode_separators_do_not_raise(text):
    assert wrap(text, 10, replace_whitespace=False, line_break='ascii',
                control_codes='strict') == [text]


@pytest.mark.parametrize('text,expected', [
    ('a\u0085b', ['a b']),
    ('a\u2028b', ['a b']),
    ('a\u2029b', ['a b']),
])
def test_wrap_unicode_mandatory_breaks_collapse_by_default(text, expected):
    assert wrap(text, 10) == expected


@pytest.mark.parametrize('text,w,expected', [
    # SGR sequences propagated across lines
    (f'{SGR_RED}red{SGR_RESET} blue', 4, [f'{SGR_RED}red{SGR_RESET}', 'blue']),
    # SGR at end of line propagates to next line
    (f'hello{SGR_RED} world', 6, [f'hello{SGR_RED}{SGR_RESET}', f'{SGR_RED}world{SGR_RESET}']),
    # Empty/adjacent sequences - sequences kept (no visible content)
    (f'{SGR_RED}{SGR_RESET}', 10, [f'{SGR_RED}{SGR_RESET}']),
    # Reset clears style, sequences kept with second line
    (f'hello {SGR_RED}{SGR_RESET}world', 6, ['hello', f'{SGR_RED}{SGR_RESET}world']),
    # OSC hyperlinks (with space separator) - not SGR, so preserved as-is
    (f'{OSC_HYPERLINK} text', 5, [OSC_HYPERLINK, 'text']),
    # CSI cursor sequences - not SGR, so preserved as-is
    (f'{CSI_CURSOR}text here', 10, [f'{CSI_CURSOR}text', 'here']),
    # Control characters
    (f'{CTRL_BEL}alert text', 6, [f'{CTRL_BEL}alert', 'text']),
    # Sequences in long word breaking - red starts after 'x', continues across lines
    ('x\x1b[31mabcdefghij\x1b[0m', 3,
     ['x\x1b[31mab\x1b[0m', '\x1b[31mcde\x1b[0m', '\x1b[31mfgh\x1b[0m', '\x1b[31mij\x1b[0m']),
    # Fs sequence (ESC d) - zero-width, stays with preceding text
    ('abc\x1bdefghij', 3, ['abc\x1bd', 'efg', 'hij']),
])
def test_wrap_sequences(benchmark, text, w, expected):
    """Escape sequence preservation (with propagate_sgr=True default)"""
    assert benchmark(wrap, text, w) == expected


@pytest.mark.parametrize('text,w,expected', [
    (f'hello{SGR_RED} world', 6, [f'hello{SGR_RED}', 'world']),
    ('x\x1b[31mabcdefghij\x1b[0m', 3, ['x\x1b[31mab', 'cde', 'fgh', 'ij\x1b[0m']),
]
)
def test_wrap_sequences_no_propagate(text, w, expected):
    result = wrap(text, w, propagate_sgr=False)
    assert result == expected


@pytest.mark.parametrize('text,w,expected', [
    (f'{SGR_RED}\u4e2d\u6587{SGR_RESET} ab', 5, [f'{SGR_RED}\u4e2d\u6587{SGR_RESET}', 'ab']),
    (f'{SGR_RED}{FAMILY_ZWJ}{SGR_RESET} ab', 4, [f'{SGR_RED}{FAMILY_ZWJ}{SGR_RESET}', 'ab']),
    (f'{SGR_BOLD}\u4e2d{SGR_RESET}y z', 4, [f'{SGR_BOLD}\u4e2d{SGR_RESET}y', 'z']),
])
def test_wrap_mixed(benchmark, text, w, expected):
    """Test mixed sequences + unicode."""
    result = benchmark(wrap, text, w)
    assert result == expected


@pytest.mark.parametrize('text,w,tabsize,expected', [
    # CJK (2 cells) + tab: tabsize=4, '\u4e2d' is 2 cols, tab expands to col 4
    ('\u4e2d\ta b', 6, 4, ['\u4e2d   a', 'b']),
    # CJK + tab with tabsize=8: '\u4e2d' is 2 cols, tab expands to col 8
    ('\u4e2d\ta b', 10, 8, ['\u4e2d       a', 'b']),
    # Emoji + tab (emoji width=2): similar column alignment
    (f'{SMILEY_VS16}\ta b', 6, 4, [f'{SMILEY_VS16}  a', 'b']),
    # Multiple CJK + tab: 4 cols, tab to 4 adds 0, but expand_tabs adds min 1
    ('\u4e2d\u6587\ta', 8, 4, ['\u4e2d\u6587  a']),
    # ASCII + tab + CJK: 'a' is 1 col, tab to 4 (3 spaces), CJK is 2 cols
    ('a\t\u4e2d b', 8, 4, ['a   \u4e2d b']),
])
def test_wrap_tabsize_wide_chars(text, w, tabsize, expected):
    """Verify tabsize respects wide character column positions."""
    assert wrap(text, w, tabsize=tabsize) == expected


@pytest.mark.parametrize('line_break', ['ascii', 'unicode'])
def test_wrap_tabs_after_sgr(line_break):
    """Coloring a column does not shift its tab stop."""
    label = f'{SGR_RED}abc{SGR_RESET}'
    assert wrap(f'{label}\tX', width=5, tabsize=4, line_break=line_break) == [f'{label} X']


def test_wrap_tabs_between_sequences():
    """The tab column holds across style changes and resets at a newline."""
    text = f'a{SGR_RED}b\tc{SGR_RESET}\td\n{SGR_RED}e{SGR_RESET}\tf'
    assert wrap(text, width=9, tabsize=4, replace_whitespace=False) == [
        f'a{SGR_RED}b  c{SGR_RESET}   d', f'{SGR_RED}e{SGR_RESET}   f']


@pytest.mark.parametrize('label', ['\u4e2d', 'e\u0301', SMILEY_VS16, FAMILY_ZWJ])
def test_wrap_styled_tabs_match_plain_text(label):
    """Styled tabs expand the same as the plain-text tab expansion."""
    plain = f'{label}\t\tX'
    styled = f'{SGR_RED}{label}{SGR_RESET}\t\tX'
    assert wrap(styled, 40, tabsize=4) == [
        plain.expandtabs(4).replace(label, f'{SGR_RED}{label}{SGR_RESET}')]


def test_wrap_tab_after_hyperlink_counts_bytes():
    """A hyperlink before a tab counts its bytes for the tab column."""
    text = f'{SGR_RED}a{SGR_RESET}{OSC_HYPERLINK}\tX'
    assert wrap(text, 40, tabsize=4) == [f'{SGR_RED}a{SGR_RESET}{OSC_HYPERLINK}    X']


OSC_START_ST = '\x1b]8;;http://example.com\x1b\\'
OSC_END_ST = '\x1b]8;;\x1b\\'
OSC_START_BEL = '\x1b]8;;http://example.com\x07'
OSC_END_BEL = '\x1b]8;;\x07'


@pytest.mark.parametrize('text,w,expected', [
    (   # standard, ST-variant,
        f'{OSC_START_ST}link{OSC_END_ST}more',
        5,
        [f'{OSC_START_ST}link{OSC_END_ST}', 'more'],
    ),
    (   # BEL-variant,
        f'{OSC_START_BEL}link{OSC_END_BEL}more',
        5,
        [f'{OSC_START_BEL}link{OSC_END_BEL}', 'more'],
    ),
    (   # hyperlink breaks after word, 'prefix',
        f'prefix{OSC_START_ST}link{OSC_END_ST}',
        6,
        ['prefix', f'{OSC_START_ST}link{OSC_END_ST}'],
    ),
    (
        f'prefix{OSC_START_BEL}link{OSC_END_BEL}',
        6,
        ['prefix', f'{OSC_START_BEL}link{OSC_END_BEL}'],
    ),
    (   # hyperlink breaks before following, 'suffix',
        f'prefix{OSC_START_ST}link{OSC_END_ST}suffix',
        6,
        ['prefix', f'{OSC_START_ST}link{OSC_END_ST}', 'suffix'],
    ),
    (
        f'prefix{OSC_START_BEL}link{OSC_END_BEL}suffix',
        6,
        ['prefix', f'{OSC_START_BEL}link{OSC_END_BEL}', 'suffix'],
    ),
    (   # hyperlink *surrounded* by SGR attributes
        f'foo {SGR_RED}{OSC_START_ST}link{OSC_END_ST}{SGR_RESET} bar',
        6,
        ['foo', f'{SGR_RED}{OSC_START_ST}link{OSC_END_ST}{SGR_RESET}', 'bar'],
    ),
    (
        f'foo {SGR_RED}{OSC_START_BEL}link{OSC_END_BEL}{SGR_RESET} bar',
        6,
        ['foo', f'{SGR_RED}{OSC_START_BEL}link{OSC_END_BEL}{SGR_RESET}', 'bar'],
    ),
    (   # hyperlink *containing* SGR attributes
        f'foo {OSC_START_ST}{SGR_RED}link{SGR_RESET}{OSC_END_ST} bar',
        6,
        ['foo', f'{OSC_START_ST}{SGR_RED}link{SGR_RESET}{OSC_END_ST}', 'bar'],
    ),
    (
        f'foo {OSC_START_BEL}{SGR_RED}link{SGR_RESET}{OSC_END_BEL} bar',
        6,
        ['foo', f'{OSC_START_BEL}{SGR_RED}link{SGR_RESET}{OSC_END_BEL}', 'bar'],
    ),
    (   # hyperlink with internal space - breaks with id continuation (ST)
        f'Go {OSC_START_ST}Click here{OSC_END_ST} now',
        5,
        [
            'Go',
            '\x1b]8;id=00000001;http://example.com\x1b\\Click\x1b]8;;\x1b\\',
            '\x1b]8;id=00000001;http://example.com\x1b\\here\x1b]8;;\x1b\\',
            'now',
        ],
    ),
    (   # hyperlink with internal space - breaks with id continuation (BEL)
        f'Go {OSC_START_BEL}Click here{OSC_END_BEL} now',
        5,
        [
            'Go',
            '\x1b]8;id=00000001;http://example.com\x07Click\x1b]8;;\x07',
            '\x1b]8;id=00000001;http://example.com\x07here\x1b]8;;\x07',
            'now',
        ],
    ),
    (   # hyperlink with existing id= parameter is preserved
        '\x1b]8;id=my-link;http://example.com\x1b\\Click here\x1b]8;;\x1b\\',
        6,
        [
            '\x1b]8;id=my-link;http://example.com\x1b\\Click\x1b]8;;\x1b\\',
            '\x1b]8;id=my-link;http://example.com\x1b\\here\x1b]8;;\x1b\\',
        ],
    ),
    (   # hyperlink spanning 3+ lines
        f'{OSC_START_ST}one two three{OSC_END_ST}',
        5,
        [
            '\x1b]8;id=00000001;http://example.com\x1b\\one\x1b]8;;\x1b\\',
            '\x1b]8;id=00000001;http://example.com\x1b\\two\x1b]8;;\x1b\\',
            '\x1b]8;id=00000001;http://example.com\x1b\\three\x1b]8;;\x1b\\',
        ],
    ),
    (   # multiple hyperlinks in same text
        f'{OSC_START_ST}ab cd{OSC_END_ST} {OSC_START_BEL}ef gh{OSC_END_BEL}',
        4,
        [
            '\x1b]8;id=00000001;http://example.com\x1b\\ab\x1b]8;;\x1b\\',
            '\x1b]8;id=00000001;http://example.com\x1b\\cd\x1b]8;;\x1b\\',
            '\x1b]8;id=00000002;http://example.com\x07ef\x1b]8;;\x07',
            '\x1b]8;id=00000002;http://example.com\x07gh\x1b]8;;\x07',
        ],
    ),
    (   # only the second link to the same URL wraps
        f'{OSC_START_ST}one{OSC_END_ST} {OSC_START_ST}two three{OSC_END_ST}',
        7,
        [
            f'{OSC_START_ST}one{OSC_END_ST} '
            f'\x1b]8;id=00000001;http://example.com\x1b\\two{OSC_END_ST}',
            f'\x1b]8;id=00000001;http://example.com\x1b\\three{OSC_END_ST}',
        ],
    ),
    (   # a link opened after a preceding link
        '\x1b]8;id=first;https://a\x07aa bb\x1b]8;;\x07 '
        '\x1b]8;id=second;https://b\x07cc dd ee\x1b]8;;\x07',
        5,
        [
            '\x1b]8;id=first;https://a\x07aa bb\x1b]8;;\x07',
            ('\x1b]8;id=first;https://a\x07\x1b]8;;\x07' +
             '\x1b]8;id=second;https://b\x07cc dd\x1b]8;;\x07'),
            '\x1b]8;id=second;https://b\x07ee\x1b]8;;\x07',
        ],
    ),
    (   # long word inside hyperlink forces character-level breaking
        f'{OSC_START_ST}abcdefgh{OSC_END_ST}',
        3,
        [
            '\x1b]8;id=00000001;http://example.com\x1b\\abc\x1b]8;;\x1b\\',
            '\x1b]8;id=00000001;http://example.com\x1b\\def\x1b]8;;\x1b\\',
            '\x1b]8;id=00000001;http://example.com\x1b\\gh\x1b]8;;\x1b\\',
        ],
    ),
    (   # params with other keys but no id - id is prepended, other params preserved
        '\x1b]8;foo=bar;http://example.com\x1b\\Click here\x1b]8;;\x1b\\',
        6,
        [
            '\x1b]8;id=00000001:foo=bar;http://example.com\x1b\\Click\x1b]8;;\x1b\\',
            '\x1b]8;id=00000001:foo=bar;http://example.com\x1b\\here\x1b]8;;\x1b\\',
        ],
    ),
    (   # id not at start of params (junk:id=given) - full params preserved
        '\x1b]8;foo=bar:id=mylink;http://example.com\x1b\\Click here\x1b]8;;\x1b\\',
        6,
        [
            '\x1b]8;foo=bar:id=mylink;http://example.com\x1b\\Click\x1b]8;;\x1b\\',
            '\x1b]8;foo=bar:id=mylink;http://example.com\x1b\\here\x1b]8;;\x1b\\',
        ],
    ),
    (
        '\x1b]8;other_id=label;http://example.com\x1b\\Click here\x1b]8;;\x1b\\',
        6,
        [
            '\x1b]8;id=00000001:other_id=label;http://example.com\x1b\\Click\x1b]8;;\x1b\\',
            '\x1b]8;id=00000001:other_id=label;http://example.com\x1b\\here\x1b]8;;\x1b\\',
        ],
    ),
    (
        '\x1b]8;custom=id=value;http://example.com\x07Click here\x1b]8;;\x07',
        6,
        [
            '\x1b]8;id=00000001:custom=id=value;http://example.com\x07Click\x1b]8;;\x07',
            '\x1b]8;id=00000001:custom=id=value;http://example.com\x07here\x1b]8;;\x07',
        ],
    ),
    (   # wide grapheme after OSC 8 open at width 1 (must not hang)
        '\x1b]8;;u\x07😀',
        1,
        ['\x1b]8;id=00000001;u\x07😀\x1b]8;;\x07'],
    ),
    (   # CJK wide char after OSC 8 open at width 1 (must not hang)
        '\x1b]8;;u\x07あ',
        1,
        ['\x1b]8;id=00000001;u\x07あ\x1b]8;;\x07'],
    ),])
def test_wrap_hyperlink_word_boundary(text, w, expected):
    """OSC hyperlink sequences should act as word boundaries."""
    result = wrap(text, w)
    assert result == expected


@pytest.mark.parametrize('text,kwargs', [
    ('The quick brown fox jumps over the lazy dog',
     {'width': 10, 'max_lines': 3, 'placeholder': '...'}),
    ('1234567890 1234567890 extra',
     {'width': 10, 'max_lines': 2, 'placeholder': '...'}),
    ('1234567890 1234567890',
     {'width': 10, 'max_lines': 1, 'placeholder': '...'}),
    ('short 1234567890 extra',
     {'width': 10, 'max_lines': 2, 'placeholder': '...'}),
    ('hello world',
     {'width': 10, 'max_lines': 5, 'placeholder': '...'}),
    ('hello world foo bar baz',
     {'width': 8, 'max_lines': 2, 'placeholder': ' [...]'}),
    ('a bb ccc',
     {'width': 3, 'max_lines': 2, 'placeholder': '.'}),
    ('a bb ccc dddd',
     {'width': 4, 'max_lines': 3, 'placeholder': '~'}),
    (' a ', {'width': 1, 'max_lines': 2, 'drop_whitespace': False, 'placeholder': '~'}),
    ('hello world', {'width': 20, 'max_lines': 5}),
    ('ab cd', {'width': 5, 'max_lines': 1}),
    ('aaa bbb ccc', {'width': 3, 'max_lines': 2, 'placeholder': '...'}),
    ('hello world foo bar',
     {'width': 10, 'subsequent_indent': '  ', 'max_lines': 2, 'placeholder': '...'}),
    ('hello world foo bar',
     {'width': 10, 'initial_indent': '> ', 'max_lines': 2, 'placeholder': '...'}),
])
def test_wrap_max_lines_matches_stdlib(text, kwargs):
    expected = _adjust_stdlib_result(textwrap.wrap(text, **kwargs), kwargs)
    assert wrap(text, **kwargs) == expected


def test_wrap_placeholder_too_large():
    with pytest.raises(ValueError, match="placeholder too large"):
        wrap('hello', width=3, max_lines=1, placeholder='.....')
    with pytest.raises(ValueError):
        textwrap.wrap('fox', width=1, max_lines=3, placeholder='...')


@pytest.mark.parametrize('text,w,ml,ph,expected', [
    (f'{SGR_RED}hello world foo bar{SGR_RESET}',
     8, 2, '...', [f'{SGR_RED}hello{SGR_RESET}', f'{SGR_RED}world...{SGR_RESET}']),
    (f'{SGR_RED}hello{SGR_RESET} world foo',
     8, 2, '...', [f'{SGR_RED}hello{SGR_RESET}', 'world...']),
    (f'{SGR_RED}hello{SGR_RESET} world',
     6, 1, '.', [f'{SGR_RED}hello{SGR_RESET}.']),
    ('\u4e2d\u6587 \u5b57\u7b26 hello', 5, 1, '~', ['\u4e2d\u6587~']),
    ('\u4e2d\u6587 \u5b57\u7b26 hello world', 5, 2, '~', ['\u4e2d\u6587', '\u5b57\u7b26~']),
    ('\u4e2d\u6587\u5b57\u7b26 hello', 12, 1, '...', ['\u4e2d\u6587\u5b57\u7b26...']),
])
def test_wrap_max_lines_sequences(text, w, ml, ph, expected):
    assert wrap(text, w, max_lines=ml, placeholder=ph) == expected


@pytest.mark.parametrize('drop_whitespace', [True, False])
@pytest.mark.parametrize('breaks', ['\n', '\n\n', '\r\n\u2028'])
def test_wrap_max_lines_ignores_trailing_mandatory_breaks(breaks, drop_whitespace):
    """Trailing mandatory line breaks do not produce a truncation placeholder."""
    opts = {'max_lines': 1, 'replace_whitespace': False, 'drop_whitespace': drop_whitespace}
    assert not wrap(breaks, 15, **opts)
    assert wrap('hello' + breaks, 15, **opts) == ['hello']
    assert wrap('hello' + breaks + 'world', 15, **opts) == ['hello [...]']


def test_wrap_max_lines_trailing_break_ascii_mode():
    """Ascii mode collapses newlines to spaces before wrapping."""
    assert wrap('hello\n\n', 15, max_lines=1, line_break='ascii') == ['hello']
    assert wrap('hello\n\nworld', 15, max_lines=1, line_break='ascii') == ['hello  world']


@pytest.mark.parametrize('breaks', ['\n\n', '\r\n\r\n'])
def test_wrap_max_lines_styled_trailing_breaks(breaks):
    """A styled word before trailing breaks keeps its style and gains no placeholder."""
    word = f'{SGR_RED}ERROR{SGR_RESET}'
    assert wrap(word + breaks, 10, replace_whitespace=False, max_lines=1) == [word]


def test_wrap_max_lines_hyperlink_closed():
    """Truncation inside a hyperlink closes it before the placeholder."""
    text = f'{OSC_START_ST}Click here please{OSC_END_ST}'
    result = wrap(text, 10, max_lines=1, placeholder='...')
    assert len(result) == 1
    assert result[0].endswith(f'{OSC_END_ST}...')
    assert OSC_START_ST in result[0]


def test_wrap_max_lines_hyperlink_close_on_prev_line():
    """Fallback to previous line preserves hyperlink close sequence."""
    text = f'{OSC_START_ST}ab{OSC_END_ST} cccccccccc ddddd'
    result = wrap(text, 10, max_lines=2, placeholder='...')
    assert result == [f'{OSC_START_ST}ab{OSC_END_ST}...']


@pytest.mark.parametrize('text,kwargs', [
    ('hello\tworld', {'width': 20, 'expand_tabs': False, 'replace_whitespace': False}),
    ('hello\tworld foo\tbar baz', {'width': 12, 'expand_tabs': False, 'tabsize': 8}),
    ('hello\nworld', {'width': 20, 'replace_whitespace': False}),
    ('a\t b\n c', {'width': 20, 'replace_whitespace': False}),
    ('Hello world. This is a test.  More text.', {'width': 20, 'fix_sentence_endings': True}),
    ('Dr. Smith went to Washington. He left.', {'width': 20, 'fix_sentence_endings': True}),
])
def test_wrap_stdlib_params(text, kwargs):
    assert wrap(text, line_break='ascii', **kwargs) == textwrap.wrap(text, **kwargs)


def test_wrap_expand_tabs_false_with_sequences():
    text = f'{SGR_RED}a\tb{SGR_RESET}'
    result = wrap(text, 20, expand_tabs=False, replace_whitespace=False)
    assert '\t' in _strip(result[0])


def test_wrap_replace_whitespace_false_newlines_are_mandatory():
    """Newlines are mandatory breaks when replace_whitespace is False."""
    assert wrap('hello\nworld foo\nbar', 10, replace_whitespace=False) == [
        'hello', 'world foo', 'bar']


def test_wrap_bare_esc():
    """Bare ESC not part of a recognized sequence is treated as zero-width."""
    assert wrap('ab\x1bcd ef', 5) == ['ab\x1bcd', 'ef']
    assert wrap('ab\x1b\x00cdef', 3) == ['ab\x1b\x00c', 'def']


def test_wrap_bare_esc_before_wide_char():
    """A bare ESC and the zero-width NUL that follows it precede the wide character."""
    assert wrap('\x1b\x00あ', 1) == ['\x1b\x00', 'あ']


def test_wrap_bare_esc_starts_no_sequence():
    """A bare ESC that starts no sequence is the unit kept when the wide character cannot fit."""
    assert wrap('\x1bあ', 1) == ['\x1b', 'あ']


def test_wrap_embedded_nul():
    """Embedded NUL characters are preserved through wrapping."""
    assert wcwidth.wrap('ab\x00cd ef', 5) == ['ab\x00cd', 'ef']
    assert wcwidth.wrap('a\x00b', 5) == ['a\x00b']
    assert wcwidth.wrap('\x00ab', 5) == ['\x00ab']


def test_wrap_tab_expansion_counts_codepoints():
    """Tab expansion column counts codepoints, not UTF-8 bytes."""
    assert wcwidth.wrap('A\U0001f680\tB', 40) == ['A\U0001f680      B']
    assert wcwidth.wrap('A\u4e2d\tB', 40) == ['A\u4e2d      B']
    assert wcwidth.wrap('\x1b[?25l\tX', 40) == ['\x1b[?25l  X']


def test_wrap_osc_boundaries():
    """OSC sequences (OSC 66, OSC 0, hyperlink open) create word boundaries."""
    assert wcwidth.wrap('abcdefgh\x1b]66;bad\x07X', 8) == ['abcdefgh', '\x1b]66;bad\x07X']
    assert wcwidth.wrap('abcd\x1b]66;w=5;hello\x07efgh', 8) == ['abcd\x1b]66;w=5;hello\x07efgh']
    assert wcwidth.wrap('abcd\x1b]0;title\x07efgh', 8) == ['abcd\x1b]0;title\x07efgh']
    assert wcwidth.wrap('abc\x1b]8;id=x;http://example.com\x1b\\WXYZ\x1b]8;;\x1b\\def', 8) == [
        'abc\x1b]8;id=x;http://example.com\x1b\\WXYZ\x1b]8;;\x1b\\', 'def']


def test_wrap_unterminated_osc():
    """Unterminated OSC consumes only the ESC ] prefix."""
    assert wcwidth.wrap('a\x1b]66;', 30) == ['a\x1b]66;']
    assert wcwidth.wrap('\x1b]66;', 30) == ['\x1b]66;']
    assert wcwidth.wrap('a\x1b]0;title', 30) == ['a\x1b]0;title']


# Tamil, Kannada and Sinhala: wrap() breaks mid-conjunct because it charges one cell per UAX #29
# grapheme cluster while width() joins a virama conjunct into a single 2-cell cluster.  A
# conjunct-aware wrap() gives two full 4-cell lines; we intentionally do not implement it, see the
# note in wrap().
@pytest.mark.parametrize('text', [
    '\u0b95\u0bcd\u0b95\u0bcd\u0b95',  # Tamil, க்க்க
    '\u0c95\u0ccd\u0c95\u0ccd\u0c95',  # Kannada, ಕ್ಕ್ಕ
    '\u0d9a\u0dca\u0d9a\u0dca\u0d9a',  # Sinhala, ක්ක්ක
])
def test_wrap_virama_conjunct_known_limitation(text):
    """Known limitation: wrap() breaks mid-conjunct on Tamil, Kannada and Sinhala text."""
    assert [wcwidth.width(line) for line in wrap(text * 4, width=4)] == [3, 4, 3]


@pytest.mark.parametrize('text', [' hello', '  hello', '    hello'])
def test_wrap_drops_leading_whitespace_only_lines(text):
    """All-whitespace first lines are discarded."""
    assert wrap(text, width=1) == list('hello')
    assert wrap(text, width=1, drop_whitespace=False) == list(text)


@pytest.mark.parametrize('line_break', ['unicode', 'ascii'])
@pytest.mark.parametrize('propagate_sgr,expected', [
    (True, [f'a{SGR_RED}{SGR_RESET}'] + [
        f'{SGR_RED}{part}{SGR_RESET}' for part in ('lo', 'ng', 'wo', 'rd')]),
    (False, [f'a{SGR_RED}', 'lo', 'ng', 'wo', f'rd{SGR_RESET}']),
])
def test_wrap_drops_trailing_space_before_style(line_break, propagate_sgr, expected):
    """A zero-width style prefix must not hide the preceding trailing space."""
    text = f'a {SGR_RED}longword{SGR_RESET}'
    assert wrap(text, 2, line_break=line_break, propagate_sgr=propagate_sgr) == expected


@pytest.mark.parametrize('line_break', ['unicode', 'ascii'])
@pytest.mark.parametrize('propagate_sgr', [True, False])
def test_wrap_keeps_trailing_space_when_requested(line_break, propagate_sgr):
    """Disabling whitespace dropping preserves the space before a style prefix."""
    text = f'a {SGR_RED}longword{SGR_RESET}'
    result = wrap(text, 2, line_break=line_break, propagate_sgr=propagate_sgr,
                  drop_whitespace=False)
    assert [_strip(line) for line in result] == ['a ', 'lo', 'ng', 'wo', 'rd']


@pytest.mark.parametrize('propagate_sgr,expected', [
    (True, f'{SGR_RED}{SGR_RESET}'),
    (False, SGR_RED),
])
def test_wrap_keeps_sequence_only_input(propagate_sgr, expected):
    """Trimming visible spaces must not discard input containing only sequences."""
    assert wrap(SGR_RED, 2, propagate_sgr=propagate_sgr) == [expected]


def test_wrap_keeps_style_after_word_without_trailing_space():
    """The visible whitespace check leaves a line ending in a word unchanged."""
    assert wrap(f'a{SGR_RED}longword{SGR_RESET}', 1, propagate_sgr=False) == [
        f'a{SGR_RED}', 'l', 'o', 'n', 'g', 'w', 'o', 'r', f'd{SGR_RESET}']


def test_iter_graphemes_import_error_fallback():
    """A missing extension at import time leaves textwrap on the Python iterator."""
    module = importlib.import_module('wcwidth.textwrap')
    sys.modules['wcwidth._wcwidth_c'] = None
    try:
        importlib.reload(module)
        assert module.iter_graphemes.__module__ == 'wcwidth.grapheme'
    finally:
        del sys.modules['wcwidth._wcwidth_c']
        importlib.reload(module)


@pytest.mark.parametrize('text', [
    f'{SGR_RED} a{SGR_RESET}',
    f'{SGR_RED} a-b{SGR_RESET}',
    f' {SGR_RED}a-b{SGR_RESET}',
])
@pytest.mark.parametrize('propagate_sgr', [True, False])
def test_wrap_preserves_color_after_dropped_leading_space(text, propagate_sgr):
    """Dropping a whitespace-only line must retain the active color."""
    chars = list(_strip(text).strip())
    if propagate_sgr:
        expected = [f'{SGR_RED}{char}{SGR_RESET}' for char in chars]
    else:
        expected = chars
        expected[0] = SGR_RED + expected[0]
        expected[-1] += SGR_RESET
    assert wrap(text, width=1, propagate_sgr=propagate_sgr) == expected
    preserved = wrap(text, width=1, drop_whitespace=False, propagate_sgr=propagate_sgr)
    assert [_strip(line) for line in preserved] == list(_strip(text))


def test_wrap_dropped_styled_space_keeps_initial_indent():
    """The first visible line retains initial indentation."""
    result = wrap(f'{SGR_RED} a-b{SGR_RESET}', width=2, initial_indent='>')
    assert [_strip(line) for line in result] == ['>a', '-b']


@pytest.mark.parametrize('width', [2, 3, 5, 10, 20])
@pytest.mark.parametrize('propagate_sgr', [True, False])
def test_wrap_dropped_leading_space_retains_color_at_wider_widths(width, propagate_sgr):
    """Color retention is not limited to width one."""
    text = SGR_RED + ' ' * width + 'a' + SGR_RESET
    assert wrap(text, width, propagate_sgr=propagate_sgr) == [SGR_RED + 'a' + SGR_RESET]


@pytest.mark.parametrize('width', [2, 3, 5, 10, 20])
def test_wrap_drops_styled_blank_line_at_wider_widths(width):
    """Leading whitespace filling a wider line must not emit a blank line."""
    text = 'a' * (width + 1)
    assert wrap(SGR_RED + ' ' * width + text + SGR_RESET, width) == [
        SGR_RED + text[:width] + SGR_RESET,
        SGR_RED + text[width:] + SGR_RESET,
    ]


@pytest.mark.parametrize('word', [
    'a' * 20_000,
    '\u00e9' * 20_000,
    '\x1b[31m' + 'a' * 20_000 + '\x1b[0m',
], ids=['ascii', 'latin', 'sequences'])
def test_wrap_long_word_is_linear(monkeypatch, word):
    """Wrapping a long word measures a bounded amount of text."""
    module = importlib.import_module('wcwidth.textwrap')
    read = []

    def count(func):
        def wrapper(text, **kwargs):
            read.append(len(text))
            return func(text, **kwargs)
        return wrapper

    monkeypatch.setattr(module, 'wcwidth_width', count(module.wcwidth_width))
    monkeypatch.setattr(module, 'iter_sequences', count(module.iter_sequences))
    lines = wrap(word, 80)
    # Quadratic behaviour reads about 250 times the word length, so 50 times
    # leaves room while still catching it.
    assert sum(read) < 50 * len(word)
    assert wcwidth.strip_sequences(''.join(lines)) == wcwidth.strip_sequences(word)


def test_wrap_long_word_strict_raises():
    """Strict mode reports a sequence far into a long word."""
    with pytest.raises(ValueError, match='position 5000'):
        wrap('\u00e9' * 5000 + '\x1b[H', 10, control_codes='strict', max_lines=1)


@pytest.mark.parametrize('tail', ['', '\u0301', '\ufe0f', '\b' * 9, '\x1b[9D', '\u200d\U0001F469'])
def test_wrap_long_word_matches_short_prefix(tail):
    """The first lines match when a tail is added to a long word."""
    word = '\U0001F468' * 200 + tail
    assert wrap(word, 10)[:30] == wrap('\U0001F468' * 200, 10)[:30]


def test_wrap_long_word_grapheme_cut_at_prefix():
    """A prefix that ends mid-grapheme still wraps within the width."""
    # One narrow char plus 52 flags makes 105 code points. The width-10 prefix
    # is 104 code points, which ends after the first half of the last flag.
    word = 'a' + '\U0001F1FA\U0001F1F8' * 52
    result = wrap(word, 10)
    assert all(wcwidth.width(line) <= 10 for line in result)
    assert ''.join(result) == word


def test_wrap_long_word_zero_width():
    """A long zero-width word measures fully and fits one line."""
    word = '\u0301' * 400
    assert wrap(word, 80) == [word]


@pytest.mark.parametrize('line_break', ['unicode', 'ascii'])
@pytest.mark.parametrize('text,expected', [
    (f' {SGR_RESET}\u3000', []),
    (f'\u00a0{SGR_RESET} ', []),
    (f'hello\n\u00a0{SGR_RESET} ', ['hello']),
])
def test_wrap_ends_with_mixed_whitespace_around_style(text, expected, line_break):
    """A trailing whitespace-only line with a style is dropped."""
    assert wrap(text, 5, line_break=line_break) == expected
