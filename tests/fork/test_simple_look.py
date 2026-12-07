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

"""The simple look as a whole (SIM-01, SIM-02, SIM-04 to SIM-10), driven through its window."""

import shutil
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pymupdf
import pytest
from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from qualcoder import fork_migrations, simple
from qualcoder.simple import library, parts
from qualcoder.simple import window as simple_window
from qualcoder.simple.details import sentence
from qualcoder.simple.viewers import Selection

TEXT = "Pflege 😀\n\nAuf der Schicht fehlen zwei Leute. Man rennt von Zimmer zu Zimmer."


@pytest.fixture
def full(headless_main_window, test_home):
    """QualCoder's window as gui() makes it, with no library and no choice of a look yet."""

    def clean():
        shutil.rmtree(test_home / "QualCoder Library.qda", ignore_errors=True)
        (test_home / ".qualcoder" / "fork_layout.ini").unlink(missing_ok=True)

    library.settings(headless_main_window.app).clear()
    clean()
    simple.choose(headless_main_window.app)
    yield headless_main_window
    window = headless_main_window.look.simple
    if window is not None:
        QtWidgets.QApplication.sendPostedEvents()
        window.hide()
        window.deleteLater()
    if headless_main_window.app.conn is not None:
        headless_main_window.close_project()
    library.settings(headless_main_window.app).clear()
    clean()


@pytest.fixture
def win(full, qtbot):
    assert simple.start(full, "last|/somewhere.qda") is None
    full.look.simple.resize(1200, 800)
    return full.look.simple


def add(win, qtbot, *items):
    win.add_items(list(items))
    qtbot.waitUntil(lambda: win._bringer is None, timeout=10000)


def code(win, words, name):
    text = win.store.text(win.page_reader.fid)
    start = text.index(words)
    pos0 = start + sum(ch > '￿' for ch in text[:start])
    popup = win.page_reader.offer_codes(Selection(pos0, pos0 + len(words), words, None, None), QtCore.QPoint(50, 50))
    QTest.keyClicks(popup.field, name)
    QTest.keyClick(popup.field, Qt.Key.Key_Return)


def coded(win, qtbot):
    add(win, qtbot, TEXT)
    code(win, "fehlen zwei Leute", "Too few people")
    code(win, "rennt von Zimmer", "Haste")
    return {c.name: ('code', c.cid) for c in win.store.codes()}


# ---- start and library -----------------------------------------------------------------------

def test_the_first_start_shows_an_empty_library(win, full, test_home):
    assert win.isVisible() and full.look.front is win
    assert Path(full.app.project_path) == test_home / "QualCoder Library.qda"
    assert win.store.sources() == []
    assert len(list((test_home / "QualCoder Library.qda" / "backups").iterdir())) == 1


def test_the_chosen_look_comes_back(win, full):
    win.show_full()
    assert full.isVisible() and not win.isVisible()
    assert full.look.front is full
    simple.choose(full.app)
    assert simple.start(full, "last|/somewhere.qda") == "last|/somewhere.qda"
    assert full.look.show_simple() and win.isVisible()
    simple.choose(full.app)
    assert full.app.start_simple


def test_only_ten_copies_are_kept(win, full):
    folder = Path(full.app.project_path)
    for day in range(10, 25):
        (folder / "backups" / f"data 2020-01-{day}.qda").write_bytes(b"")
    library.back_up(full.app.conn, folder, always=True)
    assert len(list((folder / "backups").iterdir())) == library.KEPT_COPIES
    newest = max((folder / "backups").iterdir())
    copy = sqlite3.connect(newest)
    assert copy.execute("SELECT count(*) FROM project").fetchone()[0] == 1
    copy.close()


def test_a_project_comes_into_the_library_once(win, full, qtbot, tmp_path, empty_project_copier, project_filler):
    project = empty_project_copier(tmp_path, "Arbeit")
    conn = sqlite3.connect(project / "data.qda")
    project_filler(conn)
    assert fork_migrations.run_migrations(conn, str(project), make_backup=False)
    conn.close()
    (project / "images" / "photo.png").write_bytes(b"x")
    (project / "audio" / "talk.mp3").write_bytes(b"x")
    before = (project / "data.qda").read_bytes()
    with patch.object(simple_window, 'ask', return_value=True):
        add(win, qtbot, project)
        counts = len(win.store.sources()), len(win.store.codes()), len(win.store.topics())
        add(win, qtbot, project)
    assert counts == (4, 5, 4)
    assert (len(win.store.sources()), len(win.store.codes()), len(win.store.topics())) == counts
    assert (project / "data.qda").read_bytes() == before


