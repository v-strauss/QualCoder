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

"""Views of level 2 in QualCoder's real main window (M2)."""

import sqlite3

import openpyxl
import pymupdf
import pytest
from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt

from qualcoder.pdf_utils import extract_pdf_fulltext
from qualcoder.relations import (
    hooks,
    templates,
    ui_card,
    ui_common,
    ui_overview,
    ui_tree,
    views,
)
from qualcoder.relations.model import InUse, RelationsError
from qualcoder.relations.ui_evidence import (
    CodeRelationDialog,
    PdfEvidence,
    TextEvidence,
)
from qualcoder.relations.ui_type import TemplateDialog, TypeDialog


@pytest.fixture
def opened(headless_main_window, tmp_path, empty_project_copier, project_filler, qtbot, monkeypatch):
    """Main window with a filled project, a PDF among its sources; returns (window, views, ids)."""

    monkeypatch.setattr(ui_common.Question, 'exec', lambda dialog: 0)  # also when pytest-qt closes the window

    project = empty_project_copier(tmp_path, "study")
    with sqlite3.connect(project / "data.qda") as conn:
        ids = project_filler(conn)
        path = project / "documents" / "report.pdf"
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 100), "Questions doubled while two people were missing.", fontsize=14)
            document.save(path)
        text = extract_pdf_fulltext(str(path))
        text = text['fulltext'] if isinstance(text, dict) else text[0] if isinstance(text, tuple) else text
        cur = conn.execute("insert into source (name, fulltext, mediapath, owner, date) values (?,?,?,?,?)",
                           ['report.pdf', text, '/docs/report.pdf', 'tester', '2026-12-06 10:00:00'])
        ids['report.pdf'], ids['pdf_text'] = cur.lastrowid, text
    conn.close()
    headless_main_window.open_project(str(project))
    return headless_main_window, headless_main_window.relation_views, ids


def answer(monkeypatch, value):
    """Answer every question with this value; returns the titles and texts that were shown."""

    shown = []

    def choose(dialog):
        labels = dialog.findChildren(QtWidgets.QLabel)
        shown.append((dialog.windowTitle(), labels[1].text()))
        dialog.value = value
        return 1
    monkeypatch.setattr(ui_common.Question, 'exec', choose)
    return shown


def select(dialog, text):
    """Mark a passage in "Code text"."""

    edit = dialog.ui.plainTextEdit
    start = edit.toPlainText().index(text)
    cursor = edit.textCursor()
    cursor.setPosition(start)
    cursor.setPosition(start + len(text), QtGui.QTextCursor.MoveMode.KeepAnchor)
    edit.setTextCursor(cursor)


def open_text(window, rel_views, fid):
    window.text_coding(doc_id=fid)
    view = rel_views._evidence_views()[0]
    assert isinstance(view, TextEvidence) and view.fid == fid
    return view


def make_relation(rel_views, ids, evidence=True):
    """Intransparenz, Zeitdruck cause Vertrauensverlust, Rückzug; with evidence in two texts."""

    model = rel_views.model
    templates.add_types(model, templates.starter_set())
    relid = model.create_relation(model.find_type("causes").rtid, "Pressure", members=[
        ("Cause", 'code', ids['Intransparenz']), ("Cause", 'code', ids['Zeitdruck']),
        ("Effect", 'code', ids['Vertrauensverlust']), ("Effect", 'code', ids['Rückzug'])])
    if evidence:
        model.add_evidence(relid, model.add_passage(ids['interview1.txt'], 'text', 0, 23), "first")
        model.add_evidence(relid, model.add_passage(ids['interview2.txt'], 'text', 0, 24))
    rel_views.changed()
    return relid


# ---- acceptance of M2 ----------------------------------------------------------------------

