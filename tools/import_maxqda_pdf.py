# -*- coding: utf-8 -*-

"""
This file is part of QualCoder.

QualCoder is free software: you can redistribute it and/or modify it under the
terms of the GNU Lesser General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later version.

QualCoder is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
See the GNU General Public License for more details.

You should have received a copy of the GNU Lesser General Public License along with QualCoder.
If not, see <https://www.gnu.org/licenses/>.

Author: Volker Peter Strauß (fork with relation level)
https://github.com/v-strauss/QualCoder
https://github.com/ccbogel/QualCoder
"""

"""One-time import of a MAXQDA project that holds only PDFs (RFI-01, RFI-03, reduced M3).

MAXQDA writes text codings in PDFs to the .qdpx as the rectangle around the passage. QualCoder's
own REFI import would turn them into areas, and at the wrong height: MAXQDA measures from the
bottom of the page. This tool makes text codings of them, in a new QualCoder project.

What the rectangles tell (MAXQDA 26):
- firstY < secondY: a text passage, from the baseline of its last line to just above that of its first.
- firstY > secondY: an area the user has drawn.
- The same code and time on the next page: the passage goes on there.
- Where a passage of several lines starts in its first line and ends in its last one is unknown.
  If a sentence starts in the first line, the coding starts there; if one ends in the last line, it ends
  there; otherwise it covers the whole line. (In the project this was written for, 98 % of the last
  lines hold the end of a sentence, against 47 % of all lines: people code sentences.)
- Across two columns, and often across a page break, the rectangle covers the whole page, because
  headers and footnotes are in it. There the tool takes the sentence that crosses the gap. These
  codings get a memo and are in the list that the tool prints.

    uv run python tools/import_maxqda_pdf.py project.qdpx new_project.qda
"""

import argparse
import builtins
import re
import shutil
import sqlite3
import sys
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
if not hasattr(builtins, '_'):
    builtins._ = lambda text: text  # QualCoder's modules expect it

import pymupdf
from lxml import etree

from qualcoder.color_selector import color_matcher
from qualcoder.pdf_utils import (
    W_LINE,
    W_POS0,
    W_POS1,
    W_X0,
    W_X1,
    W_Y0,
    W_Y1,
    _extract_page,
)

FIXTURE = ROOT / "tests" / "fixtures" / "empty_v18.qda" / "data.qda"
NS = "{urn:QDA-XML:project:1.0}"
SLACK = 2.0  # points; MAXQDA rounds to whole points
GROUP = "Dokumentgruppe"
CHECK = "Aus MAXQDA, Stelle prüfen: Anfang und Ende sind geschätzt."


@dataclass
class Line:
    """One printed line of a page, with its place in the full text."""

    words: list[tuple]
    baseline: float
    size: float
    margin: bool = False  # running head, page number

    @property
    def x0(self):
        return min(w[W_X0] for w in self.words)

    @property
    def x1(self):
        return max(w[W_X1] for w in self.words)


@dataclass
class Page:
    height: float
    width: float
    lines: list[Line] = field(default_factory=list)

    def main_text(self) -> list[Line]:
        """Lines in the most common size, in reading order: no notes, captions, headers."""

        sizes = Counter()
        for line in self.lines:
            sizes[round(line.size)] += sum(w[W_POS1] - w[W_POS0] for w in line.words)
        common = sizes.most_common(1)[0][0] if sizes else 0
        return [line for line in self.lines if round(line.size) == common and not line.margin]


@dataclass
class Passage:
    pos0: int
    pos1: int
    sure: bool = True


def read_pages(doc) -> tuple[str, list[Page]]:
    """Text of a PDF exactly as QualCoder stores it, and the lines with their positions in it."""

    text, offset, pages = "", 0, []
    for page in doc:
        page_text, words, offset = _extract_page(page, offset, join_lines=True)
        text += page_text
        spans = [(pymupdf.Rect(span['bbox']), span['origin'][1], span['size']) for block in page.get_text('dict')['blocks']
                 for line in block.get('lines', ()) for span in line['spans']]
        lines: dict[int, Line] = {}
        for word in words:
            if word[W_LINE] not in lines:
                middle = pymupdf.Point((word[W_X0] + word[W_X1]) / 2, (word[W_Y0] + word[W_Y1]) / 2)
                height = word[W_Y1] - word[W_Y0]
                lines[word[W_LINE]] = Line([], *next(((y, size) for rect, y, size in spans if middle in rect),
                                                     (word[W_Y1] - height * .22, height * .75)))
            lines[word[W_LINE]].words.append(word)
        pages.append(Page(page.rect.height, page.rect.width, list(lines.values())))
    mark_margins(text, pages)
    return text, pages


