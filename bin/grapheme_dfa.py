"""
Build the grapheme cluster boundary automaton used by code generation.

The automaton is deterministic and runs over enriched grapheme classes.  Each
class combines the Grapheme_Cluster_Break property with Extended_Pictographic
and Indic_Conjunct_Break.  The builder minimizes the automaton and emits one
transition byte for Python and packed transition words for C.

Do not edit the generated tables by hand.  This module is imported by
``bin/update-tables.py``.
"""

from __future__ import annotations

# std imports
from collections import deque
from dataclasses import dataclass

from typing import Mapping, Sequence

MAX_CODEPOINT = 0x10FFFF

GCB_OTHER = 0
GCB_CR = 1
GCB_LF = 2
GCB_CONTROL = 3
GCB_EXTEND = 4
GCB_ZWJ = 5
GCB_REGIONAL_INDICATOR = 6
GCB_PREPEND = 7
GCB_SPACINGMARK = 8
GCB_L = 9
GCB_V = 10
GCB_T = 11
GCB_LV = 12
GCB_LVT = 13

INCB_NONE = 0
INCB_LINKER = 1
INCB_CONSONANT = 2
INCB_EXTEND = 3

GCB_SINGLE_CODEPOINTS = (
    ('CR', 0x000D, GCB_CR),
    ('LF', 0x000A, GCB_LF),
    ('ZWJ', 0x200D, GCB_ZWJ),
)

GCB_RANGE_TABLES = (
    ('CONTROL', GCB_CONTROL),
    ('EXTEND', GCB_EXTEND),
    ('REGIONAL_INDICATOR', GCB_REGIONAL_INDICATOR),
    ('PREPEND', GCB_PREPEND),
    ('SPACINGMARK', GCB_SPACINGMARK),
    ('L', GCB_L),
    ('V', GCB_V),
    ('T', GCB_T),
    ('LV', GCB_LV),
    ('LVT', GCB_LVT),
)

INCB_TABLES = (
    ('INCB_LINKER', INCB_LINKER),
    ('INCB_CONSONANT', INCB_CONSONANT),
    ('INCB_EXTEND', INCB_EXTEND),
)

PAGE_SHIFTS = range(5, 14)
PAGE_BUDGET_BYTES = 64 * 1024


@dataclass(frozen=True)
class ClassRange:
    """A contiguous codepoint range sharing one enriched grapheme class."""

    start: int
    end: int
    gcb: int
    ep: bool
    incb: int


@dataclass(frozen=True)
class GraphemeDfa:
    """A minimized grapheme boundary automaton and its class table."""

    classes: tuple[tuple[int, bool, int], ...]
    lo: int
    hi: int
    shift: int
    index: bytes
    pages: bytes
    ascii: bytes
    start_state: int
    nstates: int
    state_bits: int
    break_bit: int
    transitions: bytes
    packed_words: tuple[tuple[int, ...], ...]
    fields_per_word: int
    words_per_class: int

    @property
    def class_gcb(self) -> tuple[int, ...]:
        return tuple(cls[0] for cls in self.classes)

    @property
    def index_len(self) -> int:
        return len(self.index)

    @property
    def pages_len(self) -> int:
        return len(self.pages)

    @property
    def state_mask(self) -> int:
        return (1 << self.state_bits) - 1

    @property
    def class_mask(self) -> int:
        return (1 << self.shift) - 1

    @property
    def index_hex_rows(self) -> tuple[str, ...]:
        return hex_rows(self.index)

    @property
    def pages_hex_rows(self) -> tuple[str, ...]:
        return hex_rows(self.pages)

    @property
    def ascii_hex_rows(self) -> tuple[str, ...]:
        return hex_rows(self.ascii)

    @property
    def transitions_hex_rows(self) -> tuple[str, ...]:
        return hex_rows(self.transitions)

    @property
    def flat_words(self) -> tuple[int, ...]:
        return tuple(word for words in self.packed_words for word in words)

    @property
    def index_rows(self) -> tuple[str, ...]:
        return byte_rows(self.index)

    @property
    def pages_rows(self) -> tuple[str, ...]:
        return byte_rows(self.pages)

    @property
    def ascii_rows(self) -> tuple[str, ...]:
        return byte_rows(self.ascii)

    @property
    def transition_rows(self) -> tuple[str, ...]:
        return word_rows(self.flat_words)


def _fill_ranges(payload: bytearray, ranges: Sequence[tuple[int, int]], value: int,
                 name: str) -> None:
    for start, end in ranges:
        if start < 0 or end > MAX_CODEPOINT or start > end:
            raise ValueError(f'{name} range {start:#x}..{end:#x} is out of bounds')
        payload[start:end + 1] = bytes((value,)) * (end - start + 1)