def test_acceptance(opened, monkeypatch, qtbot):
    """Type "causes", codes of two categories as causes and of two others as effects, evidence from
    two documents; the relation is in the profile of all four codes and in the overview."""

    window, rel_views, ids = opened

    def fill_type(dialog):
        dialog.name.setText("causes")
        dialog.inverse.setText("is caused by")
        dialog.rows[0].name.setText("Cause")
        dialog.rows[1].name.setText("Effect")
        dialog.save()
        return dialog.result()
    monkeypatch.setattr(TypeDialog, 'exec', fill_type)

    select(open_text(window, rel_views, ids['interview1.txt']).dialog, "Weil keiner was erklärt")
    rel_views.code_relation()  # no relation yet: straight to a new one
    card = rel_views.cards[0]
    assert card.open_items == [('code', ids['Intransparenz'])]  # the passage carries this code
    card._new_type("causes")  # REL-05: a new type without leaving the card
    cause, effect = card.boxes
    card.assign(cause, [('code', ids['Intransparenz']), ('code', ids['Zeitdruck']), ('code', ids['Zeitdruck'])])
    card.assign(effect, [('code', ids['Vertrauensverlust']), ('code', ids['Rückzug'])])
    assert card.open_items == [] and len(cause.items()) == 2
    card.title.setText("Pressure")
    card.save()
    relation = rel_views.model.list_relations()[0]
    assert not relation.incomplete and rel_views.cards == []

    select(open_text(window, rel_views, ids['interview2.txt']).dialog, "Alle ziehen sich zurück")

    def choose_relation(dialog):
        row = dialog.tree.topLevelItem(0).child(0)
        assert (dialog.tree.topLevelItem(0).text(0), row.text(0)) == ("With the codes of this passage", "Pressure")
        dialog.tree.setCurrentItem(row)
        dialog.comment.setText("also here")
        dialog.save()
        return dialog.result()
    monkeypatch.setattr(CodeRelationDialog, 'exec', choose_relation)
    rel_views.code_relation()
    summary = rel_views.model.list_relations()[0]
    assert (summary.evidence, summary.sources) == (2, 2)
    assert rel_views.model.evidence(summary.relid)[1].comment == "also here"

    for code, heading in (('Intransparenz', "causes"), ('Zeitdruck', "causes"),
                          ('Vertrauensverlust', "is caused by"), ('Rückzug', "is caused by")):
        rel_views.show_profile(('code', ids[code]))
        texts = [label.text() for label in rel_views.profile.findChildren(QtWidgets.QLabel)]
        assert {code, heading, "Pressure", "Weil keiner was erklärt", "Alle ziehen sich zurück"} <= set(texts)
    rel_views.show_overview()
    table = rel_views.overview.table
    assert [table.item(0, c).text() for c in (0, 1, 5, 6)] == ["Pressure", "causes", "2", "2"]
    assert window.app.delete_backup is False


# ---- tree and types (UI-01, REL-01 to REL-04) --------------------------------------------------

def rows(tree):
    return [(tree.tree.key(r), r.text(0)) for r in tree._rows()]


def test_tree_and_groups(opened, monkeypatch):
    _, rel_views, ids = opened
    tree, model = rel_views.tree, rel_views.model
    assert not tree.empty.isHidden() and tree.tree.isHidden()
    tree.add_starter_set()
    assert tree.empty.isHidden() and len(model.list_types()) == 8
    relid = make_relation(rel_views, ids)
    assert (('relation', relid), "Pressure") in rows(tree)
    causes, contradicts = model.find_type("causes"), model.find_type("contradicts")
    tree.dropped(('type', causes.rtid), ('group', "Structure"))
    assert model.get_type(causes.rtid).groupname == "Structure"
    tree.set_group("Structure", "Form")
    assert model.get_type(causes.rtid).groupname == "Form"
    tree.search.setText("press")
    assert [text for _, text in rows(tree)] == ["Form", "causes", "Pressure"]
    tree.search.clear()
    # A relation dropped on another type opens its card with that type; nothing is stored yet.
    tree.dropped(('relation', relid), ('type', contradicts.rtid))
    card = rel_views.cards[0]
    assert len(card.boxes) == 1 and len(card.boxes[0].items()) == 2 and len(card.open_items) == 2
    assert model.get_relation(relid).rtid == causes.rtid
    card.assign(card.boxes[0], list(card.open_items))
    card.save()
    assert model.get_relation(relid).rtid == contradicts.rtid and len(model.members(relid)) == 4
    shown = answer(monkeypatch, True)
    tree.delete_type(contradicts.rtid)  # in use: only a message
    assert model.get_type(contradicts.rtid) and shown[-1][0] == "This type is in use"
    tree.merge_into(contradicts.rtid, causes.rtid)
    assert model.get_type(contradicts.rtid) is None and model.get_relation(relid).rtid == causes.rtid
    rel_views.delete_relation(relid)
    assert model.list_relations() == []
    tree.delete_type(causes.rtid)
    assert model.find_type("causes") is None
    for kind, id_ in (('group', "Form"), ('type', 1), ('relation', 1), ('', None)):
        assert tree.menu_for(kind, id_).actions()


