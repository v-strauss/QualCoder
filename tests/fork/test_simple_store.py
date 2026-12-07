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

"""Data of the simple look (SIM-03 to SIM-08)."""

import pytest

from qualcoder.simple.store import NameTaken, NewSource, Store, from_qt, qt_length


@pytest.fixture
def store(rel_project):
    return Store(rel_project[1], 'tester')


def ids_of(store, *names):
    return [next(c.cid for c in store.codes() if c.name == name) for name in names]


def test_positions_count_like_qt():
    text = "a😀b"
    assert qt_length(text) == 4
    assert [from_qt(text, n) for n in (0, 1, 3, 4)] == [0, 1, 2, 3]


def test_a_code_is_made_once_and_gets_a_color_of_its_own(store):
    first, second = store.create_code("  Neuer   Code "), store.create_code("Noch einer")
    assert store.create_code("neuer code") == first
    assert store.code(first).name == "Neuer Code"
    assert store.code(first).color != store.code(second).color


def test_code_a_passage_once_and_take_it_back(store, rel_project):
    fid = rel_project[2]['interview1.txt']
    cid = store.create_code("Neu")
    ctid = store.code_text(cid, fid, 0, 4, "Weil")
    assert store.code_text(cid, fid, 0, 4, "Weil") is None
    removed = store.remove_coding('ctid', ctid)
    assert store.codings(cid=cid) == []
    store.restore_coding(removed)
    assert [(c.id, c.text) for c in store.codings(cid=cid)] == [(ctid, "Weil")]


def test_an_area_keeps_its_page(store, rel_project):
    cid = store.create_code("Neu")
    store.code_area(cid, rel_project[2]['photo.png'], 2, (1.4, 2.6, 30, 0.2))
    coding = store.codings(cid=cid)[0]
    assert (coding.page, coding.rect) == (2, (1, 3, 30, 1))


def test_topics_hold_codes_and_topics(store):
    cid = store.create_code("Neu")
    above = store.create_topic("Oben")
    below = store.create_topic("Unten", [cid], parent=above)
    assert store.code(cid).catid == below
    assert not store.move_topic(above, below)  # would lie in itself
    store.delete_topic(below)
    assert store.code(cid).catid == above
    store.move_codes([cid], None)
    assert store.code(cid).catid is None


def test_names_stay_unique(store):
    a, b = store.create_code("Eins"), store.create_code("Zwei")
    with pytest.raises(NameTaken) as taken:
        store.rename_code(b, "Eins")
    assert taken.value.item == a


def test_merging_keeps_passages_and_relations(store, model, rel_project):
    old, new, other = ids_of(store, 'Zeitdruck', 'Intransparenz', 'Rückzug')
    rtid = model.create_type("führt zu", roles=["Ursache", "Wirkung"])
    relid = model.create_relation(rtid, members=[("Ursache", 'code', old), ("Wirkung", 'code', other)])
    store.set_memo('code', old, "Notiz")
    before = len(store.codings(cid=old)) + len(store.codings(cid=new))
    store.merge_codes(old, new)
    assert store.code(old) is None
    assert store.code(new).memo == "Notiz"
    assert len(store.codings(cid=new)) == before
    assert {m.item_id for m in model.get_relation(relid).members} == {new, other}


def test_a_code_merged_into_one_below_it_leaves_no_circle(store, rel_project):
    conn = rel_project[1]
    top, below = store.create_code("Oben"), store.create_code("Unten")
    conn.execute("UPDATE code_name SET supercid = ? WHERE cid = ?", [top, below])
    conn.commit()
    store.merge_codes(top, below)
    assert store.code(below).supercid is None


def test_codings_follow_an_edited_text(store, rel_project):
    ids = rel_project[2]
    fid = ids['interview1.txt']
    text = store.text(fid)
    store.edit_text(fid, "😀 Vorweg. " + text.replace("vertrau ich denen nicht mehr. ", ""))
    found = {c.id: c for c in store.codings(fid=fid)}
    assert ids['ct_vertrauen'] not in found  # its words are gone
    now = store.text(fid)
    for coding in found.values():
        assert now[from_qt(now, coding.pos0):from_qt(now, coding.pos1)] == coding.text
    assert found[ids['ct_zeitdruck']].text == "Zeitdruck ist enorm"


def test_deleting_a_source_takes_its_file_and_codings(store, rel_project):
    project, conn, _ = rel_project
    file = project / "images" / "neu.png"
    file.write_bytes(b"x")
    fid = store.add_source(NewSource("neu.png", None, "/images/neu.png"))
    store.code_area(store.create_code("Neu"), fid, None, (0, 0, 5, 5))
    store.delete_source(fid, project)
    assert not file.exists()
    assert store.source(fid) is None
    assert conn.execute("SELECT count(*) FROM code_image WHERE id = ?", [fid]).fetchone()[0] == 0


def test_search_finds_names_and_texts(store):
    assert [s.name for s in store.sources("ohne begründung")] == ["interview2.txt"]
    assert [s.name for s in store.sources("photo")] == ["photo.png"]


def test_the_map_forgets_what_is_deleted(store):
    cid = store.create_code("Neu")
    store.set_places({('code', cid): (10, 20)})
    note = store.save_note(None, "Merken", (5, 5))
    assert store.places()['code', cid] == (10, 20)
    assert store.map_notes() == {note: "Merken"}
    store.delete_code(cid)
    store.save_note(note, "")  # an empty note is removed
    assert store.places() == {}
    assert store.map_notes() == {}
