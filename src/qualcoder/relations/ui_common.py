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

"""Parts that the views of level 2 share: items as chips, drag and drop, search, questions."""

from dataclasses import dataclass

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from .model import ItemInfo, Passage, RelationsModel

ITEM_MIME = 'application/x-qualcoder-relation-item'
ITEM_ICONS = {'category': 'category', 'ctid': 'segment', 'imid': 'image', 'avid': 'audio', 'passage': 'passage',
              'relation': 'relation'}
Item = tuple[str, int]  # item_type and item_id, as in relation_member


def status_choices() -> list[tuple[str, str]]:
    return [('hypothesis', tr("Hypothesis")), ('supported', tr("Supported")), ('rejected', tr("Rejected"))]


def item_kind(item_type: str) -> str:
    """Readable name of an item type."""

    return {'code': tr("Code"), 'category': tr("Category"), 'ctid': tr("Coded segment"),
            'imid': tr("Coded image area"), 'avid': tr("Coded audio or video segment"), 'passage': tr("Passage"),
            'relation': tr("Relation")}[item_type]


# ---- items as chips, drag and drop (UI-02, UI-04) ----------------------------------------

class ItemChip(w.Chip):
    """A member that can be dragged to another role or view."""

    def __init__(self, info: ItemInfo, removable: bool = True):
        code = info.item_type == 'code'
        super().__init__(info.name, info.color if code else None,
                         None if code else ITEM_ICONS[info.item_type], removable)
        self.item: Item = (info.item_type, info.item_id)
        self.setToolTip(f"{item_kind(info.item_type)}: {info.name}" + (f"\n{info.place}" if info.place else ""))
        self._pressed: QtCore.QPointF | None = None

    def mousePressEvent(self, event):
        self._pressed = event.position() if event.button() == Qt.MouseButton.LeftButton else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pressed is None or (event.position() - self._pressed).manhattanLength() \
                < QtWidgets.QApplication.startDragDistance():
            return
        self._pressed = None
        drag = QtGui.QDrag(self)
        mime = QtCore.QMimeData()
        mime.setData(ITEM_MIME, f"{self.item[0]}:{self.item[1]}".encode())
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.exec(Qt.DropAction.CopyAction)


def tree_item(row: QtWidgets.QTreeWidgetItem | None) -> Item | None:
    """Code or category behind a row of QualCoder's code tree: column 1 is cid:3 or catid:7."""

    kind, _, id_ = (row.text(1) if row is not None else "").partition(":")
    if not id_.isdigit() or kind not in ('cid', 'catid'):
        return None
    return ('code' if kind == 'cid' else 'category', int(id_))


def dragged_items(event: QtGui.QDropEvent) -> list[Item]:
    """Items of a chip or of QualCoder's code tree."""

    if event.mimeData().hasFormat(ITEM_MIME):
        item_type, _, id_ = bytes(event.mimeData().data(ITEM_MIME)).decode().partition(":")
        return [(item_type, int(id_))]
    source = event.source()
    if isinstance(source, QtWidgets.QTreeWidget) and source.columnCount() > 1:
        items = [tree_item(row) for row in source.selectedItems() or [source.currentItem()]]
        return [i for i in items if i is not None]
    return []


def accept_copy(event: QtGui.QDropEvent) -> None:
    """Accept a drop without moving: the code tree would remove its row after a move."""

    copy = event.possibleActions() & Qt.DropAction.CopyAction
    event.setDropAction(Qt.DropAction.CopyAction if copy else Qt.DropAction.IgnoreAction)
    event.accept()


class DropTarget:
    """Mixin for widgets that take items. Subclasses implement take_items() and may show the state."""

    def take_items(self, items: list[Item]) -> None:
        raise NotImplementedError

    def set_active(self, active: bool) -> None:
        pass

    def dragEnterEvent(self, event):
        if dragged_items(event):
            self.set_active(True)
            accept_copy(event)

    def dragMoveEvent(self, event):
        accept_copy(event)

    def dragLeaveEvent(self, event):
        self.set_active(False)

    def dropEvent(self, event):
        self.set_active(False)
        items = dragged_items(event)
        accept_copy(event)
        self.take_items(items)


# ---- passages ------------------------------------------------------------------------------

def passage_text(passage: Passage) -> str:
    if passage.kind == 'text':
        return " ".join((passage.seltext or "").split())
    return tr("Area") if passage.kind == 'image' else tr("Section")


def quote(model: RelationsModel, passage: Passage, color: str | None) -> w.Quote:
    name, kind = model.source_info(passage.fid)
    if passage.needs_review:
        name += " · " + tr("position has to be checked")
    return w.Quote(passage_text(passage), name, color, kind)


# ---- questions -----------------------------------------------------------------------------

class Question(w.PaneDialog):
    """Short question or message. The buttons say what happens, value is the chosen one."""

    def __init__(self, parent, title: str, text: str, choices: list[tuple[object, str, str]], base_size=None):
        """Args:
            choices: value, text and kind of each button; the first one is chosen with Esc
        """

        super().__init__(parent, base_size=base_size)
        self.setWindowTitle(title)
        self.value = choices[0][0]
        buttons = w.hbox(None)
        for value, button_text, kind in choices:
            button = w.Button(button_text, kind)
            button.clicked.connect(lambda _=False, v=value: self._choose(v))
            buttons.addWidget(button)
        button.setDefault(True)
        self.setLayout(w.vbox(w.label(title, 'heading', wrap=True), w.label(text, wrap=True), buttons,
                              spacing=t.SPACE_M, margin=t.SPACE_L))
        self.setMinimumWidth(460)

    def showEvent(self, event):
        super().showEvent(event)
        # Only now the fonts are known: as high as the wrapped text needs.
        self.resize(self.width(), self.layout().totalHeightForWidth(self.width()))

    def _choose(self, value: object) -> None:
        self.value = value
        self.accept()