def test_tree_keys(opened, monkeypatch, qtbot):
    _, rel_views, ids = opened
    relid = make_relation(rel_views, ids)
    tree = rel_views.tree
    tree.select(('relation', relid))
    qtbot.keyClick(tree.tree, Qt.Key.Key_Return)
    assert rel_views.cards[0].relid == relid
    assert rel_views.open_relation(relid) is rel_views.cards[0]  # not a second card
    answer(monkeypatch, False)
    qtbot.keyClick(tree.tree, Qt.Key.Key_Delete)
    assert rel_views.model.get_relation(relid)


def test_type_dialog(opened):
    window, rel_views, ids = opened
    model = rel_views.model
    dialog = TypeDialog(window, model, name="contrasts")
    dialog.directed.set_value(False)
    dialog._direction_changed(False)
    assert [(r.name.text(), r.min.currentData()) for r in dialog.rows] == [("Participants", 2)]
    dialog._add_row(ui_row("Background", 0, 12))
    dialog.group.setCurrentText("Own")
    dialog.save()
    rel_type = model.get_type(dialog.rtid)
    assert (rel_type.groupname, rel_type.directed) == ("Own", False)
    assert [(r.name, r.min_count, r.max_count) for r in rel_type.roles] == [("Participants", 2, None),
                                                                            ("Background", 0, 12)]
    dialog = TypeDialog(window, model, rel_type.rtid)  # swap the two names
    dialog.rows[0].name.setText("Background")
    dialog.rows[1].name.setText("Participants")
    dialog.save()
    roles = model.roles(rel_type.rtid)
    assert [(r.roleid, r.name) for r in roles] == [(rel_type.roles[0].roleid, "Background"),
                                                   (rel_type.roles[1].roleid, "Participants")]
    dialog = TypeDialog(window, model, name="contrasts")  # exists already
    dialog.save()
    assert dialog.rtid is None and "exists already" in dialog.error.text()
    # A failed edit changes nothing at all.
    relid = model.create_relation(rel_type.rtid, members=[("Background", 'code', ids['Spare'])])
    dialog = TypeDialog(window, model, rel_type.rtid)
    dialog.name.setText("other")
    dialog._remove_row(dialog.rows[0])
    dialog.save()
    assert model.get_type(rel_type.rtid).name == "contrasts" and dialog.error.text()
    with pytest.raises(InUse):
        model.update_roles(rel_type.rtid, [])
    assert len(model.members(relid)) == 1


def ui_row(*args):
    from qualcoder.relations.ui_type import RoleRow
    return RoleRow(*args)


def test_templates(opened):
    window, rel_views, _ = opened
    dialog = TemplateDialog(window, rel_views.model)
    for box, _values in dialog.boxes:
        box.setChecked(True)
    dialog.save()
    names = {t.name: t for t in rel_views.model.list_types()}
    assert len(names) == 9
    paradigm = names["Paradigm model"]
    assert [r.name for r in paradigm.roles] == ["Phenomenon", "Condition", "Context", "Intervening condition", "Strategy",
                                                "Consequence"]
    assert not any(box.isEnabled() for box, _ in TemplateDialog(window, rel_views.model).boxes)
    assert templates.add_types(rel_views.model, templates.starter_set()) == []


# ---- card and tray (UI-02, UI-04) --------------------------------------------------------------

