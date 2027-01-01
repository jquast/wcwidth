"""
Grapheme cluster segmentation following Unicode Standard Annex #29.

This module provides a pure-Python implementation of the grapheme cluster boundary algorithm as
defined in UAX #29: Unicode Text Segmentation.

https://www.unicode.org/reports/tr29/
"""

from __future__ import annotations

# std imports
from enum import IntEnum
from functools import lru_cache

from typing import TYPE_CHECKING, Optional

__lazy_modules__ = [
    "wcwidth.table_grapheme_dfa",
]
# local
from .table_grapheme_dfa import (GRAPHEME_CLASS_MAX,
                                 GRAPHEME_CLASS_MIN,
                                 GRAPHEME_DFA_START,
                                 GRAPHEME_CLASS_MASK,
                                 GRAPHEME_CLASS_ASCII,
                                 GRAPHEME_CLASS_INDEX,
                                 GRAPHEME_CLASS_PAGES,
                                 GRAPHEME_CLASS_SHIFT,
                                 GRAPHEME_DFA_NSTATES,
                                 GRAPHEME_DFA_BREAK_BIT,
                                 GRAPHEME_DFA_CLASS_GCB,
                                 GRAPHEME_DFA_STATE_MASK,
                                 GRAPHEME_DFA_TRANSITIONS)

if TYPE_CHECKING:  # pragma: no cover
    # std imports
    from collections.abc import Iterator

# Maximum distance to scan backward. After this distance the code scans from the
# start of the string.
# Real Unicode grapheme clusters are shorter than this distance.
MAX_GRAPHEME_SCAN = 16


class GCB(IntEnum):
    """Grapheme Cluster Break property values."""

    OTHER = 0
    CR = 1
    LF = 2
    CONTROL = 3
    EXTEND = 4
    ZWJ = 5
    REGIONAL_INDICATOR = 6
    PREPEND = 7
    SPACING_MARK = 8
    L = 9
    V = 10
    T = 11
    LV = 12
    LVT = 13


_GCB_BY_VALUE = tuple(GCB)


# A cache hit is about twice as fast as the paged lookup. The main iterator uses
# the automaton class table directly. This cache serves boundary_before and the
# reverse scans, which visit the same codepoints again.
@lru_cache(maxsize=1024)
def _grapheme_class(ucs: int) -> int:
    """Return the grapheme class for a codepoint."""
    if 0 <= ucs < 0x80:
        return GRAPHEME_CLASS_ASCII[ucs]
    if ucs < GRAPHEME_CLASS_MIN or ucs > GRAPHEME_CLASS_MAX:
        return 0
    offset = ucs - GRAPHEME_CLASS_MIN
    return GRAPHEME_CLASS_PAGES[
        (GRAPHEME_CLASS_INDEX[offset >> GRAPHEME_CLASS_SHIFT] << GRAPHEME_CLASS_SHIFT)
        + (offset & GRAPHEME_CLASS_MASK)
    ]


def _grapheme_cluster_break(ucs: int) -> GCB:
    """Return the Grapheme_Cluster_Break property for a codepoint."""
    return _GCB_BY_VALUE[GRAPHEME_DFA_CLASS_GCB[_grapheme_class(ucs)]]


def _iter_graphemes_python(
    unistr: str,
    start: int = 0,
    end: int | None = None,
) -> Iterator[str]:
    r"""
    Iterate over grapheme clusters by UAX #29 extended grapheme cluster rules.

    Grapheme clusters are "user-perceived characters". A user sees one cluster as a
    single character. A cluster can consist of multiple Unicode codepoints (for
    example, a base character with combining marks, or emoji sequences).

    :param unistr: The Unicode string to segment.
    :param start: Starting index (default 0).
    :param end: Ending index (default len(unistr)).
    :yields: Grapheme cluster substrings.

    Example::

        >>> list(iter_graphemes('cafe\u0301'))
        ['c', 'a', 'f', 'é']
        >>> list(iter_graphemes('ok\U0001F468\u200D\U0001F469\u200D\U0001F467'))
        ['o', 'k', '👨\u200d👩\u200d👧']
        >>> list(iter_graphemes('ok\U0001F1FA\U0001F1F8'))
        ['o', 'k', '🇺🇸']

    .. versionadded:: 0.3.0
    """
    # pylint: disable=too-many-locals
    if not unistr:
        return

    length = len(unistr)

    start = max(start, 0)

    if end is None:
        end = length

    if start >= end or start >= length:
        return

    end = min(end, length)

    # Bind the table globals to locals, because local reads are faster than global reads.
    state = GRAPHEME_DFA_START
    cluster_start = start
    transitions = GRAPHEME_DFA_TRANSITIONS
    nstates = GRAPHEME_DFA_NSTATES
    state_mask = GRAPHEME_DFA_STATE_MASK
    break_bit = GRAPHEME_DFA_BREAK_BIT
    pages = GRAPHEME_CLASS_PAGES
    index = GRAPHEME_CLASS_INDEX
    ascii_classes = GRAPHEME_CLASS_ASCII
    shift = GRAPHEME_CLASS_SHIFT
    mask = GRAPHEME_CLASS_MASK
    class_min = GRAPHEME_CLASS_MIN
    class_max = GRAPHEME_CLASS_MAX

    for idx in range(start, end):
        ucs = ord(unistr[idx])
        if ucs < 0x80:
            cls = ascii_classes[ucs]
        elif ucs > class_max:
            cls = 0
        else:
            offset = ucs - class_min
            cls = pages[(index[offset >> shift] << shift) + (offset & mask)]
        value = transitions[cls * nstates + state]
        state = value & state_mask
        if value & break_bit:
            yield unistr[cluster_start:idx]
            cluster_start = idx

    yield unistr[cluster_start:end]


