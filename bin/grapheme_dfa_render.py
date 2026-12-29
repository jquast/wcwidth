"""Render generated Python and C grapheme boundary automaton tables."""

from __future__ import annotations

# std imports
import os

from typing import Any, Mapping, Iterator

# 3rd party
import jinja2
from grapheme_dfa import INCB_TABLES, GCB_RANGE_TABLES, GraphemeDfa, build


def build_from_tables(tables: Mapping[str, Any]) -> GraphemeDfa:
    """Build the automaton from parsed Unicode tables."""
    gcb_tables = {
        name: tables['GRAPHEME_' + name].as_value_ranges()
        for name, _ in GCB_RANGE_TABLES
    }
    incb_tables = {
        name: tables[name].as_value_ranges()
        for name, _ in INCB_TABLES
    }
    return build(gcb_tables, tables['EXTENDED_PICTOGRAPHIC'].as_value_ranges(), incb_tables)


class GraphemeDfaPyRenderDef:
    """Render the Python grapheme class and transition tables."""

    def __init__(self, jinja_env: jinja2.Environment, root: str,
                 tables: Mapping[str, Any]) -> None:
        self.jinja_env = jinja_env
        self.root = root
        self.dfa = build_from_tables(tables)
        print(f'  GRAPHEME_DFA: classes={len(self.dfa.classes)} states={self.dfa.nstates}, '
              f'{self.dfa.index_len + self.dfa.pages_len} class bytes, '
              f'{len(self.dfa.transitions)} transitions')

    @property
    def output_filename(self) -> str:
        return os.path.join(self.root, 'wcwidth', 'table_grapheme_dfa.py')

    def generate(self) -> Iterator[str]:
        yield self.jinja_env.get_template('grapheme_dfa.py.j2').render(dfa=self.dfa)

    @property
    def table_lengths(self) -> Mapping[str, int]:
        return {}

    @property
    def header_context(self) -> Mapping[str, Any]:
        return {}


class CGraphemeDfaRenderDef:
    """Render the C grapheme class and packed transition tables."""

    def __init__(self, jinja_env: jinja2.Environment, root: str,
                 tables: Mapping[str, Any]) -> None:
        self.jinja_env = jinja_env
        self.root = root
        self.dfa = build_from_tables(tables)

    @property
    def output_filename(self) -> str:
        return os.path.join(self.root, 'libwcwidth', 'src', 'tables', 'table_grapheme_dfa.c')

    def generate(self) -> Iterator[str]:
        yield self.jinja_env.get_template('c_grapheme_dfa.c.j2').render(dfa=self.dfa)

    @property
    def table_lengths(self) -> Mapping[str, int]:
        return {}

    @property
    def header_context(self) -> Mapping[str, Any]:
        return {'grapheme_dfa': self.dfa}
