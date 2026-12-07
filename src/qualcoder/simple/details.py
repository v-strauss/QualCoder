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

"""What is known about a code, a topic or a relation, at the side of "Topics" and "Map" (SIM-08)."""

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from ..relations.ui_common import Question, ask, quote
from .parts import PANEL_WIDTH, NameField, NoteField, PassageRow, TopicPopup, clear
from .store import NameTaken

SHOWN = 8  # passages before "more"
Node = tuple[str, int]


def dot_icon(color: str, theme) -> QtGui.QIcon:
    pixmap = QtGui.QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    w.draw_dot(painter, QtCore.QRectF(4, 4, 24, 24), color, theme, False)
    painter.end()
    return QtGui.QIcon(pixmap)


class Details(QtWidgets.QWidget):
    closed = pyqtSignal()

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.node: Node | None = None
        self._all = False
        self._fields: list[NameField | NoteField] = []
        self.setFixedWidth(PANEL_WIDTH)
        self._layout = w.vbox(spacing=t.SPACE_M)
        self._layout.setContentsMargins(0, 0, t.SPACE_S, t.SPACE_XL)
        self.area = w.scroll(w.holder(self._layout))
        self.close_button = w.IconButton('remove', tr("Close"))
        self.close_button.clicked.connect(self.closed)
        self.more = w.IconButton('more', tr("More"))
        self.more.clicked.connect(self._more_menu)
        layout = w.vbox(w.hbox(None, self.more, self.close_button, spacing=0), self.area, spacing=0)
        layout.setContentsMargins(t.SPACE_L, t.SPACE_S, t.SPACE_S, 0)
        self.setLayout(layout)
        self.hide()

    # ---- content ---------------------------------------------------------------------------

    def show_node(self, node: Node | None) -> None:
        if node != self.node:
            self.save_open_edits()
            self._all = False
            self.area.verticalScrollBar().setValue(0)
        self.node = node
        self._fill()

    def refresh(self) -> None:
        """After a change. A field that is being written in stays as it is."""

        if self.node is not None and not any(field.hasFocus() for field in self._fields):
            self._fill()

    def save_open_edits(self) -> None:
        for field in self._fields:
            field.save()

    def _fill(self) -> None:
        clear(self._layout)
        self._fields = []
        show = {'code': self._code, 'category': self._topic, 'relation': self._relation}.get(
            self.node[0] if self.node else "")
        self.setVisible(show is not None and show(self.node[1]))
        self._layout.addStretch(1)

    def _name(self, name: str, rename, color: str | None = None, cid: int = 0) -> None:
        field = NameField('bare')
        field.set_name(name)
        field.renamed.connect(rename)
        self._fields.append(field)
        row = w.hbox(spacing=t.SPACE_S)
        if color is not None:
            dot = QtWidgets.QToolButton()
            dot.setIcon(dot_icon(color, w.theme_of(self.window_.pane)))
            dot.setToolTip(tr("Colour"))
            dot.setAccessibleName(tr("Colour"))
            dot.clicked.connect(lambda: self._color_menu(dot, cid))
            row.addWidget(dot)
        row.addWidget(field, 1)
        self._layout.addLayout(row)

    def _note(self, kind: str, id_: int, text: str, table: str) -> None:
        field = NoteField(tr("Note"))
        field.set_note(text)
        field.written.connect(lambda now: (self.window_.store.set_memo(kind, id_, now), self.window_.changed([table])))
        self._fields.append(field)
        self._layout.addWidget(field)

    def _topic_button(self, catid: int | None, choose, without: set[int] = frozenset()) -> None:
        topic = self.window_.store.topic(catid) if catid is not None else None
        button = w.Button(topic.name if topic else tr("Choose a topic"), 'secondary', 'category')

        def popup():
            found = TopicPopup(self.window_, self.window_.store, without, self.window_.base_size)
            found.picked.connect(lambda key: choose(key or None))
            found.create.connect(lambda name: choose(self.window_.store.create_topic(name)))
            found.open_below(button)

        button.clicked.connect(popup)
        self._layout.addLayout(w.hbox(button, None))

    def _code(self, cid: int) -> bool:
        store, code = self.window_.store, self.window_.store.code(cid)
        if code is None:
            return False
        self._name(code.name, lambda name: self.window_.rename_code(cid, name), code.color, cid)

        def choose(catid):
            store.move_codes([cid], catid)
            self.window_.changed(['code_name', 'code_cat'])

        self._topic_button(code.catid, choose)
        self._note('code', cid, code.memo, 'code_name')
        self._connections(('code', cid))
        codings = store.codings(cid=cid)
        self._layout.addWidget(w.section(tr("Passages")))
        if not codings:
            self._layout.addWidget(w.label(tr("No passages yet."), 'hint'))
        for coding in codings if self._all else codings[:SHOWN]:
            row = PassageRow(coding, code.color, coding.source)
            row.clicked.connect(lambda c=coding: self.window_.open_coding(c))
            row.remove.connect(lambda c=coding: self.window_.remove_coding(c))
            self._layout.addWidget(row)
        if len(codings) > SHOWN and not self._all:
            more = w.Button(tr("%d more") % (len(codings) - SHOWN), 'quiet')
            more.clicked.connect(self._show_all)
            self._layout.addLayout(w.hbox(more, None))
        return True

    def _show_all(self) -> None:
        self._all = True
        self._fill()

    def _topic(self, catid: int) -> bool:
        store, topic = self.window_.store, self.window_.store.topic(catid)
        if topic is None:
            return False
        self._name(topic.name, lambda name: self._rename_topic(catid, name))

        def choose(parent):
            if parent == catid or not store.move_topic(catid, parent):
                self.window_.toast.say(tr("A topic cannot lie in itself."))
                return
            self.window_.changed(['code_cat'])

        self._topic_button(topic.supercatid, choose, {catid})
        self._note('category', catid, topic.memo, 'code_cat')
        self._connections(('category', catid))
        inside = [('category', x.catid, x.name, None) for x in store.topics() if x.supercatid == catid] \
            + [('code', c.cid, c.name, c.color) for c in store.codes() if c.catid == catid]
        self._layout.addWidget(w.section(tr("In this topic")))
        if not inside:
            self._layout.addWidget(w.label(tr("Nothing yet."), 'hint'))
        for kind, id_, name, color in inside:
            link = w.LinkLabel(name)
            link.clicked.connect(lambda node=(kind, id_): self.show_node(node))
            mark = w.ColorDot(color) if color else w.IconLabel('category')
            row = w.hbox(mark, link, spacing=t.SPACE_S)
            row.setStretch(1, 1)
            self._layout.addLayout(row)
        return True

    def _rename_topic(self, catid: int, name: str) -> None:
        try:
            self.window_.store.rename_topic(catid, name)
        except NameTaken:
            self.window_.toast.say(tr("Another topic has the name “%s”.") % name)
            self._fill()
            return
        self.window_.changed(['code_cat'])

    def _connections(self, node: Node) -> None:
        """Relations as short sentences; a click shows the relation."""

        model = self.window_.model
        relids = list(dict.fromkeys(entry.relid for entry in model.relations_for_item(*node)))
        if not relids:
            return
        self._layout.addWidget(w.section(tr("Connections")))
        for relid in relids:
            relation = model.get_relation(relid)
            link = w.LinkLabel(sentence(model, relid))
            link.clicked.connect(lambda relid=relid: self.show_node(('relation', relid)))
            row = w.hbox(w.ColorDot(model.get_type(relation.rtid).color or t.RELATION_COLORS[0], ring=True), link,
                         spacing=t.SPACE_S)
            row.setStretch(1, 1)
            self._layout.addLayout(row)

    def _relation(self, relid: int) -> bool:
        model = self.window_.model
        relation = model.get_relation(relid)
        if relation is None:
            return False
        rel_type = model.get_type(relation.rtid)
        self._layout.addWidget(w.label(rel_type.name, 'heading', wrap=True))
        names = {role.roleid: role.name for role in rel_type.roles}
        for role in rel_type.roles:
            members = [m for m in relation.members if m.roleid == role.roleid]
            if not members:
                continue
            self._layout.addWidget(w.label(names[role.roleid], 'hint'))
            for member in members:
                info = model.item_info(member.item_type, member.item_id)
                if info is None:
                    continue
                link = w.LinkLabel(info.name)
                if member.item_type in ('code', 'category'):
                    link.clicked.connect(lambda node=(member.item_type, member.item_id): self.show_node(node))
                row = w.hbox(w.ColorDot(info.color) if info.item_type == 'code' else w.IconLabel('category'), link,
                             spacing=t.SPACE_S)
                row.setStretch(1, 1)
                self._layout.addLayout(row)
        self._note('relation', relid, relation.memo or "", 'relation')
        buttons = w.hbox(spacing=t.SPACE_S)
        if rel_type.directed and len(rel_type.roles) == 2:
            swap = w.Button(tr("Turn round"), 'secondary', 'swap')
            swap.clicked.connect(lambda: self.window_.turn_relation(relid))
            buttons.addWidget(swap)
        details = w.Button(tr("All details …"), 'quiet')
        details.clicked.connect(lambda: self.window_.relation_views.open_relation(relid))
        buttons.addWidget(details)
        buttons.addStretch(1)
        self._layout.addLayout(buttons)
        if relation.evidence:
            self._layout.addWidget(w.section(tr("Evidence")))
        for evidence in relation.evidence:
            block = quote(model, evidence.passage, rel_type.color)
            block.clicked.connect(lambda psid=evidence.psid: self.window_.relation_views.go_to(psid))
            self._layout.addWidget(block)
        return True

    # ---- rare actions --------------------------------------------------------------------------

    def _color_menu(self, button: QtWidgets.QToolButton, cid: int) -> None:
        menu = QtWidgets.QMenu(self)
        for number, color in enumerate(t.CODE_COLORS, 1):
            action = menu.addAction(dot_icon(color, w.theme_of(button)), tr("Colour %d") % number)
            action.triggered.connect(lambda _=False, c=color: (self.window_.store.set_color(cid, c),
                                                               self.window_.changed(['code_name'])))
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(button.mapToGlobal(QtCore.QPoint(0, button.height())))

    def _more_menu(self) -> None:
        menu = node_menu(self.window_, self.node, self)
        menu.popup(self.more.mapToGlobal(QtCore.QPoint(0, self.more.height())))


