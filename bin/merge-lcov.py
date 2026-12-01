#!/usr/bin/env python
"""
Merge duplicate LCOV branch records and normalize source paths.

The C test suite and the Python extension build the same sources twice, gcovr emits separate branch
records for each, this merges them.  The C suite also builds ``wcwidth_oom`` from the same sources
and merg3es them.
"""
from __future__ import annotations

# std imports
import re
import argparse

_SF_PATTERN = re.compile(r'(?m)^SF:.*?(?=libwcwidth/)')


def _branch_pairs(lines: list[str]) -> dict[tuple[str | None, str, str, str], str]:
    """Map each branch of a repeated block to the matching branch of the first copy."""
    blocks: dict[tuple[str | None, str], dict[str, list[str]]] = {}
    source = None

    for line in lines:
        if line.startswith('SF:'):
            source = line[3:].strip()
        elif line.startswith('BRDA:'):
            line_number, block, branch, _ = line[5:].split(',')
            blocks.setdefault((source, line_number), {}).setdefault(block, []).append(branch)

    pairs: dict[tuple[str | None, str, str, str], str] = {}
    for (source, line_number), by_block in blocks.items():
        block_ids = list(by_block)
        half = len(block_ids) // 2
        if half == 0 or len(block_ids) % 2:
            continue
        first, second = block_ids[:half], block_ids[half:]
        if [len(by_block[b]) for b in first] != [len(by_block[b]) for b in second]:
            continue
        for first_id, second_id in zip(first, second):
            first_branches = sorted(by_block[first_id], key=int)
            second_branches = sorted(by_block[second_id], key=int)
            for first_branch, second_branch in zip(first_branches, second_branches):
                pairs[(source, line_number, second_id, second_branch)] = first_branch
    return pairs


def merge(path: str) -> None:
    with open(path, encoding='utf-8') as lcov:
        lines = _SF_PATTERN.sub('SF:', lcov.read()).splitlines()

    pairs = _branch_pairs(lines)
    merged: list[str] = []
    seen: dict[tuple[str | None, str, str], int] = {}
    source = None

    for line in lines:
        if line.startswith('SF:'):
            source = line[3:].strip()
        elif line.startswith('BRDA:'):
            line_number, block, branch, taken = line[5:].split(',')
            branch = pairs.get((source, line_number, block, branch), branch)
            key = (source, line_number, branch)
            count = -1 if taken == '-' else int(taken)
            if key in seen:
                index = seen[key]
                previous = merged[index].rsplit(',', 1)[1]
                if previous == '-' or count > int(previous):
                    merged[index] = f'BRDA:{line_number},0,{branch},{taken if count >= 0 else "-"}'
                continue
            seen[key] = len(merged)
            merged.append(f'BRDA:{line_number},0,{branch},{taken}')
            continue
        merged.append(line)

    with open(path, 'w', encoding='utf-8') as lcov:
        lcov.write('\n'.join(merged) + '\n')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('lcov', help='LCOV tracefile to rewrite in place')
    merge(parser.parse_args().lcov)


if __name__ == '__main__':
    main()