def ask(parent, title: str, text: str, action: str, kind: str = 'primary') -> bool:
    """Yes or no. kind='danger' for steps that cannot be undone."""

    dialog = Question(parent, title, text, [(False, tr("Cancel"), 'quiet'), (True, action, kind)])
    dialog.exec()
    return bool(dialog.value)


def inform(parent, title: str, text: str) -> None:
    Question(parent, title, text, [(None, tr("OK"), 'primary')]).exec()


# ---- filters (REL-20, REL-22) ----------------------------------------------------------------

def filter_box(name: str, changed) -> w.ComboBox:
    box = w.ComboBox()
    box.setAccessibleName(name)
    box.setToolTip(name)
    box.setSizeAdjustPolicy(box.SizeAdjustPolicy.AdjustToContents)
    box.setMaximumWidth(220)
    box.activated.connect(lambda: changed())
    return box


def status_box(changed) -> w.ComboBox:
    box = filter_box(tr("Status"), changed)
    fill_box(box, tr("Every status"), [*status_choices(), ('incomplete', tr("Incomplete"))])
    return box


def status_filter(box: w.ComboBox) -> dict:
    """Arguments for RelationsModel.list_relations()."""

    status = box.currentData()
    return {'incomplete': True} if status == 'incomplete' else {'status': status}


def fill_box(box: w.ComboBox, every: str, entries: list[tuple[object, str]]) -> None:
    """Fill a filter anew and keep what is chosen."""

    current = box.currentData()
    box.clear()
    box.addItem(every, None)
    for value, text in entries:
        box.addItem(text, value)
    box.setCurrentIndex(max(0, box.findData(current)) if current is not None else 0)


# ---- search (UI-02, REL-05) ----------------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    """Row of a search list."""
    key: object
    text: str
    color: str | None = None
    icon_name: str | None = None
    note: str = ""
    code: bool = False


def item_entries(model: RelationsModel, text: str) -> list[Entry]:
    return [Entry((i.item_type, i.item_id), i.name, i.color if i.item_type == 'code' else None,
                  ITEM_ICONS.get(i.item_type), i.place, i.item_type == 'code') for i in model.search_items(text)]


def type_entries(model: RelationsModel, text: str) -> list[Entry]:
    wanted = text.strip().casefold()
    return [Entry(r.rtid, r.name, r.color or t.RELATION_COLORS[0], note=r.groupname or "")
            for r in model.list_types() if wanted in f"{r.name} {r.inverse_name or ''}".casefold()]


class SearchPopup(w.PaneDialog):
    """Search field with the matching entries below it. Return takes the marked one."""

    picked = pyqtSignal(object)
    create = pyqtSignal(str)

    def __init__(self, parent, placeholder: str, find, create_text: str = "", base_size=None):
        """Args:
            find: function from the typed text to a list of Entry
            create_text: label of the row that makes something new from the typed text
        """

        super().__init__(parent, base_size=base_size)
        self.setWindowFlags(Qt.WindowType.Popup)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._find, self._create_text = find, create_text
        self.field = w.SearchField(placeholder)
        self.list = w.Tree()
        self.list.setRootIsDecorated(False)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setLayout(w.vbox(self.field, self.list, margin=t.SPACE_S))
        self.field.textChanged.connect(self.refresh)
        self.field.installEventFilter(self)
        self.list.itemClicked.connect(self._take)
        self.resize(360, 340)
        self.refresh()

    def refresh(self) -> None:
        self.list.clear()
        text = self.field.text().strip()
        for entry in self._find(text):
            row = w.fill_row(QtWidgets.QTreeWidgetItem(self.list, [entry.text]), None, entry.color, entry.icon_name,
                             code=entry.code, note=entry.note)
            row.setData(0, Qt.ItemDataRole.UserRole, entry.key)
        if self._create_text:
            name = f"{self._create_text} " + tr("“%s”") % text if text else self._create_text + " …"
            w.fill_row(QtWidgets.QTreeWidgetItem(self.list, [name]), icon_name='add')
        self.list.setCurrentItem(self.list.topLevelItem(0))

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QtCore.QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                step = 1 if event.key() == Qt.Key.Key_Down else -1
                row = self.list.indexOfTopLevelItem(self.list.currentItem()) + step
                if 0 <= row < self.list.topLevelItemCount():
                    self.list.setCurrentItem(self.list.topLevelItem(row))
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._take(self.list.currentItem())
                return True
        return False

    def _take(self, row) -> None:
        if row is None:
            return
        key, text = row.data(0, Qt.ItemDataRole.UserRole), self.field.text().strip()
        self.close()
        if key is None:
            self.create.emit(text)
        else:
            self.picked.emit(key)

    def open_below(self, widget: QtWidgets.QWidget) -> None:
        """Show the popup at a button, inside the screen."""

        position = widget.mapToGlobal(QtCore.QPoint(0, widget.height() + 2))
        screen = widget.screen().availableGeometry()
        position.setX(max(screen.left(), min(position.x(), screen.right() - self.width())))
        position.setY(max(screen.top(), min(position.y(), screen.bottom() - self.height())))
        self.move(position)
        self.show()
        self.field.setFocus()