def sentence(model, relid: int) -> str:
    """A relation in words: "Haste → causes → Mistakes"."""

    relation = model.get_relation(relid)
    rel_type = model.get_type(relation.rtid)
    parts = [", ".join(model.item_label(m.item_type, m.item_id) for m in relation.members if m.roleid == role.roleid)
             for role in rel_type.roles]
    parts = [part for part in parts if part]
    if len(parts) == 2 and rel_type.directed:
        return f"{parts[0]} → {rel_type.name} → {parts[1]}"
    return f"{rel_type.name}: " + " – ".join(parts)


def node_menu(window, node: Node, parent: QtWidgets.QWidget) -> QtWidgets.QMenu:
    """What can be done with a code, a topic or a relation besides dragging it."""

    menu = QtWidgets.QMenu(parent)
    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    kind, id_ = node
    if kind in ('code', 'category'):
        on_map = node in window.store.places()
        if not on_map:
            menu.addAction(tr("Put on the map")).triggered.connect(lambda: window.put_on_map(node))
        elif window.is_on_map_page() and not window.model.relations_for_item(kind, id_, False):
            menu.addAction(tr("Take from the map")).triggered.connect(lambda: window.take_from_map(node))
        elif not window.is_on_map_page():
            menu.addAction(tr("Show on the map")).triggered.connect(lambda: window.put_on_map(node))
        menu.addSeparator()
    text = {'code': tr("Delete code …"), 'category': tr("Dissolve topic"), 'relation': tr("Delete connection …")}[kind]
    menu.addAction(text).triggered.connect(lambda: window.delete_node(node))
    return menu


def confirm_code_delete(window, cid: int) -> bool:
    code = window.store.code(cid)
    text = tr("“%s” and its %d passages are removed. The sources stay as they are.") % (code.name, code.codings)
    return ask(window, tr("Delete code?"), text, tr("Delete"), 'danger') \
        and window.relation_views.confirm_delete([cid], [])


def confirm_merge(window, name: str) -> bool:
    question = Question(window, tr("Merge both codes?"),
                        tr("There is a code “%s” already. Merging gives all passages to that one.") % name,
                        [(False, tr("Cancel"), 'quiet'), (True, tr("Merge"), 'primary')], window.base_size)
    question.exec()
    return bool(question.value)
