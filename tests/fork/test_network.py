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

"""Network, queries and reports of relations (REL-22 to REL-24)."""

import zipfile
from xml.etree import ElementTree

import pymupdf
import pytest
from PyQt6 import QtCore, QtWidgets
from PyQt6.QtCore import Qt
from test_relation_views import answer, make_relation, opened  # noqa: F401  (fixture)

from qualcoder.pdf_utils import extract_pdf_fulltext
from qualcoder.relations import report, ui_network
from qualcoder.relations.model import Link
from qualcoder.relations.network import Network, places


def network(*relations, directed=True):
    """Relations as (sources, targets) with codes as numbers."""

    links = [Link(relid, role, order, 'code', cid) for relid, groups in enumerate(relations, 1)
             for order, (role, cids) in enumerate(zip(("Cause", "Effect"), groups, strict=False)) for cid in cids]
    return Network(links, set(range(1, len(relations) + 1)) if directed else set())


def ways(net, start, end, steps, **options):
    """Found ways as lists of numbers: codes positive, relations negative."""

    found = net.paths({('code', c) for c in start}, {('code', c) for c in end}, steps, **options)
    return [[-id_ if kind == 'relation' else id_ for kind, id_ in way] for way in found]


# ---- queries (REL-23) --------------------------------------------------------------------------

def test_paths():
    net = network(([1, 2], [3]), ([3], [4]), ([4], [5]), ([1], [5]))
    assert ways(net, [1], [4], 1) == []
    assert ways(net, [1], [4], 2) == [[1, -1, 3, -2, 4], [1, -4, 5, -3, 4]]  # the second one against the direction
    assert ways(net, [1], [4], 2, follow=True) == [[1, -1, 3, -2, 4]]
    assert ways(net, [4], [1], 5, follow=True) == []
    assert ways(net, [1], [2], 1) == [[1, -1, 2]]  # two causes of the same effect
    assert ways(net, [1], [2], 1, follow=True) == []
    assert ways(net, [1], [99], 5) == [] and ways(net, [99], [1], 5) == []
    assert len(ways(net, [1], [4], 2, limit=1)) == 1


def test_paths_between_groups():
    net = network(([1], [2]), ([2], [3]), ([1, 3], [4]))
    # 2 already belongs to the end, so the way does not go on through it
    assert ways(net, [1], [2, 3], 1) == [[1, -1, 2], [1, -3, 3]]
    assert all(way[1:-1].count(2) == 0 for way in ways(net, [1], [2, 3], 4))
    # relations inside one category are found once, not once from each side
    assert ways(net, [1, 2], [1, 2], 1) == [[1, -1, 2]]


def test_undirected_types_lead_both_ways():
    net = network(([1], [2]), ([2], [3]), directed=False)
    assert ways(net, [3], [1], 2, follow=True) == [[3, -2, 2, -1, 1]]


def test_relations_about_relations():
    links = [Link(1, "Cause", 0, 'code', 1), Link(1, "Effect", 1, 'code', 2),
             Link(2, "Participants", 0, 'relation', 1), Link(2, "Participants", 0, 'code', 3)]
    net = Network(links, {1})
    assert ways(net, [1], [3], 2) == [[1, -1, -2, 3]] and ways(net, [1], [3], 1) == []
    assert net.part({2}).near(('relation', 2)) == [('code', 3)]  # the filter hides relation 1


def test_around():
    net = network(([1], [2]), ([2], [3]), ([3], [4]), ([8], [9]))
    start = {('code', 1)}
    assert [net.around(start, steps) for steps in (1, 2, 3, 5)] == [{1}, {1, 2}, {1, 2, 3}, {1, 2, 3}]
    part = net.part(net.around(start, 1))
    assert set(part.nodes) == {('relation', 1), ('code', 1), ('code', 2)}