def mark_margins(text: str, pages: list[Page]) -> None:
    """Find running heads and page numbers: near the edge, and without digits the same on several pages."""

    def key(line):
        return re.sub(r"[\d\W]+", "", text[line.words[0][W_POS0]:line.words[-1][W_POS1]])
    edge = [line for page in pages for line in page.lines if not .09 < line.baseline / page.height < .93]
    often = Counter(key(line) for line in edge)
    for line in edge:
        line.margin = not key(line) or often[key(line)] > 2


def words_in(page: Page, x0: float, top: float, x1: float, bottom: float) -> list[Line]:
    """Parts of lines with their baseline inside the rectangle."""

    found = []
    for line in page.lines:
        if not line.margin and top - SLACK <= line.baseline <= bottom + SLACK:
            words = [w for w in line.words if x0 - SLACK <= (w[W_X0] + w[W_X1]) / 2 <= x1 + SLACK]
            if words:
                found.append(Line(words, line.baseline, line.size))
    return found


def locate(text: str, page: Page, rect: tuple[int, int, int, int], starts=True, ends=True) -> Passage | None:
    """Passage for one rectangle of MAXQDA (y from the bottom of the page).

    Args:
        starts: False for the rest of a passage from the page before
        ends: False when the passage goes on on the next page
    """

    x0, y0, x1, y1 = rect
    lines = words_in(page, x0, page.height - y1, x1, page.height - y0)
    if not lines:
        return None
    middle = page.width / 2
    left = [line for line in lines if line.x1 < middle + SLACK]
    right = [line for line in lines if line.x0 > middle - SLACK]
    columns = x0 < middle < x1 and len(left) > 1 and len(right) > 1 and len(left) + len(right) > .8 * len(lines)
    main = page.main_text()
    if starts and not ends:
        if columns or y1 - y0 > .8 * page.height:  # the rectangle holds the header, the start is unknown
            foot = main[-1]
            return Passage(sentence_start(text, main[0].words[0][W_POS0], foot), foot.words[-1][W_POS1], sure=False)
    elif ends and not starts:
        if columns:  # further than the left column would be down to the foot of the page
            if y1 - y0 > .8 * page.height:
                return Passage(main[0].words[0][W_POS0], sentence_end(text, right[0], right[-1]), sure=False)
            lines = left
    elif columns:
        foot = max(left, key=lambda line: line.baseline)
        head = min(right, key=lambda line: line.baseline)
        last = max(right, key=lambda line: line.words[-1][W_POS1])
        return Passage(sentence_start(text, min(line.words[0][W_POS0] for line in left), foot),
                       sentence_end(text, head, last), sure=False)
    first = min(lines, key=lambda line: line.words[0][W_POS0])
    last = max(lines, key=lambda line: line.words[-1][W_POS1])
    pos0, pos1 = first.words[0][W_POS0], last.words[-1][W_POS1]
    if first is last and starts and ends:
        return Passage(pos0, pos1)  # one line: the rectangle is exact
    return Passage(trim_start(text, first) if starts else pos0, trim_end(text, last) if ends else pos1)


SENTENCE_END = re.compile(r"[a-zß0-9)\]”\"][.?!][”\")]?(?=\s+[“\"(]?[A-ZÄÖÜ])")


def trim_start(text: str, line: Line) -> int:
    """First start of a sentence in the first line of a passage, or the start of the line."""

    pos0, pos1 = line.words[0][W_POS0], line.words[-1][W_POS1]
    if text[:pos0].endswith("\n") or SENTENCE_END.search(text, max(0, pos0 - 4), pos0 + 2):
        return pos0  # a paragraph or a sentence starts with the line
    match = SENTENCE_END.search(text, pos0, pos1)
    return after_space(text, match.end()) if match else pos0


def trim_end(text: str, line: Line) -> int:
    """Last end of a sentence in the last line of a passage, or the end of the line."""

    pos0, pos1 = line.words[0][W_POS0], line.words[-1][W_POS1]
    if text[pos1:].startswith("\n"):
        return pos1  # end of a paragraph
    ends = [match.end() for match in SENTENCE_END.finditer(text, pos0, pos1 + 3) if match.end() <= pos1]
    return ends[-1] if ends else pos1


def after_space(text: str, position: int) -> int:
    while text[position:position + 1].isspace():
        position += 1
    return position


def sentence_start(text: str, first: int, foot: Line) -> int:
    """Start of the sentence that is still running at the end of the line "foot"."""

    start = first
    for match in SENTENCE_END.finditer(text, first, foot.words[-1][W_POS1]):
        start = after_space(text, match.end())
    return start