def build_class_ranges(
    gcb_tables: Mapping[str, Sequence[tuple[int, int]]],
    ep_ranges: Sequence[tuple[int, int]],
    incb_tables: Mapping[str, Sequence[tuple[int, int]]],
) -> tuple[tuple[ClassRange, ...], tuple[tuple[int, bool, int], ...]]:
    """Combine the Unicode property ranges into enriched class ranges."""
    gcb = bytearray(MAX_CODEPOINT + 1)
    for name, value in GCB_RANGE_TABLES:
        _fill_ranges(gcb, gcb_tables[name], value, 'GRAPHEME_' + name)
    for _name, codepoint, value in GCB_SINGLE_CODEPOINTS:
        gcb[codepoint] = value

    ep = bytearray(MAX_CODEPOINT + 1)
    _fill_ranges(ep, ep_ranges, 1, 'EXTENDED_PICTOGRAPHIC')

    incb = bytearray(MAX_CODEPOINT + 1)
    for name, value in INCB_TABLES:
        ranges = incb_tables[name]
        for start, end in ranges:
            for codepoint in range(start, end + 1):
                if incb[codepoint] not in (INCB_NONE, value):
                    raise ValueError(f'{name} overlaps another InCB value at {codepoint:#x}')
                incb[codepoint] = value

    ranges: list[ClassRange] = []
    classes: set[tuple[int, bool, int]] = set()
    start = 0
    current = (gcb[0], bool(ep[0]), incb[0])
    for codepoint in range(1, MAX_CODEPOINT + 1):
        value = (gcb[codepoint], bool(ep[codepoint]), incb[codepoint])
        if value != current:
            ranges.append(ClassRange(start, codepoint - 1, *current))
            classes.add(current)
            start = codepoint
            current = value
    ranges.append(ClassRange(start, MAX_CODEPOINT, *current))
    classes.add(current)

    ordered = tuple(sorted(classes))
    if ordered[0] != (GCB_OTHER, False, INCB_NONE):
        raise ValueError('the default grapheme class must be class zero')
    return tuple(ranges), ordered


def _transition(
    classes: tuple[tuple[int, bool, int], ...],
    state: tuple[int, int, bool, bool, bool],
    current: int,
) -> tuple[bool, tuple[int, int, bool, bool, bool]]:
    previous, ri, ep_run, zwj_ep, linker = state
    cur = classes[current]

    if previous < 0:
        should_break = False
    else:
        prev = classes[previous]
        prev_gcb, cur_gcb = prev[0], cur[0]
        if prev_gcb == GCB_CR and cur_gcb == GCB_LF:
            should_break = False
        elif prev_gcb in (GCB_CONTROL, GCB_CR, GCB_LF):
            should_break = True
        elif cur_gcb in (GCB_CONTROL, GCB_CR, GCB_LF):
            should_break = True
        elif prev_gcb == GCB_L and cur_gcb in (GCB_L, GCB_V, GCB_LV, GCB_LVT):
            should_break = False
        elif prev_gcb in (GCB_LV, GCB_V) and cur_gcb in (GCB_V, GCB_T):
            should_break = False
        elif prev_gcb in (GCB_LVT, GCB_T) and cur_gcb == GCB_T:
            should_break = False
        elif cur_gcb in (GCB_EXTEND, GCB_ZWJ):
            should_break = False
        elif cur_gcb == GCB_SPACINGMARK:
            should_break = False
        elif prev_gcb == GCB_PREPEND:
            should_break = False
        elif cur[2] == INCB_CONSONANT and linker:
            should_break = False
        elif prev_gcb == GCB_ZWJ and cur[1] and zwj_ep:
            should_break = False
        elif prev_gcb == GCB_REGIONAL_INDICATOR and cur_gcb == GCB_REGIONAL_INDICATOR:
            should_break = ri % 2 == 0
        else:
            should_break = True

    if cur[0] == GCB_REGIONAL_INDICATOR:
        if previous >= 0 and classes[previous][0] == GCB_REGIONAL_INDICATOR:
            ri_next = 0 if ri == 1 else 1
        else:
            ri_next = 1
    else:
        ri_next = 0

    next_state = (
        current,
        ri_next,
        cur[1] or (cur[0] == GCB_EXTEND and ep_run),
        cur[0] == GCB_ZWJ and ep_run,
        cur[2] == INCB_LINKER or (cur[2] == INCB_EXTEND and linker),
    )
    return should_break, next_state


def _reachable(classes: tuple[tuple[int, bool, int], ...]):
    start = (-1, 0, False, False, False)
    index = {start: 0}
    states = [start]
    rows: list[list[tuple[bool, int]]] = []
    queue = deque([start])
    while queue:
        state = queue.popleft()
        row = []
        for current in range(len(classes)):
            should_break, next_state = _transition(classes, state, current)
            if next_state not in index:
                index[next_state] = len(states)
                states.append(next_state)
                queue.append(next_state)
            row.append((should_break, index[next_state]))
        rows.append(row)
    return states, rows