# ---- reading and coding ------------------------------------------------------------------------

def test_what_is_dropped_opens_and_is_coded_at_once(win, qtbot):
    nodes = coded(win, qtbot)
    assert win.pages.currentWidget() is win.page_reader
    assert set(nodes) == {"Too few people", "Haste"}
    assert [c.text for c in win.store.codings(fid=win.page_reader.fid)] == ["rennt von Zimmer", "fehlen zwei Leute"]
    code(win, "Auf der Schicht", "hast")  # the beginning of a name is enough
    assert len(win.store.codes()) == 2
    assert win.store.code(nodes["Haste"][1]).codings == 2


def test_selecting_with_the_mouse_offers_codes(win, qtbot):
    add(win, qtbot, TEXT)
    view = win.page_reader.text_view
    cursor = view.textCursor()
    start = view.toPlainText().index("Auf der") + 1  # the emoji counts twice in Qt
    points = []
    for position in (start, start + len("Auf der Schicht")):
        cursor.setPosition(position)
        points.append(view.cursorRect(cursor).center())
    selected = []
    view.selected.disconnect()
    view.selected.connect(lambda selection, _: selected.append(selection))
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, pos=points[0])
    QtWidgets.QApplication.sendEvent(view.viewport(), QtGui.QMouseEvent(
        QtCore.QEvent.Type.MouseMove, QtCore.QPointF(points[1]), QtCore.QPointF(view.viewport().mapToGlobal(points[1])),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, pos=points[1])
    qtbot.waitUntil(lambda: bool(selected))
    assert [(s.text, s.pos0) for s in selected] == [("Auf der Schicht", start)]


def test_removing_a_code_can_be_undone(win, qtbot):
    coded(win, qtbot)
    coding = win.store.codings(fid=win.page_reader.fid)[0]
    win.remove_coding(coding)
    assert len(win.store.codings(fid=win.page_reader.fid)) == 1
    win.toast._do()
    assert len(win.store.codings(fid=win.page_reader.fid)) == 2


def test_the_same_twice_and_what_cannot_be_added(win, qtbot, tmp_path):
    path = tmp_path / "brief.txt"
    path.write_text("Ein Brief")
    add(win, qtbot, path)
    add(win, qtbot, path)
    assert len(win.store.sources()) == 1 and "already" in win.toast.text
    (tmp_path / "x.exe").write_bytes(b"MZ")
    with patch.object(simple_window, 'inform') as inform:
        add(win, qtbot, tmp_path / "x.exe")
    assert "x.exe" in inform.call_args.args[2]


# ---- topics and map ------------------------------------------------------------------------------

def test_a_code_on_another_one_makes_a_topic(win, qtbot):
    nodes = coded(win, qtbot)
    win._go(1)
    board = win.page_board
    with patch.object(parts.LineDialog, 'ask', return_value="Strain"):
        board.drop_on_code(win.store.code(nodes["Haste"][1]), [nodes["Too few people"][1]])
    topic = win.store.topics()[0]
    assert topic.name == "Strain"
    assert {c.catid for c in win.store.codes()} == {topic.catid}
    assert len(board.grouped.cards) == 1 and board.loose.flow.count() == 0
    board.loose.take([nodes["Haste"]])
    assert win.store.code(nodes["Haste"][1]).catid is None


def test_connections_on_the_map_are_relations_of_level_two(win, qtbot):
    nodes = coded(win, qtbot)
    win._go(2)
    page = win.page_map
    page.bring_first()
    assert set(win.store.places()) == set(nodes.values())
    popup = page.connect_nodes(nodes["Too few people"], nodes["Haste"])
    QTest.keyClicks(popup.field, "makes for")
    QTest.keyClick(popup.field, Qt.Key.Key_Return)
    relation = win.model.list_relations()[0]
    assert sentence(win.model, relation.relid) == "Too few people → makes for → Haste"
    win.turn_relation(relation.relid)
    assert sentence(win.model, relation.relid) == "Haste → makes for → Too few people"
    page.remove(nodes["Haste"])  # connected, so it stays
    assert nodes["Haste"] in win.store.places()


def test_boxes_leave_room_for_names_and_tidying_can_be_undone(win, qtbot):
    coded(win, qtbot)
    for n in range(10):
        win.store.create_code(f"A code with a rather long name that fills two lines {n}")
    win._go(2)
    page = win.page_map
    page.bring_first()
    boxes = [item.sceneBoundingRect() for item in page.canvas.items_by_node.values()]
    assert len(boxes) == 12
    assert not any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[:i])
    before = win.store.places()
    page.tidy()
    assert win.store.places() != before
    win.toast._do()
    assert win.store.places() == before