def test_card_edits_and_errors(opened, monkeypatch):
    _, rel_views, ids = opened
    model = rel_views.model
    relid = make_relation(rel_views, ids)
    card = rel_views.open_relation(relid)
    card.weight.setText("3")
    card.save()
    assert "-1" in card._error and model.get_relation(relid).weight is None
    card.weight.setText("−0,5")
    card.status.set_value('rejected')
    card.boxes[0].chips()[0].removed.emit()
    card.evidence_rows[0].comment.setText("changed")
    card._remove_evidence(card.evidence_rows[1])
    card.save()
    relation = model.get_relation(relid)
    assert (relation.weight, relation.status, len(relation.members)) == (-0.5, 'rejected', 3)
    assert [e.comment for e in relation.evidence] == ["changed"]
    assert len(model.passages()) == 1  # the passage of the removed evidence is gone
    card = rel_views.open_relation(None)
    card.save()
    assert card._error == "Choose a type first."
    card.set_type(model.find_type("causes").rtid)
    card.save()
    assert "at least one member" in card._error
    answer(monkeypatch, False)
    card.reject()  # unsaved, "Discard changes?" answered with no
    assert card in rel_views.cards
    answer(monkeypatch, True)
    card.reject()
    assert rel_views.cards == [] and len(model.list_relations()) == 1


def test_open_card_follows_the_project(opened):
    """Evidence coded and codes deleted elsewhere while the card is open with unsaved edits."""

    _, rel_views, ids = opened
    model = rel_views.model
    relid = make_relation(rel_views, ids)
    card = rel_views.open_relation(relid)
    card.title.setText("Edited")
    model.add_evidence(relid, model.passage_for_coding('ctid', ids['ct_zeitdruck']), "new")
    model.conn.execute("delete from code_name where cid = ?", [ids['Zeitdruck']])
    model.conn.commit()
    rel_views.changed()
    assert len(card.evidence_rows) == 3 and len(card.boxes[0].items()) == 1
    card.save()
    relation = model.get_relation(relid)
    assert (relation.title, len(relation.evidence), len(relation.members)) == ("Edited", 3, 3)
    card = rel_views.open_relation(relid)
    model.delete_relation(relid)
    rel_views.changed()
    assert rel_views.cards == []


def test_cancelled_steps_leave_no_passage(opened, monkeypatch):
    window, rel_views, ids = opened
    view = open_text(window, rel_views, ids['interview1.txt'])
    select(view.dialog, "Weil")
    rel_views.code_relation()
    assert len(rel_views.model.passages()) == 1
    rel_views.cards[0].reject()
    assert rel_views.model.passages() == []
    make_relation(rel_views, ids, evidence=False)
    monkeypatch.setattr(CodeRelationDialog, 'exec', lambda dialog: 0)
    rel_views.code_relation()
    assert rel_views.model.passages() == []


def test_tray(opened, qtbot):
    window, rel_views, ids = opened
    templates.add_types(rel_views.model, templates.starter_set())
    select(open_text(window, rel_views, ids['interview1.txt']).dialog, "Weil")
    rel_views.add_to_tray()
    open_text(window, rel_views, ids['interview2.txt'])  # the collection stays with another source
    rel_views.collect([('code', ids['Zeitdruck']), ('category', ids['Arbeit']), ('code', ids['Zeitdruck'])])
    tray = rel_views.tray
    assert [i[0] for i in tray.items] == ['passage', 'code', 'category']
    assert not rel_views.docks['tray'].isHidden()
    tray.connect_items()
    card = rel_views.cards[0]
    card.set_type(rel_views.model.find_type("causes").rtid)
    card.assign(card.boxes[0], card.open_items[:1])
    card.assign(card.boxes[1], [('code', ids['Zeitdruck'])])
    card.save()
    assert tray.items == [('category', ids['Arbeit'])]  # what is not in the relation stays
    assert len(rel_views.model.passages()) == 1
    rel_views.add_to_tray()  # no selection, the cursor is in no coding of interview2
    tray.clear()
    assert tray.items == [] and len(rel_views.model.passages()) == 1


