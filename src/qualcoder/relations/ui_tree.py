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

"""Relation system beside the code tree (UI-01): groups, relation types, relations.

Dragging a type onto a group moves it there. Dragging a relation onto another type opens its
card with the new type, because roles may have to be assigned anew."""

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from . import templates
from .model import RelationsError
from .ui_common import SearchPopup, ask, inform, type_entries
from .ui_type import TemplateDialog, TypeDialog

KEY_ROLE = Qt.ItemDataRole.UserRole  # ('group', name), ('type', rtid) or ('relation', relid)


class SystemTree(w.Tree):
    """The tree itself, with drag and drop between its own rows only."""

    def __init__(self):
        super().__init__()
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(self.DragDropMode.DragDrop)
        self.setDropIndicatorShown(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.on_drop = None  # function(dragged key, target key)

    @staticmethod
    def key(row: QtWidgets.QTreeWidgetItem | None) -> tuple:
        return tuple(row.data(0, KEY_ROLE)) if row is not None else ('', None)

    def _target(self, event) -> tuple | None:
        """Key of the row a dragged row may be dropped on."""

        if event.source() is not self:
            return None
        row, dragged = self.itemAt(event.position().toPoint()), self.key(self.currentItem())
        wanted = {'type': 'group', 'relation': 'type'}.get(dragged[0])
        while row is not None and self.key(row)[0] != wanted:
            row = row.parent()  # onto a relation means onto its type
        if row is None or wanted is None:
            return None
        return None if row is self.currentItem().parent() else self.key(row)

    def dragEnterEvent(self, event):
        if event.source() is self:
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if self._target(event) is None:
            event.ignore()
        else:
            event.acceptProposedAction()

    def dropEvent(self, event):
        target = self._target(event)
        event.setDropAction(Qt.DropAction.IgnoreAction)  # the tree is filled anew, no row moves by itself
        event.accept()
        if target is not None and self.on_drop:
            dragged = self.key(self.currentItem())
            QtCore.QTimer.singleShot(0, lambda: self.on_drop(dragged, target))


class RelationTree(w.Pane):
    """Pane with the tree, a search field and the button for new types."""

    def __init__(self, views):
        super().__init__(base_size=views.base_size)
        self.views = views
        self.setProperty('kind', 'sidebar')
        self.setMinimumWidth(220)
        self.search = w.SearchField(tr("Search relations"))
        self.search.textChanged.connect(self.refresh)
        self.tree = SystemTree()
        self.tree.on_drop = self.dropped
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemDoubleClicked.connect(lambda row: self.open_row(row))
        self.tree.installEventFilter(self)
        start = w.Button(tr("Add starter set"), 'primary')
        start.clicked.connect(self.add_starter_set)
        self.empty = w.EmptyState('relation', tr("No relation types yet"),
                                  tr("A relation type says how codes, categories and passages are connected, "
                                     "e.g. “causes”."), start)
        new = w.Button(tr("New type"), 'quiet', 'add')
        new.clicked.connect(lambda: self.new_type())
        self.more = w.IconButton('more', tr("More"))
        self.more.clicked.connect(lambda: self._more_menu().popup(QtGui.QCursor.pos()))
        self.setLayout(w.vbox(self.search, self.tree, self.empty, w.hbox(new, None, self.more, spacing=2),
                              margin=t.SPACE_M))
        self.refresh()

    # ---- content ---------------------------------------------------------------------------

    def refresh(self) -> None:
        """Fill the tree anew; open branches, the current row and the position stay."""

        tree, model = self.tree, self.views.model
        closed, current = set(), tree.key(tree.currentItem())
        for row in self._rows():
            if row.childCount() and not row.isExpanded():
                closed.add(tree.key(row))
        known = {tree.key(row) for row in self._rows()}
        scroll = tree.verticalScrollBar().value()
        tree.setUpdatesEnabled(False)
        tree.clear()
        types = model.list_types() if model else []
        relations: dict[int, list] = {}
        for relation in model.list_relations() if model else []:
            relations.setdefault(relation.rtid, []).append((model.relation_label(relation.relid), relation))
        wanted = self.search.text().strip().casefold()
        groups: dict[str, QtWidgets.QTreeWidgetItem] = {}
        for rel_type in types:
            found = relations.get(rel_type.rtid, [])
            if wanted and wanted not in f"{rel_type.name} {rel_type.inverse_name or ''}".casefold():
                found = [f for f in found if wanted in f[0].casefold()]
                if not found:
                    continue
            group = rel_type.groupname or tr("Without group")
            if group not in groups:
                groups[group] = self._row(tree, group, ('group', rel_type.groupname or ""), icon_name='group', bold=True)
            type_row = self._row(groups[group], rel_type.name, ('type', rel_type.rtid),
                                 count=sum(r.evidence for _, r in found), color=rel_type.color or t.RELATION_COLORS[0])
            if rel_type.memo:
                type_row.setToolTip(0, f"{rel_type.name}\n{rel_type.memo}")
            for label, relation in sorted(found, key=lambda f: f[0].casefold()):
                self._row(type_row, label, ('relation', relation.relid), count=relation.evidence,
                          warning=tr("Incomplete: a role has too few members") if relation.incomplete else "")
        for row in self._rows():
            key = tree.key(row)
            # Types start closed once they hold many relations, everything else starts open.
            is_open = key not in closed if key in known else key[0] == 'group' or row.childCount() <= 12
            row.setExpanded(bool(wanted) or is_open)
            if key == current:
                tree.setCurrentItem(row)
        tree.setUpdatesEnabled(True)
        tree.verticalScrollBar().setValue(scroll)
        self.tree.setVisible(bool(types))
        self.search.setVisible(bool(types))
        self.empty.setVisible(not types)

    @staticmethod
    def _row(parent, text: str, key: tuple, **look) -> QtWidgets.QTreeWidgetItem:
        row = w.fill_row(QtWidgets.QTreeWidgetItem(parent, [text]), **look)
        row.setData(0, KEY_ROLE, key)
        flags = row.flags() | Qt.ItemFlag.ItemIsDropEnabled
        row.setFlags(flags & ~Qt.ItemFlag.ItemIsDragEnabled if key[0] == 'group'
                     else flags | Qt.ItemFlag.ItemIsDragEnabled)
        return row

    def _rows(self) -> list[QtWidgets.QTreeWidgetItem]:
        iterator = QtWidgets.QTreeWidgetItemIterator(self.tree)
        rows = []
        while iterator.value():
            rows.append(iterator.value())
            iterator += 1
        return rows

    def select(self, key: tuple) -> None:
        for row in self._rows():
            if self.tree.key(row) == key:
                self.tree.setCurrentItem(row)

    # ---- actions ---------------------------------------------------------------------------

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QtCore.QEvent.Type.KeyPress:
            row = self.tree.currentItem()
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and row is not None:
                self.open_row(row)
                return True
            if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and row is not None:
                kind, id_ = self.tree.key(row)
                if kind == 'type':
                    self.delete_type(id_)
                elif kind == 'relation':
                    self.views.delete_relation(id_)
                return True
        return False

    def open_row(self, row: QtWidgets.QTreeWidgetItem) -> None:
        kind, id_ = self.tree.key(row)
        if kind == 'relation':
            self.views.open_relation(id_)

    def _menu(self, position) -> None:
        kind, id_ = self.tree.key(self.tree.itemAt(position))
        menu = self.menu_for(kind, id_)
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def menu_for(self, kind: str, id_) -> QtWidgets.QMenu:
        menu = QtWidgets.QMenu(self)
        if kind == 'relation':
            menu.addAction(tr("Open")).triggered.connect(lambda: self.views.open_relation(id_))
            menu.addAction(tr("Report …")).triggered.connect(
                lambda: self.views.export_report([id_], self.views.model.relation_label(id_), self))
            menu.addAction(tr("Delete …")).triggered.connect(lambda: self.views.delete_relation(id_))
        elif kind == 'type':
            menu.addAction(tr("New relation of this type")).triggered.connect(
                lambda: self.views.open_relation(None, rtid=id_))
            menu.addAction(tr("Edit type …")).triggered.connect(lambda: self.edit_type(id_))
            relids = [r.relid for r in self.views.model.list_relations(rtid=id_)]
            action = menu.addAction(tr("Report …"))
            action.triggered.connect(
                lambda: self.views.export_report(relids, self.views.model.get_type(id_).name, self))
            action.setEnabled(bool(relids))
            menu.addAction(tr("Merge into another type …")).triggered.connect(lambda: self.merge_type(id_))
            menu.addAction(tr("Delete type …")).triggered.connect(lambda: self.delete_type(id_))
        elif kind == 'group':
            menu.addAction(tr("New type in this group")).triggered.connect(lambda: self.new_type(id_))
            if id_:
                menu.addAction(tr("Rename group …")).triggered.connect(lambda: self.rename_group(id_))
                menu.addAction(tr("Dissolve group")).triggered.connect(lambda: self.set_group(id_, None))
        else:
            return self._more_menu()
        return menu

    def _more_menu(self) -> QtWidgets.QMenu:
        menu = QtWidgets.QMenu(self)
        menu.addAction(tr("New type …")).triggered.connect(lambda: self.new_type())
        menu.addAction(tr("Templates …")).triggered.connect(self.add_templates)
        menu.addSeparator()
        menu.addAction(tr("Open all")).triggered.connect(self.tree.expandAll)
        menu.addAction(tr("Close all")).triggered.connect(self.tree.collapseAll)
        return menu

    def new_type(self, groupname: str | None = None, name: str = "") -> int | None:
        dialog = TypeDialog(self, self.views.model, name=name, groupname=groupname, base_size=self.views.base_size)
        if not dialog.exec():
            return None
        self.views.changed()
        self.select(('type', dialog.rtid))
        return dialog.rtid

    def edit_type(self, rtid: int) -> None:
        if TypeDialog(self, self.views.model, rtid, base_size=self.views.base_size).exec():
            self.views.changed()

    def delete_type(self, rtid: int) -> None:
        rel_type = self.views.model.get_type(rtid)
        count = len(self.views.model.list_relations(rtid=rtid))
        if count:
            inform(self, tr("This type is in use"),
                   tr("“%(name)s” has %(count)d relations. Delete them first or merge the type into another one.")
                   % {'name': rel_type.name, 'count': count})
        elif ask(self, tr("Delete relation type?"), tr("“%s” will be deleted.") % rel_type.name, tr("Delete"), 'danger'):
            self.views.model.delete_type(rtid)
            self.views.changed()

    def merge_type(self, rtid: int) -> None:
        popup = SearchPopup(self, tr("Merge into …"), lambda text: [
            e for e in type_entries(self.views.model, text) if e.key != rtid], base_size=self.views.base_size)
        popup.picked.connect(lambda target: self.merge_into(rtid, target))
        popup.open_below(self.search)

    def merge_into(self, rtid: int, target: int) -> None:
        model = self.views.model
        names = {'old': model.get_type(rtid).name, 'new': model.get_type(target).name,
                 'count': len(model.list_relations(rtid=rtid))}
        text = tr("%(count)d relations move from “%(old)s” to “%(new)s”, then “%(old)s” is deleted. Roles with the same "
                  "name are joined, others are added to “%(new)s”. This cannot be undone.")
        if ask(self, tr("Merge relation types?"), text % names, tr("Merge"), 'danger'):
            model.merge_types(rtid, target)
            self.views.changed()

    def rename_group(self, name: str) -> None:
        text, ok = QtWidgets.QInputDialog.getText(self, tr("Rename group"), tr("Name"), text=name)
        if ok and text.strip():
            self.set_group(name, text)

    def set_group(self, name: str, new_name: str | None) -> None:
        model = self.views.model
        model.move_to_group([r.rtid for r in model.list_types() if r.groupname == name], new_name)
        self.views.changed()

    def add_templates(self) -> None:
        if TemplateDialog(self, self.views.model, self.views.base_size).exec():
            self.views.changed()

    def add_starter_set(self) -> None:
        templates.add_types(self.views.model, templates.starter_set())
        self.views.changed()

    def dropped(self, dragged: tuple, target: tuple) -> None:
        try:
            if dragged[0] == 'type':
                self.views.model.move_to_group([dragged[1]], target[1])
                self.views.changed()
            else:
                self.views.open_relation(dragged[1], rtid=target[1])
        except RelationsError as err:
            inform(self, tr("Not possible"), str(err))