def _find_cluster_start(text: str, pos: int) -> int:
    """
    Find the start of the grapheme cluster containing the character before pos.

    Scans backwards from pos to find a safe starting point, then iterates forward using standard
    break rules to find the actual cluster boundary.

    :param text: The Unicode string.
    :param pos: Position to search before (exclusive).
    :returns: Start position of the grapheme cluster.
    """
    # pylint: disable=too-many-locals,too-many-branches,too-complex
    target_cp = ord(text[pos - 1])

    # GB3: CR x LF - LF after CR is part of same cluster
    if target_cp == 0x0A and pos >= 2 and text[pos - 2] == '\r':
        return pos - 2

    # Fast path: ASCII (except LF) starts its own cluster
    if target_cp < 0x80:
        # GB9b: Check for preceding PREPEND (rare: Arabic/Brahmic)
        if pos >= 2 and target_cp >= 0x20:
            prev_cp = ord(text[pos - 2])
            if prev_cp >= 0x80 and _grapheme_cluster_break(prev_cp) == GCB.PREPEND:
                if target_cp == 0x7F:  # GB4: DELETE is a control, not a base
                    return pos - 1
                return _find_cluster_start(text, pos - 1)
        return pos - 1

    # Scan backward to find a safe starting point
    safe_start = pos - 1
    while safe_start > 0:
        cp = ord(text[safe_start])
        # DFA class zero is Other without Extended_Pictographic or InCB.
        # Only a preceding Prepend can join such a base (GB9b).
        cls = _grapheme_class(cp)
        if cls == 0:
            while safe_start > 0:
                prev_cp = ord(text[safe_start - 1])
                if prev_cp < 0x80 or _grapheme_cluster_break(prev_cp) != GCB.PREPEND:
                    break
                safe_start -= 1
            if safe_start == pos - 1:
                return safe_start
            break
        if GRAPHEME_DFA_CLASS_GCB[cls] == GCB.CONTROL:  # GB4
            break
        if pos - safe_start >= MAX_GRAPHEME_SCAN:
            safe_start = 0
            break
        safe_start -= 1

    # Verify forward to find the actual cluster boundary
    cluster_start = safe_start
    # Bind the table globals to locals, because local reads are faster than global reads.
    state = GRAPHEME_DFA_START
    transitions = GRAPHEME_DFA_TRANSITIONS
    nstates = GRAPHEME_DFA_NSTATES
    state_mask = GRAPHEME_DFA_STATE_MASK
    break_bit = GRAPHEME_DFA_BREAK_BIT
    pages = GRAPHEME_CLASS_PAGES
    index = GRAPHEME_CLASS_INDEX
    ascii_classes = GRAPHEME_CLASS_ASCII
    shift = GRAPHEME_CLASS_SHIFT
    mask = GRAPHEME_CLASS_MASK
    class_min = GRAPHEME_CLASS_MIN
    class_max = GRAPHEME_CLASS_MAX

    for i in range(safe_start, pos):
        ucs = ord(text[i])
        if ucs < 0x80:
            cls = ascii_classes[ucs]
        elif ucs > class_max:
            cls = 0
        else:
            offset = ucs - class_min
            cls = pages[(index[offset >> shift] << shift) + (offset & mask)]
        value = transitions[cls * nstates + state]
        state = value & state_mask
        if value & break_bit:
            cluster_start = i

    return cluster_start


def grapheme_boundary_before(unistr: str, pos: int) -> int:
    r"""
    Find the grapheme cluster boundary immediately before a position.

    :param unistr: The Unicode string to search.
    :param pos: Position in the string (0 < pos <= len(unistr)).
    :returns: Start index of the grapheme cluster containing the character at pos-1.

    Example::

        >>> grapheme_boundary_before('Hello \U0001F44B\U0001F3FB', 8)
        6
        >>> grapheme_boundary_before('a\r\nb', 3)
        1

    .. versionadded:: 0.3.6
    """
    if pos <= 0 or not unistr:
        return 0
    return _find_cluster_start(unistr, min(pos, len(unistr)))


def iter_graphemes_reverse(
    unistr: str,
    start: int = 0,
    end: Optional[int] = None,
) -> Iterator[str]:
    r"""
    Iterate over grapheme clusters in reverse order (last to first).

    :param unistr: The Unicode string to segment.
    :param start: Starting index (default 0).
    :param end: Ending index (default len(unistr)).
    :yields: Grapheme cluster substrings in reverse order.

    Example::

        >>> list(iter_graphemes_reverse('cafe\u0301'))
        ['e\u0301', 'f', 'a', 'c']

    .. versionadded:: 0.3.6
    """
    if not unistr:
        return

    length = len(unistr)

    end = length if end is None else min(end, length)
    start = max(start, 0)

    if start >= end or start >= length:
        return

    pos = end
    while pos > start:
        cluster_start = _find_cluster_start(unistr, pos)
        # Don't yield partial graphemes that extend before start
        if cluster_start < start:
            break
        yield unistr[cluster_start:pos]
        pos = cluster_start


# Bind iter_graphemes at module level to avoid per-call dispatch overhead.
iter_graphemes = _iter_graphemes_python