class Drop:
    """Stands for a drop from QualCoder's code tree or a chip."""

    def __init__(self, source=None, mime=None, actions=Qt.DropAction.CopyAction):
        self._source, self._mime, self._actions = source, mime or QtCore.QMimeData(), actions
        self.action = None

    def source(self):
        return self._source

    def mimeData(self):
        return self._mime

    def possibleActions(self):
        return self._actions

    def setDropAction(self, action):
        self.action = action

    def accept(self):
        self.accepted = True


def test_drag_from_code_tree(opened):
    window, rel_views, ids = opened
    code_tree = open_text(window, rel_views, ids['interview1.txt']).dialog.ui.treeWidget
    item = code_tree.findItems(f"cid:{ids['Zeitdruck']}", Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive, 1)[0]
    code_tree.setCurrentItem(item)
    event = Drop(code_tree)
    rel_views.tray.dragEnterEvent(event)
    rel_views.tray.dropEvent(event)
    assert rel_views.tray.items == [('code', ids['Zeitdruck'])] and event.action == Qt.DropAction.CopyAction
    event = Drop(code_tree, actions=Qt.DropAction.MoveAction)
    rel_views.tray.dropEvent(event)
    assert event.action == Qt.DropAction.IgnoreAction  # never a move, it would remove the row of the code tree
    mime = QtCore.QMimeData()
    mime.setData(ui_common.ITEM_MIME, f"category:{ids['Arbeit']}".encode())
    make_relation(rel_views, ids)
    card = rel_views.open_relation(rel_views.model.list_relations()[0].relid)
    card.boxes[1].dropEvent(Drop(mime=mime))
    assert ('category', ids['Arbeit']) in card.boxes[1].items()
    assert ui_common.dragged_items(Drop()) == []


def test_search_popup(opened, qtbot):
    window, rel_views, ids = opened
    model = rel_views.model
    popup = ui_common.SearchPopup(window, "", lambda text: ui_common.item_entries(model, text), "New")
    qtbot.keyClicks(popup.field, "RÜCK")  # umlauts in any case
    assert popup.list.topLevelItem(0).text(0) == "Rückzug"
    picked = []
    popup.picked.connect(picked.append)
    qtbot.keyClick(popup.field, Qt.Key.Key_Return)
    assert picked == [('code', ids['Rückzug'])]
    popup = ui_common.SearchPopup(window, "", lambda text: ui_common.type_entries(model, text), "New type")
    popup.create.connect(picked.append)
    qtbot.keyClicks(popup.field, "blocks")
    qtbot.keyClick(popup.field, Qt.Key.Key_Return)
    assert picked[-1] == "blocks"
    assert [i.item_type for i in model.search_items("zurück")] == ['ctid']


# ---- evidence in text and PDF (UI-03) ------------------------------------------------------------

def menu_texts(menu):
    return [a.text().split("\t")[0] for a in menu.actions()]


def test_text_marks_menu_and_tooltip(opened, qtbot, monkeypatch):
    window, rel_views, ids = opened
    relid = make_relation(rel_views, ids)
    view = open_text(window, rel_views, ids['interview1.txt'])
    edit = view.dialog.ui.plainTextEdit
    assert [(m.pos0, m.pos1, m.key) for m, _ in view.layer._marks] == [(0, 23, relid)]
    x0, x1, y = view.layer.segments(view.layer._marks[0][0])[0]
    start = edit.cursorRect(QtGui.QTextCursor(edit.document()))
    assert abs(x0 - start.left()) <= 2 and start.top() < y <= start.bottom() + 2 and x1 > x0
    position = start.center() + QtCore.QPoint(5, 0)
    menu = QtWidgets.QMenu()
    menu.addAction("Start link. Coded item")
    menu.addAction("Copy")
    hooks.text_menu(view.dialog, menu, position)
    assert menu_texts(menu)[:2] == ["Open relation “causes: Pressure”", "No longer evidence for “causes: Pressure”"]
    assert "Start link. Coded item" not in menu_texts(menu) and menu_texts(menu)[-1] == "Copy"
    shown = []
    monkeypatch.setattr(QtWidgets.QToolTip, 'showText', lambda pos, text, *a: shown.append(text))
    event = QtGui.QHelpEvent(QtCore.QEvent.Type.ToolTip, position, edit.mapToGlobal(position))
    assert view.eventFilter(edit, event) and "causes: Pressure" in shown[0]
    select(view.dialog, "enorm")
    menu = QtWidgets.QMenu()
    hooks.text_menu(view.dialog, menu, position)
    assert menu_texts(menu)[-2:] == ["Code relation …", "Add to relation in progress"]
    mark = view.marks[0]
    rel_views.remove_evidence(mark.reid, mark.psid)
    assert view.marks == [] and rel_views.model.list_relations()[0].evidence == 1