def test_links_of_the_project(model, rel_project):
    """Codings count as their code, and the order of the roles is kept."""

    ids = rel_project[2]
    rtid = model.create_type("causes", roles=["Cause", "Effect"])
    relid = model.create_relation(rtid, members=[
        ("Effect", 'category', ids['Arbeit']), ("Cause", 'ctid', ids['ct_vertrauen']),
        ("Cause", 'imid', ids['im_rueckzug']), ("Cause", 'avid', ids['av_zeitdruck'])])
    assert model.links() == [
        Link(relid, "Cause", 0, 'code', ids['Vertrauensverlust']), Link(relid, "Cause", 0, 'code', ids['Rückzug']),
        Link(relid, "Cause", 0, 'code', ids['Zeitdruck']), Link(relid, "Effect", 1, 'category', ids['Arbeit'])]
    assert set(model.items_below('category', ids['Arbeit'])) == {
        ('category', ids['Arbeit']), ('code', ids['Zeitdruck']), ('code', ids['Spare'])}
    assert model.items_below('code', ids['Spare']) == [('code', ids['Spare'])]


# ---- picture -------------------------------------------------------------------------------------

@pytest.mark.parametrize("count", [0, 1, 12, 90])
def test_no_node_covers_another(count):
    net = network(*[([i % 17, i % 5 + 20], [i % 7 + 30, i + 100]) for i in range(count)], ([900], [901]))
    sizes = {node: (30, 40) if node[0] == 'relation' else (150, 28) for node in net.nodes}
    found = places(net, sizes)
    assert found.keys() == set(net.nodes) and found == places(net, sizes)
    for i, a in enumerate(net.nodes):
        for b in net.nodes[:i]:
            apart = [abs(found[a][k] - found[b][k]) - (sizes[a][k] + sizes[b][k]) / 2 for k in (0, 1)]
            assert max(apart) > 0
    assert places(Network([], set()), {}) == {}


def test_network_tab(opened, qtbot, monkeypatch):  # noqa: F811
    """UI-06 and the acceptance of M5: an n:m relation is a node of its own between its members."""

    window, rel_views, ids = opened
    tabs, view = window.ui.tabWidget, rel_views.network
    assert tabs.isTabVisible(tabs.indexOf(view)) and tabs.tabText(tabs.indexOf(view)) == "Network"
    window.show()
    rel_views.show_network()
    assert tabs.currentWidget() is view and view.stack.currentWidget() is view.message  # nothing to show yet
    relid = make_relation(rel_views, ids)
    model, canvas = rel_views.model, view.canvas
    relation = ('relation', relid)
    members = {('code', ids[n]) for n in ('Intransparenz', 'Zeitdruck', 'Vertrauensverlust', 'Rückzug')}
    assert set(canvas.items_by_node) == {relation, *members}
    lines = canvas.items_by_node[relation].lines
    assert {(line.member.node[1], line.text, line.arrow) for line in lines} == {
        (ids['Intransparenz'], "Cause", False), (ids['Zeitdruck'], "Cause", False),
        (ids['Vertrauensverlust'], "Effect", True), (ids['Rückzug'], "Effect", True)}
    assert canvas.items_by_node[relation].relation.evidence == 2

    # A click shows the evidence, and a click on a passage goes there.
    def spot(node):
        return canvas.mapFromScene(canvas.items_by_node[node].pos())
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=spot(relation))
    assert view.details.relids == [relid] and view.details.isVisible()
    opened_nodes = []
    canvas.opened.disconnect()
    canvas.opened.connect(opened_nodes.append)
    qtbot.mouseDClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=QtCore.QPoint(2, 2))  # the picture has moved
    assert opened_nodes == [relation]
    quotes = view.details.findChildren(ui_network.w.Quote)
    assert len(quotes) == 2
    shown = []
    monkeypatch.setattr(rel_views, 'go_to', shown.append)
    quotes[0].clicked.emit()
    assert shown == [model.evidence(relid)[0].psid]
    qtbot.keyClick(canvas, Qt.Key.Key_Escape)
    assert view.canvas.chosen is None and not view.details.isVisible()

    # What was moved by hand stays there until members come or go.
    node = ('code', ids['Rückzug'])
    canvas.items_by_node[node].setPos(777, 333)
    model.update_relation(relid, title="Another title")
    rel_views.changed()
    assert canvas.items_by_node[node].pos() == QtCore.QPointF(777, 333)

    # Filters
    other = model.create_relation(model.find_type("contradicts").rtid, status='rejected', members=[
        ("Participants", 'code', ids['Rückzug']), ("Participants", 'code', ids['Spare'])])
    rel_views.changed()
    assert view.network.relids == {relid, other}
    view.status.setCurrentIndex(view.status.findData('rejected'))
    view.fill()
    assert view.network.relids == {other}
    view.clear_filters()
    view.type.setCurrentIndex(view.type.findData(model.find_type("causes").rtid))
    view.fill()
    assert view.network.relids == {relid}
    view.clear_filters()

    # REL-23: category to category, then code to code over two steps
    view.set_start(('category', ids['Führung']))
    assert view.network.relids == {relid}
    view.set_end(('category', ids['Vertrauen']))
    assert [view.way_text(way) for way in view.ways] == ["Intransparenz – causes – Vertrauensverlust"]
    view.set_end(('code', ids['Spare']))
    assert view.ways == [] and view.stack.currentWidget() is view.message
    view.steps.setCurrentIndex(view.steps.findData(2))
    view.fill()
    assert [view.way_text(way) for way in view.ways] == ["Intransparenz – causes – Rückzug – contradicts – Spare"]
    view.list.setCurrentItem(view.list.topLevelItem(0))
    assert view.details.relids == [relid, other]
    assert canvas.items_by_node[('code', ids['Zeitdruck'])].opacity() < 1
    assert canvas.items_by_node[node].opacity() == 1

    # A code of the query is deleted
    model.conn.execute("delete from code_name where cid = ?", [ids['Spare']])
    rel_views.refresh()
    assert view.end is None and view.start == ('category', ids['Führung'])

    monkeypatch.setattr(ui_network, 'MAX_RELATIONS', 0)
    view.clear_filters()
    message = view.message.layout().itemAt(0).widget()
    assert view.stack.currentWidget() is view.message
    assert "Too many relations for one picture" in [label.text() for label in message.findChildren(QtWidgets.QLabel)]
    rel_views.project_closed()
    assert not tabs.isTabVisible(tabs.indexOf(view)) and tabs.currentWidget() is window.ui.tab_action_log


