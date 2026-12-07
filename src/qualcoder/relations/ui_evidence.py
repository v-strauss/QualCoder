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

"""Code relations in text and PDF (REL-09, REL-10, UI-03).

TextEvidence and PdfEvidence connect one coding view of QualCoder with level 2: they know the
selected passage, draw the evidence and extend tooltip and context menu."""

import html

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt

from ..design import tokens as t
from ..design import widgets as w
from ..design.colors import readable
from ..design.marks import EvidenceLayer, Mark
from ..fork_i18n import tr
from .model import EvidenceMark, RelationsModel
from .ui_common import quote, status_choices

KEY_ROLE = Qt.ItemDataRole.UserRole


class EvidenceView(QtCore.QObject):
    """What both coding views have in common."""

    def __init__(self, views, dialog):
        super().__init__(dialog)
        self.views, self.dialog = views, dialog
        self.marks: list[EvidenceMark] = []

    @property
    def fid(self) -> int | None:
        file_ = self.dialog.file_
        return None if file_ is None else int(file_['id'])

    def selection(self) -> tuple[int, int] | None:
        """Selected passage as positions in the whole text of the source."""

        raise NotImplementedError

    def refresh(self) -> None:
        """Read the evidence of the open source and draw it."""

        raise NotImplementedError

    def load_marks(self) -> None:
        model = self.views.model
        self.marks = model.evidence_marks(self.fid) if model and self.fid is not None else []

    def marks_at(self, position: int) -> list[EvidenceMark]:
        return [m for m in self.marks if m.pos0 <= position < m.pos1]

    def description(self, mark: EvidenceMark) -> str:
        return f"{mark.type_name}: {self.views.model.relation_label(mark.relid)}"

    def extend_menu(self, menu: QtWidgets.QMenu, position: int | None, codings: list[dict]) -> None:
        """Add the entries of level 2 at the top of the context menu.
        Args:
            position: text position under the mouse
            codings: codings of QualCoder at this position
        """

        first = menu.actions()[0] if menu.actions() else None
        new: list[QtGui.QAction] = []

        def add(text: str, function, shortcut: str = "") -> None:
            if shortcut:
                text += "\t" + QtGui.QKeySequence(shortcut).toString(QtGui.QKeySequence.SequenceFormat.NativeText)
            action = QtGui.QAction(text, menu)
            # After the menu and the function of QualCoder that runs it are through.
            action.triggered.connect(lambda: QtCore.QTimer.singleShot(0, function))
            new.append(action)

        here = self.marks_at(position) if position is not None else []
        for mark in here[:5]:
            add(tr("Open relation “%s”") % _short(self.description(mark)),
                lambda m=mark: self.views.open_relation(m.relid))
        for mark in here[:5]:
            add(tr("No longer evidence for “%s”") % _short(self.description(mark)),
                lambda m=mark: self.views.remove_evidence(m.reid, m.psid))
        if self.selection() is not None:
            add(tr("Code relation …"), self.views.code_relation, self.views.CODE_KEYS)
            add(tr("Add to relation in progress"), self.views.add_to_tray, self.views.TRAY_KEYS)
        else:
            for coding in codings[:5]:
                name = _short(coding['name'])
                add(tr("Code relation with segment “%s” …") % name,
                    lambda c=coding: self.views.code_relation(c['ctid']))
                add(tr("Add segment “%s” to relation in progress") % name,
                    lambda c=coding: self.views.collect([('ctid', c['ctid'])]))
        if not new:
            return
        for action in new:
            menu.insertAction(first, action)
        if first is not None:
            menu.insertSeparator(first)


def _short(text: str) -> str:
    return (text if len(text) <= 48 else text[:47] + "…").replace("&", "&&")


def hide_old_links(menu: QtWidgets.QMenu, upstream_tr) -> None:
    """Relations replace QualCoder's links between two segments (open question 5)."""

    texts = {upstream_tr("Start link. Coded item"), upstream_tr("End link. Coded item")}
    for action in menu.actions():
        if action.text() in texts:
            menu.removeAction(action)


