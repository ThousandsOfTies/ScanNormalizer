"""Compare searchable PDFs against manually checked passages, without exporting book text."""
import argparse
import json
from pathlib import Path
import unicodedata

import pymupdf


def normalize(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


def passage_distance(truth, page):
    """Unit-cost edit distance to the closest contiguous substring of a page.

    The rest of the page has no reference transcript, so prefixes and suffixes
    are free. Missing lines and text interleaved inside the passage count.
    """
    if truth in page:
        return 0
    prev = [0] * (len(page) + 1)
    for i, char in enumerate(truth, 1):
        row = [i]
        for j, candidate in enumerate(page):
            row.append(min(prev[j] + (char != candidate), prev[j+1] + 1, row[-1] + 1))
        prev = row
    return min(prev)


def compare(items, source, candidate, page_map=None):
    """Items are [original PDF page (1-based), reference passage, [keywords]]."""
    rows = []
    for i, (number, passage, terms) in enumerate(items, 1):
        target = normalize(passage)
        if not target or not 1 <= number <= len(source):
            raise ValueError(f"Invalid reference {i}")
        other = number if page_map is None else page_map[number]
        if not 1 <= other <= len(candidate):
            raise ValueError(f"No comparison page for {number}")
        chunks = [target[start:start + 10] for start in range(0, len(target) - 9, 10)]
        row = dict(sample=i, page=number, chars=len(target), terms=len(terms), chunks=len(chunks))
        for label, doc, index in [('baseline', source, number), ('candidate', candidate, other)]:
            text = normalize(doc[index - 1].get_text(sort=False))
            row[label + '_errors'] = passage_distance(target, text)
            row[label + '_hits'] = sum(bool(normalize(t)) and normalize(t) in text for t in terms)
            row[label + '_chunks'] = sum(chunk in text for chunk in chunks)
        rows.append(row)
    totals = {key: sum(row[key] for row in rows) for key in rows[0] if key not in ('page', 'sample')}
    for label in ('baseline', 'candidate'):
        totals[label + '_passage_error_pct'] = round(100 * totals[label + '_errors'] / totals['chars'], 2)
    return {'totals': totals, 'samples': rows}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('baseline', type=Path)
    ap.add_argument('candidate', type=Path)
    ap.add_argument('reference', type=Path, help="JSON array of [original page, exact passage, keywords]")
    ap.add_argument('--subset', action='store_true', help="Candidate contains only referenced pages in ascending order")
    ap.add_argument('--out', type=Path)
    args = ap.parse_args()
    items = json.loads(args.reference.read_text(encoding='utf-8-sig'))
    if not items:
        ap.error('Empty reference')
    with pymupdf.open(args.baseline) as original, pymupdf.open(args.candidate) as other:
        mapping = None
        if args.subset:
            mapping = {n: i for i, n in enumerate(sorted(set(x[0] for x in items)), 1)}
        if len(other) != (len(mapping) if mapping else len(original)):
            ap.error('Check the candidate page count and --subset')
        report = compare(items, original, other, mapping)
    print(json.dumps(report['totals'], indent=2))
    if args.out:
        with args.out.open('x', encoding='utf8') as f:
            json.dump(report, f, indent=2)


if __name__ == '__main__':
    main()