def test_marks_follow_text_edits(opened):
    window, rel_views, ids = opened
    make_relation(rel_views, ids)
    view = open_text(window, rel_views, ids['interview1.txt'])
    view.dialog.edit_mode_toggle()
    assert view.marks == [] and view.selection() is None
    cursor = view.dialog.ui.plainTextEdit.textCursor()
    cursor.setPosition(0)
    cursor.insertText("Also: ")
    view.dialog.edit_mode_toggle()
    assert [(m.pos0, m.pos1) for m in view.marks] == [(6, 29)]


def test_pdf(opened, qtbot, monkeypatch):
    window, rel_views, ids = opened
    relid = make_relation(rel_views, ids)
    window.pdf_coding(doc_id=ids['report.pdf'])
    view = rel_views._evidence_views()[0]
    assert isinstance(view, PdfEvidence)
    qtbot.waitUntil(lambda: bool(view.dialog.pages), timeout=10000)
    assert view.dialog.extracted_ok and view.selection() is None
    start = ids['pdf_text'].index("two people")
    view.dialog.set_selection(start, start + 10)
    monkeypatch.setattr(CodeRelationDialog, 'exec', lambda d: (setattr(d, 'relids', [relid]), d.save(), d.result())[2])
    rel_views.code_relation()
    evidence = rel_views.model.evidence(relid)[-1]
    assert evidence.passage.seltext == "two people" and len(view._items) == 1
    rect = view._items[0]._lines[0][0]
    assert rect.width() > 10
    shown = []
    monkeypatch.setattr(QtWidgets.QToolTip, 'showText', lambda pos, text, *a: shown.append(text))
    view.dialog.maybe_tooltip(0, rect.center(), QtCore.QPoint())
    assert "causes: Pressure" in shown[0]
    view.dialog.grab()  # paints the marks
    menu = QtWidgets.QMenu()
    item = view.dialog.view.items_[0]
    hooks.pdf_menu(view.dialog, menu, view.dialog.view.mapFromScene(item.mapToScene(rect.center())))
    assert menu_texts(menu)[0] == "Open relation “causes: Pressure”"
    view.dialog.rebuild_marks()
    assert len(view._items) == 1
    open_text(window, rel_views, ids['interview1.txt'])
    rel_views.go_to(evidence.psid)
    assert rel_views._evidence_views()[0].fid == ids['report.pdf']


def test_code_relation_needs_a_passage(opened, monkeypatch):
    window, rel_views, ids = opened
    shown = answer(monkeypatch, None)
    rel_views.code_relation()
    rel_views.add_to_tray()
    assert [s[0] for s in shown] == ["No passage selected"] * 2
    psid = rel_views.model.add_passage(ids['photo.png'], 'image', x1=1, y1=1, width=5, height=5)
    rel_views.go_to(psid)
    assert shown[-1][0] == "Not possible yet"
    rel_views.code_relation(ids['ct_rueckzug'])  # with a coded segment
    assert rel_views.cards[0].evidence_rows and rel_views.cards[0].open_items == [('code', ids['Rückzug'])]


def test_code_tree_menu(opened, qtbot):
    window, rel_views, ids = opened
    code_tree = open_text(window, rel_views, ids['interview1.txt']).dialog.code_tree
    item = code_tree.tree.findItems(f"catid:{ids['Arbeit']}", Qt.MatchFlag.MatchExactly, 1)[0]
    menu = QtWidgets.QMenu()
    menu.addAction("Rename")
    code_tree.menu_requested.emit(menu, item)
    assert menu_texts(menu)[:4] == ["Code profile", "Show in the network", "New relation with this member …",
                                    "Add to relation in progress"]
    menu.actions()[0].trigger()
    qtbot.waitUntil(lambda: rel_views.profile.item == ('category', ids['Arbeit']))
    assert not rel_views.docks['profile'].isHidden()
    assert rel_views.model.coding_counts('category', ids['Arbeit']) == (2, 2)


