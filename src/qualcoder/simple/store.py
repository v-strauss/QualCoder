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

"""Everything the simple look reads from and writes to the library (SIM-04 to SIM-08).

The tables are QualCoder's own, so the full look shows the same data: a topic is a category, a
passage is a text or image coding. Relations stay with RelationsModel. Views never use SQL.

Positions in texts count as QTextDocument counts (UTF-16 units), positions in PDFs count
characters of the stored text; QualCoder does the same."""

import datetime
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import diff_match_patch

from ..design import tokens as t
from ..relations import hooks
from ..relations.model import source_kind
from ..relations.text_anchor import locate

MEMO_TABLES = {'source': ('source', 'id'), 'code': ('code_name', 'cid'), 'category': ('code_cat', 'catid'),
               'ctid': ('code_text', 'ctid'), 'imid': ('code_image', 'imid'), 'relation': ('relation', 'relid')}
CODING_COLUMNS = {'ctid': "ctid, cid, fid, seltext, pos0, pos1, owner, date, memo, avid, important",
                  'imid': "imid, id, x1, y1, width, height, cid, memo, date, owner, important, pdf_page"}


class NameTaken(Exception):
    """Another source, code or topic has this name. item is its id."""

    def __init__(self, name: str, item: int):
        super().__init__(name)
        self.name, self.item = name, item


@dataclass(frozen=True)
class Source:
    fid: int
    name: str
    kind: str  # text, pdf, image, audio, video
    mediapath: str
    memo: str
    date: str
    codings: int


@dataclass(frozen=True)
class Code:
    cid: int
    name: str
    color: str
    catid: int | None
    supercid: int | None
    memo: str
    codings: int
    used: str  # date of the newest coding, otherwise of the code


@dataclass(frozen=True)
class Topic:
    catid: int
    name: str
    supercatid: int | None
    memo: str


@dataclass(frozen=True)
class Coding:
    """A coded passage (kind ctid) or area (kind imid)."""
    kind: str
    id: int
    cid: int
    fid: int
    source: str
    text: str
    pos0: int
    pos1: int
    page: int | None
    rect: tuple[int, int, int, int] | None  # x, y, width, height
    memo: str
    date: str

    @property
    def key(self) -> tuple[str, int]:
        return self.kind, self.id


@dataclass(frozen=True)
class NewSource:
    """What becomes a source."""
    name: str
    text: str | None
    mediapath: str | None = None
    memo: str = ""


def qt_length(text: str) -> int:
    return len(text) + sum(ch > '￿' for ch in text)


def from_qt(text: str, position: int) -> int:
    """Position in UTF-16 units as position in a Python string."""

    if text.isascii():
        return position
    return len(text.encode('utf-16-le')[:2 * position].decode('utf-16-le', 'ignore'))