class TextEvidence(EvidenceView):
    """Evidence in "Code text"."""

    def __init__(self, views, dialog):
        super().__init__(views, dialog)
        self.edit = dialog.ui.plainTextEdit
        self.layer = EvidenceLayer(self.edit)
        self.edit.textChanged.connect(self.refresh)
        self.edit.installEventFilter(self)  # installed last, so it sees events before QualCoder's filter
        self.refresh()

    @property
    def offset(self) -> int:
        """QualCoder can show a part of a long text."""

        return self.dialog.file_.get('start', 0) if self.dialog.file_ else 0

    def selection(self) -> tuple[int, int] | None:
        cursor = self.edit.textCursor()
        if self.fid is None or self.dialog.edit_mode or not cursor.hasSelection():
            return None
        return self.offset + cursor.selectionStart(), self.offset + cursor.selectionEnd()

    def current_codings(self) -> list[dict]:
        """Codings at the text cursor, for the shortcuts without a selection."""

        position = self.edit.textCursor().position() + self.offset
        return [c for c in self.dialog.code_text if c['pos0'] <= position <= c['pos1']]

    def refresh(self) -> None:
        if self.dialog.edit_mode or getattr(self.dialog, 'ai_search_message_shown', False):
            self.marks = []  # positions move while the text is being edited
        else:
            self.load_marks()
        length = self.edit.document().characterCount() - 1
        self.layer.set_marks([Mark(max(0, m.pos0 - self.offset), min(length, m.pos1 - self.offset), m.color, m.relid)
                              for m in self.marks if m.pos1 > self.offset and m.pos0 < self.offset + length])

    def context_menu(self, menu: QtWidgets.QMenu, position: QtCore.QPoint) -> None:
        place = self.edit.cursorForPosition(position).position() + self.offset
        self.extend_menu(menu, place, [c for c in self.dialog.code_text if c['pos0'] <= place <= c['pos1']])

    def eventFilter(self, watched, event) -> bool:
        if event.type() != QtCore.QEvent.Type.ToolTip or not self.marks or not self.dialog.event_filter_installed:
            return False
        here = self.marks_at(self.edit.cursorForPosition(event.pos()).position() + self.offset)
        if not here:
            return False
        self.dialog.eventFilterTT.eventFilter(self.edit, event)  # QualCoder writes its text into the tooltip
        theme = w.theme_of(self.edit)
        relations = "".join(f'<p><span style="color:{readable(m.color, theme, 4.5)}">╌╌</span> '
                            f'{html.escape(self.description(m))}</p>' for m in here)
        QtWidgets.QToolTip.showText(event.globalPos(), relations + self.edit.toolTip(), self.edit)
        return True


class EvidenceLines(QtWidgets.QGraphicsItem):
    """Dashed lines on one page of "Code PDF"."""

    def __init__(self, page: QtWidgets.QGraphicsItem, lines: list[tuple[QtCore.QRectF, str | None, int]]):
        super().__init__(page)
        self._lines = lines  # place of the words, colour, level of overlapping marks
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    def boundingRect(self) -> QtCore.QRectF:
        return self.parentItem().boundingRect()

    def shape(self) -> QtGui.QPainterPath:
        return QtGui.QPainterPath()  # nothing to click, the page gets all events

    def paint(self, painter, option, widget=None):
        scale = painter.worldTransform().m11() or 1
        for rect, color, level in self._lines:
            pen = w.dashed_pen(color, t.LIGHT)  # pages are white in the dark look too
            pen.setCosmetic(True)
            painter.setPen(pen)
            y = rect.bottom() + (level * (t.MARK_WIDTH + 2) + t.MARK_WIDTH / 2) / abs(scale)
            painter.drawLine(QtCore.QPointF(rect.left(), y), QtCore.QPointF(rect.right(), y))


class PdfEvidence(EvidenceView):
    """Evidence in "Code PDF". QualCoder calls draw() whenever it has built its own marks."""

    def __init__(self, views, dialog):
        super().__init__(views, dialog)
        self._items: list[EvidenceLines] = []
        self.draw()

    @property
    def offset(self) -> int:
        return self.dialog.file_.get('start', 0) if self.dialog.file_ else 0

    def selection(self) -> tuple[int, int] | None:
        selected = self.dialog.selection
        if self.fid is None or selected is None or not self.dialog.extracted_ok or selected[0] >= selected[1]:
            return None
        return self.offset + selected[0], self.offset + selected[1]

    def current_codings(self) -> list[dict]:
        return []

    def refresh(self) -> None:
        self.draw()

    def draw(self) -> None:
        for item in self._items:
            try:
                if item.scene() is not None:
                    item.scene().removeItem(item)
            except RuntimeError:  # went with its page
                pass
        self._items = []
        self.load_marks()
        dialog = self.dialog
        if not dialog.pages or not dialog.extracted_ok:
            return
        pages: dict[int, list] = {}
        ends: list[int] = []
        for mark in self.marks:
            level = next((i for i, end in enumerate(ends) if end <= mark.pos0), len(ends))
            ends[level:level + 1] = [mark.pos1]
            pos0, pos1 = mark.pos0 - self.offset, mark.pos1 - self.offset
            for page in dialog._pages_spanning(pos0, pos1):
                if page < len(dialog.view.items_):
                    pages.setdefault(page, []).extend(
                        (rect, mark.color, level) for rect in dialog.rects_for_range(page, pos0, pos1))
        self._items = [EvidenceLines(dialog.view.items_[page], lines) for page, lines in pages.items()]

    def position_at(self, page: int, point: QtCore.QPointF) -> int | None:
        word = self.dialog.word_at(page, point) if self.dialog.pages else None
        return None if word is None else self.offset + self.dialog._interp_char(word, point.x())

    def context_menu(self, menu: QtWidgets.QMenu, position: QtCore.QPoint) -> None:
        hit = self.dialog.view.page_at(self.dialog.view.mapToScene(position))
        place = self.position_at(*hit) if hit is not None else None
        self.extend_menu(menu, place, self.dialog._codings_at(*hit)[0] if hit is not None else [])

    def tooltip(self, page: int, point: QtCore.QPointF, global_pos: QtCore.QPoint) -> bool:
        """Show the relations at a place with the names of the codes; False when there are none."""

        place = self.position_at(page, point) if self.marks else None
        here = self.marks_at(place) if place is not None else []
        if not here:
            return False
        texts, areas = self.dialog._codings_at(page, point)
        lines = ["╌╌ " + self.description(m) for m in here] + [c['name'] for c in texts + areas]
        QtWidgets.QToolTip.showText(global_pos, "\n".join(lines), self.dialog.view)
        return True