# ---- overview (REL-20) ---------------------------------------------------------------------------

def test_overview_filters_and_export(opened, tmp_path, monkeypatch):
    _, rel_views, ids = opened
    model = rel_views.model
    relid = make_relation(rel_views, ids)
    other = model.create_relation(model.find_type("contradicts").rtid, "=1+1\x07", weight=0.25,
                                  members=[("Participants", 'category', ids['Arbeit'])])
    rel_views.changed()
    rel_views.show_overview()
    overview = rel_views.overview

    def shown():
        return {r.relid for r in overview.relations}
    assert shown() == {relid, other}
    header = overview.table.horizontalHeader()  # ResizeToContents took minutes with 2,000 relations
    assert all(header.sectionResizeMode(c) != header.ResizeMode.ResizeToContents for c in range(header.count()))
    overview.set_member(('category', ids['Arbeit']))
    assert shown() == {other} and overview.count.text() == "1 of 2 relations"
    overview.clear_filters()
    for box, value, expected in ((overview.type, model.find_type("causes").rtid, {relid}),
                                 (overview.status, 'rejected', set()), (overview.status, 'incomplete', {other}),
                                 (overview.source, ids['interview2.txt'], {relid})):
        box.setCurrentIndex(box.findData(value))
        overview.fill()
        assert shown() == expected
        overview.clear_filters()
    assert overview.source.findData(ids['photo.png']) == -1  # no evidence there
    path = tmp_path / "relations.xlsx"
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName', lambda *a, **k: (str(path), ""))
    overview.export()
    book = openpyxl.load_workbook(path)
    assert book.sheetnames == ["Relations", "Members", "Evidence"]
    titles = [c.value for c in book["Relations"]['B']]
    assert titles[1:] == ["=1+1", "Pressure"] and book["Relations"]['B2'].data_type != 'f'
    assert len(list(book["Members"].rows)) == 6 and len(list(book["Evidence"].rows)) == 3
    assert book["Evidence"]['G2'].value == "Weil keiner was erklärt"

    def fail(*_args):
        raise PermissionError("in use")
    monkeypatch.setattr(ui_overview, 'export_xlsx', fail)
    messages = answer(monkeypatch, None)
    overview.export()
    assert messages == [("The file could not be written", "in use")]


# ---- deleting codes (KON-02, REL-13) ---------------------------------------------------------------

@pytest.mark.parametrize("choice", ['cancel', 'keep', 'delete'])
def test_delete_code_in_relation(opened, monkeypatch, choice):
    from qualcoder import code_tree as code_tree_module
    window, rel_views, ids = opened
    relid = make_relation(rel_views, ids)
    tree = open_text(window, rel_views, ids['interview1.txt']).dialog.code_tree
    item = tree.tree.findItems(f"cid:{ids['Zeitdruck']}", Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive, 1)[0]
    monkeypatch.setattr(code_tree_module.DialogConfirmDelete, 'exec', lambda self: True)
    shown = answer(monkeypatch, choice)
    tree.delete_code(item)
    assert "Pressure" in shown[0][1]
    conn = window.app.conn
    exists = conn.execute("select 1 from code_name where cid = ?", [ids['Zeitdruck']]).fetchone() is not None
    assert exists == (choice == 'cancel')
    assert not conn.in_transaction
    relation = rel_views.model.get_relation(relid)
    assert (relation is None) == (choice == 'delete')
    if relation:
        assert len(relation.members) == (4 if choice == 'cancel' else 3)