def test_network_menu_keys_and_size(opened, monkeypatch, qtbot):  # noqa: F811
    window, rel_views, ids = opened
    relid = make_relation(rel_views, ids)
    window.show()
    view = rel_views.network
    rel_views.show_network(('code', ids['Rückzug']))
    assert view.start == ('code', ids['Rückzug']) and view.network.relids == {relid}

    def entries(node):
        return {a.text(): a for a in view.menu_for(node).actions()}
    cause = ('code', ids['Zeitdruck'])
    entries(cause)["Show connections to here"].trigger()
    assert len(view.ways) == 1
    entries(cause)["Start from here"].trigger()
    assert view.start == cause and view.end is None
    view.set_end(cause)  # from a code to itself there is no way
    assert view.end is None
    opened_cards = []
    monkeypatch.setattr(rel_views, 'open_relation', lambda *args, **kw: opened_cards.append((args, kw)))
    entries(('relation', relid))["Open"].trigger()
    entries(cause)["New relation with this member …"].trigger()
    view.pick(('relation', relid))
    qtbot.keyClick(view.canvas, Qt.Key.Key_Return)
    assert opened_cards == [((relid,), {}), ((None,), {'items': [cause]}), ((relid,), {})]
    qtbot.keyClick(view.canvas, Qt.Key.Key_0)
    before = view.canvas.transform().m11()
    qtbot.keyClick(view.canvas, Qt.Key.Key_Plus)
    assert view.canvas.transform().m11() > before
    qtbot.keyClick(view.canvas, Qt.Key.Key_0)
    assert view.canvas.transform().m11() == pytest.approx(before)
    width = view.canvas.items_by_node[cause].rect.width()
    view.set_base_size(view.base_size + 6)
    assert view.canvas.items_by_node[cause].rect.width() > width


def paragraphs(path):
    """Style and text of the paragraphs of a docx file."""

    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as file:
        body = ElementTree.fromstring(file.read("word/document.xml"))
    result = []
    for paragraph in body.iter(f"{w}p"):
        style = paragraph.find(f"{w}pPr/{w}pStyle")
        text = "".join("\n" if part.tag == f"{w}br" else part.text or "" for part in paragraph.iter()
                       if part.tag in (f"{w}t", f"{w}br"))
        result.append((None if style is None else style.get(f"{w}val"), text))
    return result


# ---- report (REL-24) -------------------------------------------------------------------------------