def _minimize(rows: list[list[tuple[bool, int]]]) -> tuple[int, list[list[tuple[bool, int]]], int]:
    nstates = len(rows)
    output_signature = [tuple(should_break for should_break, _ in row) for row in rows]
    signature_to_block: dict[tuple[bool, ...], int] = {}
    block = [signature_to_block.setdefault(sig, len(signature_to_block))
             for sig in output_signature]

    while True:
        signatures = [
            (block[state], tuple((should_break, block[next_state])
                                 for should_break, next_state in rows[state]))
            for state in range(nstates)
        ]
        signature_to_block = {}
        new_block = [signature_to_block.setdefault(sig, len(signature_to_block))
                     for sig in signatures]
        if new_block == block:
            break
        block = new_block

    nblocks = max(block) + 1
    minimized: list[list[tuple[bool, int]]] = [[] for _ in range(nblocks)]
    for state in range(nstates):
        target = block[state]
        if not minimized[target]:
            minimized[target] = [(should_break, block[next_state])
                                 for should_break, next_state in rows[state]]
    return block[0], minimized, nblocks


def _paginate(payload: bytearray) -> tuple[int, int, int, bytes, bytes]:
    lo = next(codepoint for codepoint, value in enumerate(payload) if value)
    hi = max(codepoint for codepoint, value in enumerate(payload) if value)
    best = None
    for shift in PAGE_SHIFTS:
        page_bytes = 1 << shift
        zero = bytes(page_bytes)
        pool = [zero]
        seen = {zero: 0}
        index = []
        for offset in range(lo, hi + 1, page_bytes):
            page = bytes(payload[offset:offset + page_bytes])
            page += bytes(page_bytes - len(page))
            number = seen.get(page)
            if number is None:
                number = len(pool)
                seen[page] = number
                pool.append(page)
            index.append(number)
        if len(pool) > 0x100:
            continue
        nbytes = len(index) + len(pool) * page_bytes
        if best is None or nbytes < best[0]:
            best = (nbytes, shift, lo, hi, bytes(index), b''.join(pool))
    if best is None:
        raise ValueError('no page size keeps the grapheme class pool within a uint8_t index')
    nbytes, shift, lo, hi, index, pages = best
    if nbytes > PAGE_BUDGET_BYTES:
        raise ValueError(f'grapheme class table is {nbytes} bytes, over the '
                         f'{PAGE_BUDGET_BYTES} byte budget')
    return shift, lo, hi, index, pages


def build(gcb_tables: Mapping[str, Sequence[tuple[int, int]]],
          ep_ranges: Sequence[tuple[int, int]],
          incb_tables: Mapping[str, Sequence[tuple[int, int]]]) -> GraphemeDfa:
    """Build and minimize the grapheme boundary automaton."""
    class_ranges, classes = build_class_ranges(gcb_tables, ep_ranges, incb_tables)
    class_index = {cls: index for index, cls in enumerate(classes)}

    payload = bytearray(MAX_CODEPOINT + 1)
    for entry in class_ranges:
        value = class_index[(entry.gcb, entry.ep, entry.incb)]
        payload[entry.start:entry.end + 1] = bytes((value,)) * (entry.end - entry.start + 1)

    _states, rows = _reachable(classes)
    start_state, rows, nstates = _minimize(rows)
    state_bits = max(1, (nstates - 1).bit_length())
    break_bit = 1 << state_bits
    state_mask = break_bit - 1

    transitions = bytearray()
    packed_words = []
    field_bits = state_bits + 1
    fields_per_word = 32 // field_bits
    words_per_class = (nstates + fields_per_word - 1) // fields_per_word
    for current in range(len(classes)):
        row = [rows[state][current] for state in range(nstates)]
        for should_break, next_state in row:
            value = next_state | (break_bit if should_break else 0)
            if value > 0xFF:
                raise ValueError('transition does not fit in one byte')
            transitions.append(value)
        words = []
        for word_index in range(words_per_class):
            word = 0
            for field_index in range(fields_per_word):
                state = word_index * fields_per_word + field_index
                if state >= nstates:
                    break
                should_break, next_state = row[state]
                value = next_state | (break_bit if should_break else 0)
                word |= value << (field_index * field_bits)
            words.append(word)
        packed_words.append(tuple(words))

    shift, lo, hi, index, pages = _paginate(payload)
    if state_mask < nstates - 1:
        raise ValueError('state mask does not fit the minimized state count')
    return GraphemeDfa(
        classes=classes,
        lo=lo,
        hi=hi,
        shift=shift,
        index=index,
        pages=pages,
        ascii=bytes(payload[:0x80]),
        start_state=start_state,
        nstates=nstates,
        state_bits=state_bits,
        break_bit=break_bit,
        transitions=bytes(transitions),
        packed_words=tuple(packed_words),
        fields_per_word=fields_per_word,
        words_per_class=words_per_class,
    )


def hex_rows(data: bytes, width: int = 64) -> tuple[str, ...]:
    text = data.hex()
    return tuple(text[offset:offset + width] for offset in range(0, len(text), width))


def byte_rows(data: bytes, per_row: int = 16) -> tuple[str, ...]:
    values = list(data)
    return tuple(
        '    ' + ' '.join(f'0x{value:02x},' for value in values[offset:offset + per_row])
        for offset in range(0, len(values), per_row)
    )


def word_rows(words: Sequence[int], per_row: int = 4) -> tuple[str, ...]:
    return tuple(
        '    ' + ' '.join(f'0x{word:08x}u,' for word in words[offset:offset + per_row])
        for offset in range(0, len(words), per_row)
    )
