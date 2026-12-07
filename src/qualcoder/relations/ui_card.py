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

"""Relation card (UI-02, REL-05 to REL-08, REL-10, REL-11, REL-15): one relation with its type,
members, evidence, status and weight.

The card is not modal, so members can be dragged from the code tree and documents can be
read meanwhile. Nothing is stored before "Save"."""

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from .model import RelationsError, RelType, Role
from .ui_common import (
    DropTarget,
    Item,
    ItemChip,
    Question,
    SearchPopup,
    ask,
    inform,
    item_entries,
    quote,
    status_choices,
    type_entries,
)


def role_rule(role: Role) -> str:
    """Short text for the number of members a role takes."""

    if role.max_count is not None:
        if role.max_count == role.min_count:
            return tr("exactly %d") % role.max_count
        if role.min_count:
            return f"{role.min_count}–{role.max_count}"
        return tr("at most %d") % role.max_count
    if role.min_count > 1:
        return tr("at least %d") % role.min_count
    return "" if role.min_count else tr("optional")


class RoleBox(DropTarget, w.RoleField):
    """Role of the card; its chips are the members."""

    changed = pyqtSignal()
    items_dropped = pyqtSignal(list)

    def __init__(self, role: Role):
        super().__init__(role.name, role_rule(role))
        self.role = role
        self.setAcceptDrops(True)
        self.setAccessibleName(role.name)

    def items(self) -> list[Item]:
        return [chip.item for chip in self.chips()]

    def add(self, chip: ItemChip) -> None:
        self.add_chip(chip)
        chip.removed.connect(self.changed)

    def take_items(self, items: list[Item]) -> None:
        self.items_dropped.emit(items)


class EvidenceRow(QtWidgets.QWidget):
    """A passage with its comment."""

    changed = pyqtSignal()
    removed = pyqtSignal()

    def __init__(self, views, passage, comment: str | None, color: str | None):
        super().__init__()
        self.setProperty('kind', 'plain')
        self.psid = passage.psid
        self.quote = shown = quote(views.model, passage, color)
        shown.setToolTip(tr("Show in the source"))
        shown.clicked.connect(lambda: views.go_to(passage.psid))
        self.comment = QtWidgets.QLineEdit(comment or "")
        self.comment.setPlaceholderText(tr("Comment"))
        self.comment.textEdited.connect(self.changed)
        remove = w.IconButton('remove', tr("Remove evidence"))
        remove.clicked.connect(self.removed)
        top = w.hbox(shown, remove)
        top.setStretch(0, 1)
        top.setAlignment(remove, Qt.AlignmentFlag.AlignTop)
        below = w.hbox(self.comment)
        below.setContentsMargins(t.SPACE_M, 0, 0, 0)
        self.setLayout(w.vbox(top, below, spacing=t.SPACE_XS))