def test_report(opened, tmp_path, monkeypatch):  # noqa: F811
    """Acceptance of M5: the report of a relation type is a docx file with all evidence."""

    _, rel_views, ids = opened
    model, relid = rel_views.model, make_relation(rel_views, ids)
    start = ids['pdf_text'].index("doubled")
    model.add_evidence(relid, model.add_passage(ids['report.pdf'], 'text', start, start + 7), "a & b <c>")
    model.update_relation(relid, memo="First line\nsecond\x07 line", weight=0.5)
    model.create_relation(model.find_type("contradicts").rtid, "Other type",
                          members=[("Participants", 'ctid', ids['ct_zeitdruck'])])
    rel_views.changed()
    chosen = {}

    def choose(_parent, _title, proposal, filters):
        chosen['proposal'] = proposal
        return chosen['path'], filters.split(";;")[-1]
    monkeypatch.setattr(QtWidgets.QFileDialog, 'getSaveFileName', choose)
    path = chosen['path'] = str(tmp_path / "report.docx")
    menu = rel_views.tree.menu_for('type', model.find_type("causes").rtid)
    next(a for a in menu.actions() if a.text() == "Report …").trigger()
    assert chosen['proposal'].endswith("study_causes.docx")
    with zipfile.ZipFile(path) as file:
        assert file.testzip() is None
        for name in file.namelist():
            ElementTree.fromstring(file.read(name))
    found = paragraphs(path)
    assert found[0] == ('Title', "study: causes") and ('Heading1', "causes") in found
    assert ('Heading2', "Pressure") in found and ('Heading2', "Other type") not in found
    assert (None, "Cause: Intransparenz, Zeitdruck") in found and (None, "Memo: First line\nsecond line") in found
    assert [text for style, text in found if style == 'Quote'] == [
        "Weil keiner was erklärt", "Alle ziehen sich zurück.", "doubled"]
    sources = [text for style, text in found if style == 'RelationSource']
    assert sources == ["interview1.txt", "Comment: first", "interview2.txt", "report.pdf, PDF page 1",
                       "Comment: a & b <c>"]

    # All relations from the overview as a web page; the name had no ending
    rel_views.show_overview()
    chosen['path'] = str(tmp_path / "page")
    rel_views.overview.save_report()
    text = (tmp_path / "page.html").read_text(encoding='utf-8')
    assert "<h3>Other type</h3>" in text and "a &amp; b &lt;c&gt;" in text and "First line<br>second line" in text

    def fail(*_args):
        raise PermissionError("in use")
    monkeypatch.setattr(report, 'write', fail)
    messages = answer(monkeypatch, None)
    rel_views.export_report([relid], "x")
    assert messages == [("The file could not be written", "in use")]
    chosen['path'] = ""
    rel_views.export_report([relid], "x")
    assert len(messages) == 1


def test_page_numbers(model, rel_project):
    project, conn, _ = rel_project
    path = project / "documents" / "long.pdf"
    path.parent.mkdir(exist_ok=True)
    with pymupdf.open() as document:
        for text in ("First page.", "", "Third page."):
            page = document.new_page()
            if text:
                page.insert_text((72, 100), text)
        document.save(path)
    text = extract_pdf_fulltext(str(path))

    def add(name, mediapath, fulltext):
        return conn.execute("insert into source (name, mediapath, fulltext, owner, date) values (?,?,?,'','')",
                            [name, mediapath, fulltext]).lastrowid

    def page(fid, word):
        start = text.index(word)
        passage = model.get_passage(model.add_passage(fid, 'text', start, start + len(word)))
        return report.Pages(model, str(project))(passage)
    good = add('long.pdf', '/docs/long.pdf', text)
    assert page(good, "First") == 1 and page(good, "Third") == 3
    assert page(add('linked.pdf', f'docs:{path}', text), "Third") == 3
    assert page(add('edited.pdf', '/docs/long.pdf', text + "more"), "Third") is None
    assert page(add('gone.pdf', '/docs/gone.pdf', text), "Third") is None
    assert page(add('plain.txt', None, text), "Third") is None
    area = model.get_passage(model.add_passage(good, 'image', x1=1, y1=1, width=5, height=5, pdf_page=2))
    assert report.Pages(model, str(project))(area) == 3