def test_delete_branch_and_unrelated_code(opened, monkeypatch):
    from qualcoder import code_tree as code_tree_module
    window, rel_views, ids = opened
    relid = make_relation(rel_views, ids)
    tree = open_text(window, rel_views, ids['interview1.txt']).dialog.code_tree
    monkeypatch.setattr(code_tree_module.DialogConfirmDelete, 'exec', lambda self: True)
    shown = answer(monkeypatch, 'keep')
    flags = Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive
    tree.delete_code(tree.tree.findItems(f"cid:{ids['Spare']}", flags, 1)[0])
    assert shown == []  # in no relation, so no question
    for category in ('Vertrauen', 'Verhalten'):
        tree.delete_category_branch(tree.tree.findItems(f"catid:{ids[category]}", flags, 1)[0])
    assert len(shown) == 2 and rel_views.model.get_relation(relid).incomplete
    assert hooks.confirm_organiser_delete(window.app, [{'delete': True, 'cid': ids['Zeitdruck'], 'catid': 1},
                                                       {'delete': False, 'cid': ids['Intransparenz']}])
    assert len(shown) == 3


# ---- project and window ------------------------------------------------------------------------------

def test_closing_the_project(opened, monkeypatch):
    window, rel_views, ids = opened
    relid = make_relation(rel_views, ids)
    rel_views.show_profile(('code', ids['Zeitdruck']))
    card = rel_views.open_relation(relid)
    card.title.setText("Kept")
    card._touch()
    answer(monkeypatch, True)
    path = window.app.project_path
    window.close_project()
    assert rel_views.model is None and rel_views.cards == []
    assert all(dock.isHidden() for dock in rel_views.docks.values())
    assert not any(action.isEnabled() for action in rel_views._actions)
    window.open_project(path)
    assert rel_views.model.get_relation(relid).title == "Kept"
    assert not rel_views.docks['profile'].isHidden()  # the arrangement is remembered


def test_new_project(headless_main_window, tmp_path, monkeypatch, qtbot):
    """QualCoder makes a new App for a new project; the views have to go with it."""

    window = headless_main_window
    monkeypatch.setattr(ui_common.Question, 'exec', lambda dialog: 0)
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName', lambda *a, **k: (str(tmp_path / "fresh"), ""))
    assert window.new_project()
    rel_views = window.relation_views
    assert rel_views.is_open and window.app.relation_views is rel_views
    rel_views.tree.add_starter_set()
    assert rel_views.model.find_type("causes")
    window.app.conn.execute("insert into code_name (name, color, owner, date) values ('New', '#ffffff', '', '')")
    window.app.project_events.emit_table_changes(['code_name'])
    qtbot.waitUntil(rel_views._refresh_timer.isActive)


def test_font_size_and_refresh(opened, qtbot):
    window, rel_views, ids = opened
    relid = make_relation(rel_views, ids)
    window.app.settings['fontsize'] = 18
    window.setStyleSheet("font: 18pt;")
    assert rel_views.tree.base_size == 18
    rel_views.model.conn.execute("update relation set title = 'Other'")
    rel_views.model.conn.commit()
    window.app.project_events.emit_table_changes(['code_text'], source=None)
    qtbot.waitUntil(lambda: (('relation', relid), "Other") in rows(rel_views.tree))


def test_without_main_window():
    """Upstream code and tests run without the views."""

    class Nothing:
        app = None
    hooks.text_menu(Nothing, None, None)
    hooks.pdf_marks(Nothing)
    assert hooks.pdf_tooltip(Nothing, 0, None, None) is False and hooks.confirm_delete(Nothing, [1])
    for function in (views.project_opened, views.project_closed):
        function(Nothing)
    views.dialog_opened(Nothing, None)
    assert ui_card.role_rule and ui_tree.KEY_ROLE


def test_save_relation_is_atomic(model, rel_project):
    ids = rel_project[2]
    rtid = model.create_type("causes", roles=["Cause", {'name': "Effect", 'max_count': 1}])
    cause, effect = model.roles(rtid)
    with pytest.raises(RelationsError):
        model.save_relation(None, rtid, [(cause.roleid, 'code', ids['Zeitdruck']), (effect.roleid, 'code', ids['Rückzug']),
                                         (effect.roleid, 'code', ids['Spare'])], [], title="x")
    assert model.list_relations() == [] and not model.conn.in_transaction