class Store:
    def __init__(self, conn: sqlite3.Connection, owner: str):
        self.conn, self.owner = conn, owner

    @staticmethod
    def now() -> str:
        return datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")

    @contextmanager
    def write(self) -> Iterator[sqlite3.Cursor]:
        """One step: everything or nothing."""

        try:
            yield self.conn.cursor()
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def _one(self, sql: str, params=()):
        return self.conn.execute(sql, params).fetchone()

    # ---- sources ---------------------------------------------------------------------------

    def sources(self, search: str = "") -> list[Source]:
        """Newest first; with a search those that hold all words in the name, the note or the text."""

        rows = self.conn.execute("""SELECT s.id, s.name, ifnull(s.mediapath, ''), ifnull(s.memo, ''), ifnull(s.date, ''),
            (SELECT count(*) FROM code_text WHERE fid = s.id) + (SELECT count(*) FROM code_image WHERE id = s.id)
            + (SELECT count(*) FROM code_av WHERE id = s.id) FROM source s ORDER BY s.date DESC, s.id DESC""").fetchall()
        words = search.casefold().split()
        result = []
        for fid, name, mediapath, memo, date, codings in rows:
            if words:
                found = f"{name}\n{memo}".casefold()
                if not all(word in found for word in words):
                    found += (self.text(fid)).casefold()
                    if not all(word in found for word in words):
                        continue
            result.append(Source(fid, name, source_kind(mediapath), mediapath, memo, date, codings))
        return result

    def source(self, fid: int) -> Source | None:
        row = self._one("SELECT id, name, ifnull(mediapath, ''), ifnull(memo, ''), ifnull(date, '') FROM source "
                        "WHERE id = ?", [fid])
        return None if row is None else Source(row[0], row[1], source_kind(row[2]), *row[2:], 0)

    def text(self, fid: int) -> str:
        row = self._one("SELECT ifnull(fulltext, '') FROM source WHERE id = ?", [fid])
        return row[0] if row else ""

    def free_name(self, name: str) -> str:
        """The name, or the name with a number when a source has it already."""

        taken = {r[0].casefold() for r in self.conn.execute("SELECT name FROM source")}
        path, result, number = Path(name), name, 1
        suffix = path.suffix if 1 < len(path.suffix) <= 5 and " " not in path.suffix else ""
        stem = name[:len(name) - len(suffix)]
        while result.casefold() in taken:
            number += 1
            result = f"{stem} {number}{suffix}"
        return result

    def add_source(self, new: NewSource) -> int:
        now = self.now()
        with self.write() as cur:
            cur.execute("INSERT INTO source (name, fulltext, mediapath, memo, owner, date) VALUES (?,?,?,?,?,?)",
                        [new.name, new.text, new.mediapath, new.memo, self.owner, now])
            fid = cur.lastrowid
            cur.execute("INSERT INTO attribute (name, attr_type, value, id, date, owner) SELECT name, 'file', '', ?, ?, ? "
                        "FROM attribute_type WHERE caseOrFile = 'file'", [fid, now, self.owner])
        return fid

    def rename_source(self, fid: int, name: str) -> None:
        """QualCoder finds files through mediapath, so the name is free."""

        self._rename('source', 'id', fid, name)

    def delete_source(self, fid: int, project: Path) -> None:
        """Remove a source with its codings and its file. A linked file outside the library stays."""

        mediapath = self._one("SELECT ifnull(mediapath, '') FROM source WHERE id = ?", [fid])[0]
        with self.write() as cur:
            cur.execute("UPDATE code_text SET avid = NULL WHERE avid IN (SELECT avid FROM code_av WHERE id = ?)", [fid])
            for table, column in (('code_text', 'fid'), ('code_image', 'id'), ('code_av', 'id'), ('annotation', 'fid'),
                                  ('case_text', 'fid'), ('source', 'id')):
                cur.execute(f"DELETE FROM {table} WHERE {column} = ?", [fid])
            cur.execute("DELETE FROM attribute WHERE attr_type = 'file' AND id = ?", [fid])
            cur.execute("UPDATE source SET av_text_id = NULL WHERE av_text_id = ?", [fid])
        if mediapath.startswith("/"):
            file = media_file(project, mediapath)
            if file is not None:
                file.unlink(missing_ok=True)

    def edit_text(self, fid: int, text: str) -> None:
        """Store a changed text; codings move with their words, and go when their words are gone.
        Passages of relations follow through the trigger of level 2."""

        old = self.text(fid)
        if text == old:
            return
        dmp = diff_match_patch.diff_match_patch()
        dmp.Diff_Timeout = 2.0
        diffs = dmp.diff_main(old, text)
        with self.write() as cur:
            for table, key in (('code_text', 'ctid'), ('annotation', 'anid'), ('case_text', 'id')):
                for id_, pos0, pos1 in cur.execute(f"SELECT {key}, pos0, pos1 FROM {table} WHERE fid = ?",
                                                   [fid]).fetchall():
                    first, last = from_qt(old, pos0), from_qt(old, pos1)
                    new0, new1 = dmp.diff_xIndex(diffs, first), dmp.diff_xIndex(diffs, last)
                    if table == 'code_text' and old[first:last].strip():
                        found0, found1, _, unsure = locate(dmp, text, old[first:last], new0, new1)
                        if not unsure:
                            new0, new1 = found0, found1
                    if new1 <= new0 and pos1 > pos0:
                        cur.execute(f"DELETE FROM {table} WHERE {key} = ?", [id_])
                        continue
                    words = text[new0:new1]
                    new0, new1 = qt_length(text[:new0]), qt_length(text[:new1])
                    try:
                        cur.execute(f"UPDATE {table} SET pos0 = ?, pos1 = ? WHERE {key} = ?", [new0, new1, id_])
                        if table == 'code_text':
                            cur.execute("UPDATE code_text SET seltext = ? WHERE ctid = ?", [words, id_])
                    except sqlite3.IntegrityError:  # now the same passage as another one with this code
                        cur.execute(f"DELETE FROM {table} WHERE {key} = ?", [id_])
            cur.execute("UPDATE source SET fulltext = ? WHERE id = ?", [text, fid])

    # ---- notes -----------------------------------------------------------------------------

    def set_memo(self, kind: str, id_: int, text: str) -> None:
        table, key = MEMO_TABLES[kind]
        with self.write() as cur:
            cur.execute(f"UPDATE {table} SET memo = ? WHERE {key} = ?", [text, id_])

    # ---- codes and topics --------------------------------------------------------------------

    def codes(self) -> list[Code]:
        """All codes, the last used ones first."""

        return [Code(*r) for r in self.conn.execute("""
            WITH uses AS (SELECT cid, count(*) AS n, max(date) AS last FROM (SELECT cid, date FROM code_text
                UNION ALL SELECT cid, date FROM code_image UNION ALL SELECT cid, date FROM code_av) GROUP BY cid)
            SELECT c.cid, c.name, ifnull(c.color, ''), c.catid, c.supercid, ifnull(c.memo, ''), ifnull(u.n, 0),
                ifnull(u.last, ifnull(c.date, '')) AS used
            FROM code_name c LEFT JOIN uses u ON u.cid = c.cid ORDER BY used DESC, c.cid DESC""")]

    def code(self, cid: int) -> Code | None:
        return next((c for c in self.codes() if c.cid == cid), None)

    def topics(self) -> list[Topic]:
        return [Topic(*r) for r in self.conn.execute("SELECT catid, name, supercatid, ifnull(memo, '') FROM code_cat "
                                                     "ORDER BY name COLLATE NOCASE")]

    def topic(self, catid: int) -> Topic | None:
        return next((topic for topic in self.topics() if topic.catid == catid), None)

    def _find(self, table: str, key: str, name: str, without: int | None = None) -> int | None:
        wanted = name.casefold()
        return next((id_ for id_, other in self.conn.execute(f"SELECT {key}, name FROM {table}")
                     if other.casefold() == wanted and id_ != without), None)

    def _rename(self, table: str, key: str, id_: int, name: str) -> None:
        name = " ".join(name.split())
        if not name:
            return
        other = self._find(table, key, name, id_)
        if other is not None:
            raise NameTaken(name, other)
        with self.write() as cur:
            cur.execute(f"UPDATE {table} SET name = ? WHERE {key} = ?", [name, id_])

    def create_code(self, name: str, catid: int | None = None) -> int:
        """Make a code, or take the one that has this name already."""

        name = " ".join(name.split())
        existing = self._find('code_name', 'cid', name)
        if existing is not None:
            return existing
        used = [c.color for c in self.codes()]
        color = min(t.CODE_COLORS, key=used.count)
        with self.write() as cur:
            cur.execute("INSERT INTO code_name (name, memo, owner, date, catid, color) VALUES (?, '', ?, ?, ?, ?)",
                        [name, self.owner, self.now(), catid, color])
        return cur.lastrowid

    def rename_code(self, cid: int, name: str) -> None:
        self._rename('code_name', 'cid', cid, name)

    def set_color(self, cid: int, color: str) -> None:
        with self.write() as cur:
            cur.execute("UPDATE code_name SET color = ? WHERE cid = ?", [color, cid])

    def merge_codes(self, cid: int, into: int) -> None:
        """Give all passages, sub-codes and relations of a code to another one and remove it."""

        with self.write() as cur:
            old, new = self.code(cid), self.code(into)
            hooks.before_code_merge(cur, cid, into)
            for table in ('code_text', 'code_image', 'code_av'):  # only code_text knows duplicates
                cur.execute(f"UPDATE OR IGNORE {table} SET cid = ? WHERE cid = ?", [into, cid])
                cur.execute(f"DELETE FROM {table} WHERE cid = ?", [cid])
            parents = {c.cid: c.supercid for c in self.codes()}
            above = new.supercid
            while above is not None and above != cid:
                above = parents.get(above)
            if above == cid:  # a code goes into a code below it: that one takes its place
                cur.execute("UPDATE code_name SET supercid = ?, catid = ? WHERE cid = ?",
                            [old.supercid, old.catid, into])
            cur.execute("UPDATE code_name SET supercid = ?, catid = NULL WHERE supercid = ? AND cid != ?",
                        [into, cid, into])
            if old.memo.strip():
                cur.execute("UPDATE code_name SET memo = ? WHERE cid = ?", [f"{new.memo}\n\n{old.memo}".strip(), into])
            self._remove_code(cur, cid)

    def delete_code(self, cid: int) -> None:
        """Remove a code and its passages. Its sub-codes take its place."""

        with self.write() as cur:
            code = self.code(cid)
            cur.execute("UPDATE code_name SET supercid = ?, catid = ? WHERE supercid = ?",
                        [code.supercid, code.catid, cid])
            for table in ('code_text', 'code_image', 'code_av'):
                cur.execute(f"DELETE FROM {table} WHERE cid = ?", [cid])
            self._remove_code(cur, cid)

    @staticmethod
    def _remove_code(cur: sqlite3.Cursor, cid: int) -> None:
        cur.execute("DELETE FROM code_name WHERE cid = ?", [cid])
        cur.execute("DELETE FROM gr_cdct_text_item WHERE cid = ?", [cid])  # QualCoder's saved graphs
        for table in ('gr_cdct_line_item', 'gr_free_line_item'):
            cur.execute(f"DELETE FROM {table} WHERE fromcid = ? OR tocid = ?", [cid, cid])
        recent = cur.execute("SELECT ifnull(recently_used_codes, '') FROM project").fetchone()
        if recent and recent[0]:
            cur.execute("UPDATE project SET recently_used_codes = ?",
                        [" ".join(c for c in recent[0].split() if c != str(cid))])

    def create_topic(self, name: str, cids: list[int] = (), parent: int | None = None) -> int:
        """Make a topic for these codes, or take the one that has this name already."""

        name = " ".join(name.split())
        catid = self._find('code_cat', 'catid', name)
        with self.write() as cur:
            if catid is None:
                cur.execute("INSERT INTO code_cat (name, memo, owner, date, supercatid) VALUES (?, '', ?, ?, ?)",
                            [name, self.owner, self.now(), parent])
                catid = cur.lastrowid
            self._move(cur, cids, catid)
        return catid

    def rename_topic(self, catid: int, name: str) -> None:
        self._rename('code_cat', 'catid', catid, name)

    def move_codes(self, cids: list[int], catid: int | None) -> None:
        """Put codes into a topic, or into none. Their sub-codes come along."""

        with self.write() as cur:
            self._move(cur, cids, catid)

    @staticmethod
    def _move(cur: sqlite3.Cursor, cids, catid: int | None) -> None:
        for cid in cids:
            cur.execute("UPDATE code_name SET catid = ?, supercid = NULL WHERE cid = ?", [catid, cid])

    def move_topic(self, catid: int, parent: int | None) -> bool:
        """Put a topic into another one. Not possible into itself or a topic below it."""

        parents = {topic.catid: topic.supercatid for topic in self.topics()}
        above = parent
        while above is not None:
            if above == catid:
                return False
            above = parents.get(above)
        with self.write() as cur:
            cur.execute("UPDATE code_cat SET supercatid = ? WHERE catid = ?", [parent, catid])
        return True

    def delete_topic(self, catid: int) -> None:
        """Remove a topic. What is in it goes to the topic above."""

        with self.write() as cur:
            parent = self._one("SELECT supercatid FROM code_cat WHERE catid = ?", [catid])[0]
            cur.execute("UPDATE code_name SET catid = ? WHERE catid = ?", [parent, catid])
            cur.execute("UPDATE code_cat SET supercatid = ? WHERE supercatid = ?", [parent, catid])
            cur.execute("DELETE FROM code_cat WHERE catid = ?", [catid])
            cur.execute("DELETE FROM gr_cdct_text_item WHERE catid = ?", [catid])
            for table in ('gr_cdct_line_item', 'gr_free_line_item'):
                cur.execute(f"DELETE FROM {table} WHERE fromcatid = ? OR tocatid = ?", [catid, catid])

    # ---- passages --------------------------------------------------------------------------

    def codings(self, fid: int | None = None, cid: int | None = None) -> list[Coding]:
        """Coded passages and areas of a source or a code, the newest first."""

        where, value = ("{0}.cid = ?", cid) if fid is None else ("s.id = ?", fid)
        rows = self.conn.execute(f"""
            SELECT 'ctid', k.ctid, k.cid, s.id, s.name, ifnull(k.seltext, ''), k.pos0, k.pos1, NULL, NULL, NULL, NULL,
                NULL, ifnull(k.memo, ''), ifnull(k.date, '') AS made, 0
            FROM code_text k JOIN source s ON s.id = k.fid WHERE {where.format('k')}
            UNION ALL SELECT 'imid', k.imid, k.cid, s.id, s.name, '', 0, 0, k.pdf_page, k.x1, k.y1, k.width,
                k.height, ifnull(k.memo, ''), ifnull(k.date, '') AS made, 1
            FROM code_image k JOIN source s ON s.id = k.id WHERE {where.format('k')}
            ORDER BY made DESC, 2 DESC""", [value, value]).fetchall()
        return [Coding(*r[:9], tuple(r[9:13]) if r[15] else None, r[13], r[14]) for r in rows]

    def code_text(self, cid: int, fid: int, pos0: int, pos1: int, text: str) -> int | None:
        """Give a passage a code; None when it has it already."""

        with self.write() as cur:
            if cur.execute("SELECT 1 FROM code_text WHERE cid = ? AND fid = ? AND pos0 = ? AND pos1 = ?",
                           [cid, fid, pos0, pos1]).fetchone():
                return None
            cur.execute("INSERT INTO code_text (cid, fid, seltext, pos0, pos1, owner, memo, date) "
                        "VALUES (?,?,?,?,?,?,'',?)", [cid, fid, text, pos0, pos1, self.owner, self.now()])
        return cur.lastrowid

    def code_area(self, cid: int, fid: int, page: int | None, rect: tuple[float, float, float, float]) -> int:
        """Give an area a code. page: of a PDF, counted from 0; None for an image."""

        x, y, width, height = (round(value) for value in rect)
        with self.write() as cur:
            cur.execute("INSERT INTO code_image (id, x1, y1, width, height, cid, memo, date, owner, pdf_page) "
                        "VALUES (?,?,?,?,?,?,'',?,?,?)",
                        [fid, x, y, max(1, width), max(1, height), cid, self.now(), self.owner, page])
        return cur.lastrowid

    def remove_coding(self, kind: str, id_: int) -> tuple:
        """Take a code from a passage. Returns what restore_coding() needs."""

        table, _ = MEMO_TABLES[kind]
        with self.write() as cur:
            row = cur.execute(f"SELECT {CODING_COLUMNS[kind]} FROM {table} WHERE {kind} = ?", [id_]).fetchone()
            members = cur.execute("SELECT relid, roleid, item_type, item_id, owner, date FROM relation_member "
                                  "WHERE item_type = ? AND item_id = ?", [kind, id_]).fetchall()
            cur.execute(f"DELETE FROM {table} WHERE {kind} = ?", [id_])
        return kind, row, members

    def restore_coding(self, removed: tuple) -> None:
        kind, row, members = removed
        table, _ = MEMO_TABLES[kind]
        with self.write() as cur:
            places = ",".join("?" * len(row))
            cur.execute(f"INSERT OR IGNORE INTO {table} ({CODING_COLUMNS[kind]}) VALUES ({places})", row)
            cur.executemany("INSERT OR IGNORE INTO relation_member (relid, roleid, item_type, item_id, owner, date) "
                            "VALUES (?,?,?,?,?,?)", members)

    # ---- map (SIM-07, SIM-08) ----------------------------------------------------------------

    def places(self) -> dict[tuple[str, int], tuple[float, float]]:
        return {(kind, id_): (x, y)
                for kind, id_, x, y in self.conn.execute("SELECT item_type, item_id, x, y FROM map_place")}

    def set_places(self, places: dict[tuple[str, int], tuple[float, float]]) -> None:
        with self.write() as cur:
            cur.executemany("INSERT INTO map_place (item_type, item_id, x, y) VALUES (?,?,?,?) "
                            "ON CONFLICT (item_type, item_id) DO UPDATE SET x = excluded.x, y = excluded.y",
                            [(*node, x, y) for node, (x, y) in places.items()])

    def take_from_map(self, node: tuple[str, int]) -> None:
        with self.write() as cur:
            cur.execute("DELETE FROM map_place WHERE item_type = ? AND item_id = ?", node)

    def map_notes(self) -> dict[int, str]:
        return dict(self.conn.execute("SELECT noteid, text FROM map_note"))

    def save_note(self, noteid: int | None, text: str, place: tuple[float, float] | None = None) -> int | None:
        """Make or change a free note. An empty note is removed."""

        text = text.strip()
        with self.write() as cur:
            if not text:
                cur.execute("DELETE FROM map_note WHERE noteid = ?", [noteid])
                return None
            if noteid is None:
                cur.execute("INSERT INTO map_note (text, owner, date) VALUES (?,?,?)", [text, self.owner, self.now()])
                noteid = cur.lastrowid
                cur.execute("INSERT INTO map_place VALUES ('note', ?, ?, ?)", [noteid, *place])
            else:
                cur.execute("UPDATE map_note SET text = ? WHERE noteid = ?", [text, noteid])
        return noteid


def media_file(project: Path, mediapath: str) -> Path | None:
    """File of a source: inside the library (/docs/…, /images/…) or linked (docs:/Users/…)."""

    if not mediapath:
        return None
    if not mediapath.startswith("/"):
        return Path(mediapath.split(":", 1)[-1])
    folder, _, name = mediapath[1:].partition("/")
    folder = (project / {'docs': 'documents'}.get(folder, folder)).resolve()
    file = (folder / name).resolve()
    return file if folder in file.parents else None