class CodeRelationDialog(w.PaneDialog):
    """Make a passage evidence for one or more relations, or begin a new one with it (REL-09)."""

    def __init__(self, parent, views, psid: int, cids: list[int]):
        """Args:
            cids: codes the passage carries; relations with them come first
        """

        super().__init__(parent, base_size=views.base_size)
        self.views, self.psid, self.cids = views, psid, cids
        self.relids: list[int] = []
        self.new_relation = False
        self.setWindowTitle(tr("Code relation"))
        model: RelationsModel = views.model
        self.search = w.SearchField(tr("Search relation"))
        self.search.textChanged.connect(self.fill)
        self.tree = w.Tree()
        self.tree.setSelectionMode(self.tree.SelectionMode.ExtendedSelection)
        self.tree.itemSelectionChanged.connect(self._update)
        self.tree.itemDoubleClicked.connect(lambda: self.save())
        self.comment = QtWidgets.QLineEdit()
        self.comment.setPlaceholderText(tr("Comment on this evidence"))
        new, cancel = w.Button(tr("New relation …"), 'secondary', 'add'), w.Button(tr("Cancel"), 'quiet')
        self.ok = w.Button(tr("Save as evidence"), 'primary')
        new.clicked.connect(self._new)
        cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self.save)
        self.ok.setDefault(True)
        shown = quote(model, model.get_passage(psid), t.RELATION_COLORS[0])
        shown.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        shown.unsetCursor()
        passage = w.scroll(w.holder(w.vbox(shown, None)))
        passage.setFixedHeight(96)
        layout = w.vbox(w.label(tr("Code relation"), 'title'), passage, self.search, self.tree, self.comment,
                        w.hbox(new, None, cancel, self.ok), spacing=t.SPACE_M, margin=t.SPACE_L)
        layout.setStretch(3, 1)
        self.setLayout(layout)
        self.resize(520, 600)
        self._used = {r.relid for cid in cids for r in model.relations_for_item('code', cid)}
        self.fill()
        self.search.setFocus()

    def fill(self) -> None:
        """Relations by type; those with the codes of the passage come first."""

        model = self.views.model
        wanted = self.search.text().strip().casefold()
        status = dict(status_choices())
        self.tree.clear()
        suggested = None
        types: dict[int, QtWidgets.QTreeWidgetItem] = {}
        colors = {r.rtid: r.color or t.RELATION_COLORS[0] for r in model.list_types()}
        relations = [(model.relation_label(r.relid), r) for r in model.list_relations()]
        for label, relation in sorted(relations, key=lambda r: (r[1].relid not in self._used, r[0].casefold())):
            if wanted not in f"{relation.type_name} {label}".casefold():
                continue
            if relation.relid in self._used:
                if suggested is None:
                    suggested = w.fill_row(QtWidgets.QTreeWidgetItem(self.tree, [tr("With the codes of this passage")]),
                                           icon_name='code', bold=True)
                parent, note = suggested, relation.type_name
            else:
                if relation.rtid not in types:
                    types[relation.rtid] = w.fill_row(QtWidgets.QTreeWidgetItem(self.tree, [relation.type_name]),
                                                      color=colors[relation.rtid], bold=True)
                parent, note = types[relation.rtid], status[relation.status]
            row = w.fill_row(QtWidgets.QTreeWidgetItem(parent, [label]), note=note)
            row.setData(0, KEY_ROLE, relation.relid)
        for i in range(self.tree.topLevelItemCount()):
            head = self.tree.topLevelItem(i)
            head.setFlags(head.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        self.tree.expandAll()
        if wanted and self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0).child(0))
        self._update()

    def _update(self) -> None:
        self.relids = [row.data(0, KEY_ROLE) for row in self.tree.selectedItems()]
        self.ok.setEnabled(bool(self.relids))

    def _new(self) -> None:
        self.new_relation = True
        self.accept()

    def save(self) -> None:
        if self.relids:
            self.accept()