def test_changes_show_up_in_the_full_look(win, full, qtbot):
    coded(win, qtbot)
    win.show_full()
    full.force_quit = True  # the full look asks before it quits, and nobody is here to answer
    assert full.app.conn.execute("SELECT count(*) FROM code_text").fetchone()[0] == 2
    assert [c['name'] for c in full.app.get_codes_categories()[0]] == ["Haste", "Too few people"]


# ---- pages and notes -------------------------------------------------------------------------------

def drag(view, start: QtCore.QPointF, end: QtCore.QPointF) -> None:
    port, start, end = view.viewport(), start.toPoint(), end.toPoint()
    QTest.mousePress(port, Qt.MouseButton.LeftButton, pos=start)
    for point in ((start + end) / 2, end):
        QtWidgets.QApplication.sendEvent(port, QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseMove, QtCore.QPointF(point), QtCore.QPointF(port.mapToGlobal(point)),
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    QTest.mouseRelease(port, Qt.MouseButton.LeftButton, pos=end)


def test_words_and_areas_of_a_pdf(win, qtbot, tmp_path):
    doc = pymupdf.open()
    for n in (1, 2):
        doc.new_page().insert_text((72, 100), f"Page {n} tells about tired people")
    doc.save(tmp_path / "Report.pdf")
    add(win, qtbot, tmp_path / "Report.pdf")
    view = win.page_reader.page_view
    selected = []
    view.selected.disconnect()
    view.selected.connect(lambda selection, _: selected.append(selection))
    words = view.document.words(0)
    middle = [view._origin(0) + QtCore.QPointF((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) * view._scale() for w in words]
    drag(view, middle[2], middle[4])
    qtbot.waitUntil(lambda: len(selected) == 1)
    text = win.store.text(win.page_reader.fid)
    found = selected[0]
    assert found.rect is None and text[found.pos0:found.pos1] == found.text
    assert found.text.startswith("tells") and "tired" in found.text
    drag(view, view._origin(0) + QtCore.QPointF(100, 300) * view._scale(),
         view._origin(0) + QtCore.QPointF(200, 350) * view._scale())
    qtbot.waitUntil(lambda: len(selected) == 2)
    assert selected[1].page == 0
    assert [round(x) for x in selected[1].rect] == pytest.approx([100, 300, 100, 50], abs=2)
    win.page_reader.code(selected[1], win.store.create_code("Figure"))
    assert win.store.codings(fid=win.page_reader.fid)[0].page == 0


def test_write_a_note_and_change_it_later(win, qtbot):
    win.new_note()
    win.page_editor.field.setPlainText("Idea\n\nTired people make mistakes.")
    win.page_editor.finish()
    fid = win.page_reader.fid
    assert win.store.source(fid).name == "Idea"
    code(win, "make mistakes", "Mistakes")
    win.edit_text(fid)
    win.page_editor.field.setPlainText("Idea\n\nI think that tired people make mistakes.")
    win._go(0)  # leaving the page saves as well
    assert "I think" in win.store.text(fid)
    coding = win.store.codings(fid=fid)[0]
    assert win.store.text(fid)[coding.pos0:coding.pos1] == "make mistakes"