def sentence_end(text: str, head: Line, last: Line) -> int:
    """End of the sentence that is running at the start of the line "head"."""

    match = SENTENCE_END.search(text, head.words[0][W_POS0], last.words[-1][W_POS1] + 3)
    return match.end() if match else last.words[-1][W_POS1]


def stamp(element) -> str:
    return (element.get('creationDateTime') or element.get('modifiedDateTime') or "").replace('T', ' ').replace('Z', '')


class Importer:
    def __init__(self, qdpx: Path, target: Path):
        self.zip = zipfile.ZipFile(qdpx)
        name = next(n for n in self.zip.namelist() if n.endswith('.qde'))
        self.root = etree.fromstring(self.zip.read(name), etree.XMLParser(resolve_entities=False, no_network=True,
                                                                          huge_tree=True))
        self.target = target
        self.users = {u.get('guid'): u.get('name') for u in self.root.iter(NS + 'User')}
        self.owner = next(iter(self.users.values()), "default")
        self.codes: dict[str, int] = {}
        self.fids: dict[str, int] = {}
        self.check: list[str] = []
        self.counts = {'codes': 0, 'PDFs': 0, 'text codings': 0, 'areas': 0, 'continued on the next page': 0}

    def run(self) -> None:
        for folder in ('documents', 'images', 'audio', 'video'):
            (self.target / folder).mkdir(parents=True)
        shutil.copy(FIXTURE, self.target / 'data.qda')
        self.conn = sqlite3.connect(self.target / 'data.qda')
        with self.conn:
            self.conn.execute("update project set codername=?, memo=?, date=?",
                              [self.owner, self.root.findtext(NS + 'Description') or "", self.root.get('modifiedDateTime',
                               "").replace('T', ' ').replace('Z', '')])
            self.conn.execute("insert or ignore into coder_names (name) values (?)", [self.owner])
            for code in self.root.iterfind(f'{NS}CodeBook/{NS}Codes/{NS}Code'):
                self.add_code(code, None)
            for source in self.root.iterfind(f'{NS}Sources/*'):
                if source.tag != NS + 'PDFSource':
                    raise SystemExit(f"Only PDFs are supported, not {etree.QName(source).localname}")
                self.add_pdf(source)
            self.add_groups()
        self.conn.close()

    def free_name(self, table: str, name: str) -> str:
        stem, dot, suffix = name.rpartition('.') if table == 'source' else (name, "", "")
        candidate, n = name, 1
        while self.conn.execute(f"select 1 from {table} where name=?", [candidate]).fetchone():
            n += 1
            candidate = f"{stem}_{n}{dot}{suffix}"
        return candidate

    def add_code(self, code, parent: int | None) -> None:
        name = self.free_name('code_name', code.get('name'))
        if name != code.get('name'):
            self.check.append(f"Code name exists twice, the second one is now: {name}")
        self.codes[code.get('guid')] = cid = self.conn.execute(
            "insert into code_name (name, memo, owner, date, color, supercid) values (?,?,?,?,?,?)",
            [name, code.findtext(NS + 'Description') or "", self.owner, self.root.get('modifiedDateTime', "").replace(
                'T', ' ').replace('Z', ''), color_matcher(code.get('color') or ""), parent]).lastrowid
        self.counts['codes'] += 1
        for child in code.iterfind(NS + 'Code'):
            self.add_code(child, cid)

    def add_pdf(self, source) -> None:
        name = "".join('_' if c in '\\/:*?"<>|' else c for c in source.get('name'))
        name = self.free_name('source', name if name.lower().endswith('.pdf') else f"{name}.pdf")
        wanted = PurePosixPath(source.get('path')).name
        data = self.zip.read(next(n for n in self.zip.namelist() if PurePosixPath(n).name == wanted))
        (self.target / 'documents' / name).write_bytes(data)
        with pymupdf.open(stream=data, filetype='pdf') as doc:
            text, pages = read_pages(doc)
        self.fids[source.get('guid')] = fid = self.conn.execute(
            "insert into source (name, fulltext, mediapath, memo, owner, date) values (?,?,?,?,?,?)",
            [name, text, f"/docs/{name}", source.findtext(NS + 'Description') or "", self.owner, stamp(source)]).lastrowid
        self.counts['PDFs'] += 1
        if not text.strip():
            self.check.append(f"{name}: no text in this PDF (a scan?)")
        selections = source.findall(NS + 'PDFSelection')
        keys = [(stamp(s), [r.get('targetGUID') for r in s.iter(NS + 'CodeRef')], int(s.get('page'))) for s in selections]
        ctids: list[int] = []
        for i, selection in enumerate(selections):
            date, guids, number = keys[i]
            rect = _, y0, _, y1 = tuple(int(selection.get(k)) for k in ('firstX', 'firstY', 'secondX', 'secondY'))
            memo = selection.findtext(NS + 'Description') or ""
            owner = self.users.get(selection.get('creatingUser'), self.owner)
            goes_on = bool(ctids) and keys[i - 1] == (date, guids, number - 1)
            passage = None if y0 > y1 else locate(text, pages[number], rect, starts=not goes_on,
                                                  ends=keys[i + 1:i + 2] != [(date, guids, number + 1)])
            if passage is None:
                ctids = []
                for guid in guids:
                    self.add_area(fid, self.codes[guid], pages[number], number, rect, memo, owner, date)
                if y0 <= y1:
                    self.check.append(f"{name}, page {number + 1}: no text found, imported as an area")
            elif goes_on:
                for ctid in ctids:
                    self.extend(ctid, text, passage, name, number)
            else:
                ctids = [self.add_text(fid, self.codes[guid], text, passage, memo, owner, date, name, number)
                         for guid in guids]

    def add_area(self, fid, cid, page, number, rect, memo, owner, date) -> None:
        x0, y0, x1, y1 = rect
        top, bottom = sorted((page.height - y0, page.height - y1))
        self.conn.execute("insert into code_image (id, x1, y1, width, height, cid, memo, date, owner, pdf_page) "
                          "values (?,?,?,?,?,?,?,?,?,?)", [fid, min(x0, x1), round(top), abs(x1 - x0), round(bottom - top),
                                                           cid, memo, date, owner, number])
        self.counts['areas'] += 1

    def add_text(self, fid, cid, text, passage, memo, owner, date, name, number) -> int:
        if not passage.sure:
            memo = f"{memo}\n{CHECK}".strip()
            self.note_check(name, number, cid)
        self.counts['text codings'] += 1
        return self.conn.execute(
            "insert into code_text (cid, fid, seltext, pos0, pos1, owner, date, memo) values (?,?,?,?,?,?,?,?)",
            [cid, fid, text[passage.pos0:passage.pos1], passage.pos0, passage.pos1, owner, date, memo]).lastrowid

    def extend(self, ctid, text, passage, name, number) -> None:
        cid, pos0, memo = self.conn.execute("select cid, pos0, memo from code_text where ctid=?", [ctid]).fetchone()
        if not passage.sure and CHECK not in memo:
            memo = f"{memo}\n{CHECK}".strip()
            self.note_check(name, number, cid)
        self.conn.execute("update code_text set pos1=?, seltext=?, memo=? where ctid=?",
                          [passage.pos1, text[pos0:passage.pos1], memo, ctid])
        self.counts['continued on the next page'] += 1

    def note_check(self, name, number, cid) -> None:
        code = self.conn.execute("select name from code_name where cid=?", [cid]).fetchone()[0]
        self.check.append(f"{name}, page {number + 1}: {code}")

    def add_groups(self) -> None:
        """Document groups become a file attribute."""

        groups = {m.get('targetGUID'): s.get('name') for s in self.root.iterfind(f'{NS}Sets/{NS}Set')
                  for m in s.iterfind(NS + 'MemberSource')}
        if not groups:
            return
        date = self.root.get('modifiedDateTime', "").replace('T', ' ').replace('Z', '')
        self.conn.execute("insert into attribute_type (name, date, owner, memo, caseOrFile, valuetype) "
                          "values (?,?,?,'','file','character')", [GROUP, date, self.owner])
        self.conn.executemany("insert into attribute (name, attr_type, value, id, date, owner) values (?,'file',?,?,?,?)",
                              [[GROUP, groups.get(guid, ""), fid, date, self.owner] for guid, fid in self.fids.items()])


def main() -> int:
    parser = argparse.ArgumentParser(description="Import a MAXQDA project with PDFs into a new QualCoder project")
    parser.add_argument("qdpx", type=Path)
    parser.add_argument("target", type=Path, help="folder of the new project, ends with .qda")
    args = parser.parse_args()
    if args.target.exists() or args.target.suffix != '.qda':
        print(f"{args.target} exists already or does not end with .qda")
        return 1
    importer = Importer(args.qdpx, args.target)
    importer.run()
    for label, count in importer.counts.items():
        print(f"{count:6} {label}")
    print(f"\nTo check ({len(importer.check)}):")
    for line in importer.check:
        print(f"  {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