class RelationCard(w.PaneDialog):
    """Window for one relation."""

    saved = pyqtSignal(int)

    def __init__(self, parent, views, relid: int | None = None, rtid: int | None = None,
                 items: list[Item] = (), evidence: list[tuple[int, str]] = ()):
        """Args:
            relid: None for a new relation
            rtid: type to begin with, also a new type for an existing relation
            items: collected or suggested members that still need a role (REL-09, UI-04)
            evidence: further evidence as (psid, comment)
        """

        super().__init__(parent, base_size=views.base_size)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.views, self.relid = views, relid
        self._dirty, self._color, self._error = False, None, ""
        self.boxes: list[RoleBox] = []
        self.evidence_rows: list[EvidenceRow] = []
        self.open_items = list(items)
        model = views.model
        relation = model.get_relation(relid) if relid else None
        self.rtid = relation.rtid if relation else None
        self.setWindowTitle(tr("Relation") if relation else tr("New relation"))

        self.ring = w.ColorDot(None, ring=True)
        self.title = QtWidgets.QLineEdit((relation.title if relation else None) or "")
        self.title.setProperty('kind', 'bare')
        self.title.setTextMargins(-2, 0, 0, 0)  # in line with the memo below it
        self.title.setPlaceholderText(tr("New relation") if not relation else tr("Title"))
        self.title.setAccessibleName(tr("Title"))
        self.memo = QtWidgets.QPlainTextEdit((relation.memo if relation else None) or "")
        self.memo.setProperty('kind', 'bare')
        self.memo.setPlaceholderText(tr("Memo"))
        self.memo.setAccessibleName(tr("Memo"))
        self.memo.setTabChangesFocus(True)
        self.memo.document().setDocumentMargin(0)
        self.memo.setFixedHeight(round(3.2 * self.memo.fontMetrics().height()))
        head = QtWidgets.QGridLayout()  # the memo starts below the title, not below the colour
        head.setHorizontalSpacing(t.SPACE_M)
        head.setVerticalSpacing(t.SPACE_XS)
        head.addWidget(self.ring, 0, 0)
        head.addWidget(self.title, 0, 1)
        head.addWidget(self.memo, 1, 1)

        self.type_hint = w.label(tr("Choose a type first, its roles then appear here."), 'hint', wrap=True)
        self._open_area = w.holder(w.vbox(spacing=t.SPACE_XS))
        self._roles = QtWidgets.QGridLayout()
        self._roles.setHorizontalSpacing(t.SPACE_XL)
        self._roles.setVerticalSpacing(t.SPACE_L)
        self._evidence_box = w.vbox(spacing=t.SPACE_M)
        self._evidence_area = w.holder(w.vbox(w.section(tr("Evidence")), self._evidence_box, spacing=t.SPACE_M))

        self.type_button = w.Button(tr("Choose type …"), 'pill')
        self.type_button.clicked.connect(self.choose_type)
        self.status = w.ChoicePill(tr("Status"), status_choices(), relation.status if relation else None)
        self.weight = QtWidgets.QLineEdit(self._weight_text(relation.weight if relation else None))
        self.weight.setPlaceholderText(tr("Weight"))
        self.weight.setAccessibleName(tr("Weight"))
        self.weight.setToolTip(tr("Strength of the relation from -1 to +1, or empty"))
        self.weight.setFixedWidth(84)
        delete = w.IconButton('delete', tr("Delete relation"))
        delete.setVisible(relation is not None)
        delete.clicked.connect(self._delete)
        self.message = w.holder(w.vbox())
        card = w.Card(head, self.message, self._open_area, self.type_hint, self._roles, self._evidence_area,
                      w.hbox(self.type_button, self.status, self.weight, None, delete), spacing=t.SPACE_L)
        cancel, save = w.Button(tr("Cancel"), 'quiet'), w.Button(tr("Save"), 'primary')
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.save)
        for keys in ("Ctrl+Return", "Ctrl+Enter", "Ctrl+S"):
            QtGui.QShortcut(QtGui.QKeySequence(keys), self, self.save)
        content = w.scroll(w.holder(w.vbox(card, None, margin=t.SPACE_XS)))
        bottom = w.hbox(None, cancel, save)
        bottom.setContentsMargins(t.SPACE_L, 0, t.SPACE_L, t.SPACE_M)
        layout = w.vbox(content, bottom, spacing=t.SPACE_XS)
        layout.setStretch(0, 1)
        self.setLayout(layout)
        self.resize(680, 620)

        if self.rtid or rtid:
            self._build_roles(model.get_type(self.rtid or rtid))
            for member in relation.members if relation else []:
                box = next(b for b in self.boxes if b.role.roleid == member.roleid)
                self._add_chip(box, (member.item_type, member.item_id))
        for old in relation.evidence if relation else []:
            self._add_evidence(old.psid, old.comment)
        self._stored_psids = {row.psid for row in self.evidence_rows}
        for psid, comment in evidence:
            self._add_evidence(psid, comment)
        self._show_open_items()
        self._evidence_area.setVisible(bool(self.evidence_rows))
        if relation and rtid and rtid != relation.rtid:
            self.set_type(rtid)
        for signal in (self.title.textEdited, self.memo.textChanged, self.status.changed, self.weight.textEdited):
            signal.connect(self._touch)
        self.title.setFocus()

    # ---- type and roles ----------------------------------------------------------------------

    def choose_type(self) -> None:
        popup = SearchPopup(self, tr("Search type"), lambda text: type_entries(self.views.model, text),
                            tr("New type"), self.views.base_size)
        popup.picked.connect(self.set_type)
        popup.create.connect(self._new_type)
        popup.open_below(self.type_button)

    def _new_type(self, name: str) -> None:
        rtid = self.views.new_type(self, name)
        if rtid:
            self.set_type(rtid)

    def set_type(self, rtid: int) -> None:
        """Change the type; members go to the role with the same name, otherwise to the role at
        the same place, and the rest waits above for a role."""

        if rtid == self.rtid:
            return
        before = [(box.role.name.casefold(), box.items()) for box in self.boxes]
        self._build_roles(self.views.model.get_type(rtid))
        names = {box.role.name.casefold(): box for box in self.boxes}
        for i, (name, items) in enumerate(before):
            box = names.get(name) or (self.boxes[i] if i < len(self.boxes) else None)
            for item in items:
                if box is None:
                    self.open_items.append(item)
                else:
                    self._add_chip(box, item)
        self._show_open_items()
        self._touch()

    def _build_roles(self, rel_type: RelType) -> None:
        for box in self.boxes:
            self._roles.removeWidget(box)
            box.hide()
            box.deleteLater()
        self.rtid, self.boxes = rel_type.rtid, []
        self.ring.set_color(rel_type.color or t.RELATION_COLORS[0])
        self._color = rel_type.color
        self.type_button.setText(rel_type.name)
        self.type_button.setToolTip(rel_type.memo or tr("Type"))
        self.type_hint.hide()
        for row in self.evidence_rows:
            row.quote.set_color(rel_type.color)
        columns = min(3, len(rel_type.roles))
        for i, role in enumerate(rel_type.roles):
            box = RoleBox(role)
            box.add_clicked.connect(lambda b=box: self._search_member(b))
            box.items_dropped.connect(lambda items, b=box: self.assign(b, items))
            box.changed.connect(self._touch)
            self._roles.addWidget(box, i // columns, i % columns)
            self.boxes.append(box)
        for i in range(3):
            self._roles.setColumnStretch(i, 1 if i < columns else 0)

    def _search_member(self, box: RoleBox) -> None:
        popup = SearchPopup(self, tr("Search codes, categories and segments"),
                            lambda text: item_entries(self.views.model, text), base_size=self.views.base_size)
        popup.picked.connect(lambda item: self.assign(box, [item]))
        popup.open_below(box)

    def _add_chip(self, box: RoleBox, item: Item) -> None:
        info = self.views.model.item_info(*item)
        if info is not None and item not in box.items():
            box.add(ItemChip(info))

    def assign(self, box: RoleBox, items: list[Item]) -> None:
        """Put items into a role. An item may be in several roles, but only once in each (REL-07)."""

        for item in items:
            self._add_chip(box, item)
            if item in self.open_items:
                self.open_items.remove(item)
        self._show_open_items()
        self._touch()

    def _show_open_items(self) -> None:
        """Items without a role: one click on the name of a role assigns them."""

        self._clear(self._open_area.layout())
        self._open_area.setVisible(bool(self.open_items))
        if not self.open_items:
            return
        self._open_area.layout().addWidget(w.section(tr("Not assigned yet")))
        for item in list(self.open_items):
            info = self.views.model.item_info(*item)
            if info is None:
                self.open_items.remove(item)
                continue
            chip = ItemChip(info)
            chip.removed.connect(lambda i=item: self._drop_open(i))
            row = w.hbox(chip, spacing=t.SPACE_XS)
            row.setStretch(0, 1)
            if 0 < len(self.boxes) <= 3:
                for box in self.boxes:
                    button = w.Button(box.role.name, 'pill')
                    button.clicked.connect(lambda _=False, b=box, i=item: self.assign(b, [i]))
                    row.addWidget(button)
            elif self.boxes:
                button, menu = w.Button(tr("Choose role …"), 'pill'), QtWidgets.QMenu(self)
                for box in self.boxes:
                    menu.addAction(box.role.name).triggered.connect(lambda _=False, b=box, i=item: self.assign(b, [i]))
                button.setMenu(menu)
                row.addWidget(button)
            self._open_area.layout().addWidget(w.holder(row))

    def _drop_open(self, item: Item) -> None:
        self.open_items.remove(item)
        QtCore.QTimer.singleShot(0, self._show_open_items)  # the chip is still handling its click

    @staticmethod
    def _clear(layout) -> None:
        while layout.count():
            widget = layout.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()

    # ---- evidence ----------------------------------------------------------------------------

    def _add_evidence(self, psid: int, comment: str | None) -> None:
        passage = self.views.model.get_passage(psid)
        if passage is None or psid in {row.psid for row in self.evidence_rows}:
            return
        row = EvidenceRow(self.views, passage, comment, self._color)
        row.changed.connect(self._touch)
        row.removed.connect(lambda: (self._remove_evidence(row), self._touch()))
        self.evidence_rows.append(row)
        self._evidence_box.addWidget(row)
        self._evidence_area.show()

    def _remove_evidence(self, row: EvidenceRow) -> None:
        self.evidence_rows.remove(row)
        self._evidence_box.removeWidget(row)
        row.hide()
        row.deleteLater()
        self._evidence_area.setVisible(bool(self.evidence_rows))

    def project_changed(self) -> None:
        """Something changed elsewhere while the card is open: deleted items go, and evidence
        coded in a document meanwhile comes in, without touching the other edits."""

        model = self.views.model
        if self.relid and model.get_relation(self.relid) is None:
            self._dirty = False
            self.close()
            return
        if self.rtid and model.get_type(self.rtid) is None:
            self._dirty = False
            self.close()
            return
        for box in self.boxes:
            for chip in box.chips():
                if not model.item_exists(*chip.item):
                    box.remove_chip(chip)
        self._show_open_items()
        if self.relid:
            stored = {e.psid: e.comment for e in model.evidence(self.relid)}
            for row in list(self.evidence_rows):
                if row.psid in self._stored_psids and row.psid not in stored:
                    self._remove_evidence(row)
            for psid in stored.keys() - self._stored_psids:
                self._add_evidence(psid, stored[psid])
            self._stored_psids = set(stored)

    # ---- save --------------------------------------------------------------------------------

    @staticmethod
    def _weight_text(weight: float | None) -> str:
        return "" if weight is None else QtCore.QLocale().toString(float(weight), 'g', 6)

    def _weight_value(self) -> float | None:
        text = self.weight.text().strip()
        if not text:
            return None
        try:
            return float(text.replace("−", "-").replace(",", "."))
        except ValueError:
            raise RelationsError(tr("The weight must lie between -1 and +1.")) from None

    def _touch(self, *_args) -> None:
        self._dirty = True

    def save(self) -> None:
        self._clear(self.message.layout())
        try:
            if self.rtid is None:
                raise RelationsError(tr("Choose a type first."))
            members = [(box.role.roleid, *item) for box in self.boxes for item in box.items()]
            if not members:
                raise RelationsError(tr("Add at least one member to a role."))
            relid = self.views.model.save_relation(
                self.relid, self.rtid, members,
                [(row.psid, row.comment.text().strip() or None) for row in self.evidence_rows],
                title=self.title.text().strip() or None, memo=self.memo.toPlainText().strip() or None,
                status=self.status.value(), weight=self._weight_value())
        except RelationsError as err:
            self._error = str(err)
            self.message.layout().addWidget(w.Banner(self._error, 'danger'))
            return
        self._dirty = False
        self.relid = relid
        self.accept()
        self.saved.emit(relid)
        self.views.changed()

    def _delete(self) -> None:
        if self.views.delete_relation(self.relid, self):
            self._dirty = False
            self.close()

    def finish_before_close(self) -> None:
        """The project is being closed: last chance to keep the changes."""

        if self._dirty:
            question = Question(self, tr("Save the relation?"), tr("The project is being closed and this relation has "
                                                                   "unsaved changes."),
                                [(False, tr("Discard"), 'quiet'), (True, tr("Save"), 'primary')], self.views.base_size)
            question.exec()
            if question.value:
                self.save()
                if self._dirty:
                    inform(self, tr("The relation could not be saved"), self._error)
        self._dirty = False
        self.close()

    def reject(self) -> None:
        if self._dirty and not ask(self, tr("Discard changes?"), tr("The changes to this relation are not saved."),
                                   tr("Discard"), 'danger'):
            return
        self._dirty = False
        super().reject()

    def closeEvent(self, event):
        if self._dirty:
            self.reject()
            if self._dirty:
                event.ignore()
                return
        super().closeEvent(event)
