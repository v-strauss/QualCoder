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

"""Dialogs for the catalogue of relation types: edit a type (REL-01 to REL-03, REL-05), take
over templates (REL-04)."""

from PyQt6 import QtGui, QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from . import templates
from .model import RelationsError, RelationsModel


class ColorChoice(QtWidgets.QWidget):
    """The suggested colours as rings; a colour from elsewhere is kept as a further one."""

    def __init__(self, color: str):
        super().__init__()
        self.setProperty('kind', 'plain')
        self._group = QtWidgets.QButtonGroup(self)
        colors = list(t.RELATION_COLORS)
        if color not in colors:
            colors.append(color)
        self._colors = colors
        layout = w.hbox(spacing=2)
        for i, value in enumerate(colors):
            button = _ColorButton(value)
            button.setAccessibleName(f"{tr('Colour')} {i + 1}")
            self._group.addButton(button, i)
            layout.addWidget(button)
        layout.addStretch(1)
        self.setLayout(layout)
        self._group.button(colors.index(color)).setChecked(True)

    def value(self) -> str:
        return self._colors[self._group.checkedId()]


class _ColorButton(QtWidgets.QToolButton):
    def __init__(self, color: str):
        super().__init__()
        self._color = color
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(26, 26)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QtGui.QPainter(self)
        w.draw_dot(painter, self.rect().toRectF().adjusted(6, 6, -6, -6), self._color, w.theme_of(self), ring=True)


class RoleRow(QtWidgets.QWidget):
    """Name of a role and how many members it takes."""

    removed = pyqtSignal()

    def __init__(self, name: str = "", min_count: int = 1, max_count: int | None = None, roleid: int | None = None):
        super().__init__()
        self.setProperty('kind', 'plain')
        self.roleid = roleid
        self.name = QtWidgets.QLineEdit(name)
        self.name.setPlaceholderText(tr("Name of the role"))
        self.min = self._numbers([(n, f"{tr('at least')} {n}") for n in range(10)], min_count, tr("at least"),
                                 tr("Minimum number"))
        self.max = self._numbers([(None, tr("no maximum"))] + [(n, f"{tr('at most')} {n}") for n in range(1, 10)],
                                 max_count, tr("at most"), tr("Maximum number"))
        self.button = w.IconButton('remove', tr("Remove role"))
        self.button.clicked.connect(self.removed)
        layout = w.hbox(self.name, self.min, self.max, self.button)
        layout.setStretch(0, 1)
        self.setLayout(layout)

    @staticmethod
    def _numbers(choices, value, prefix, name) -> w.ComboBox:
        box = w.ComboBox()
        box.setAccessibleName(name)
        for number, text in choices:
            box.addItem(text, number)
        if value not in [c[0] for c in choices]:
            box.addItem(f"{prefix} {value}", value)
        box.setCurrentIndex([box.itemData(i) for i in range(box.count())].index(value))
        return box

    def values(self) -> dict:
        return {'roleid': self.roleid, 'name': self.name.text().strip(), 'min_count': self.min.currentData(),
                'max_count': self.max.currentData()}


class TypeDialog(w.PaneDialog):
    """Create or edit a relation type. After accept() rtid is the type."""

    def __init__(self, parent, model: RelationsModel, rtid: int | None = None, name: str = "",
                 groupname: str | None = None, base_size: int | None = None):
        super().__init__(parent, base_size=base_size)
        self.model, self.rtid = model, rtid
        rel_type = model.get_type(rtid) if rtid else None
        types = model.list_types()
        self.setWindowTitle(tr("Edit relation type") if rel_type else tr("New relation type"))

        self.name = QtWidgets.QLineEdit(rel_type.name if rel_type else name)
        self.name.setPlaceholderText(tr("Name, e.g. causes"))
        self.directed = w.Segmented([(True, tr("Directed")), (False, tr("Undirected"))],
                                    rel_type.directed if rel_type else True)
        self.inverse = QtWidgets.QLineEdit((rel_type.inverse_name if rel_type else None) or "")
        self.inverse.setPlaceholderText(tr("Read the other way round, e.g. is caused by"))
        self.group = w.ComboBox()
        self.group.setEditable(True)
        self.group.addItems([""] + sorted({r.groupname for r in types if r.groupname}, key=str.casefold))
        self.group.setCurrentText((rel_type.groupname if rel_type else groupname) or "")
        self.group.lineEdit().setPlaceholderText(tr("No group"))
        used = [r.color for r in types]
        free = next((c for c in t.RELATION_COLORS if c not in used), t.RELATION_COLORS[len(types) % 8])
        self.color = ColorChoice((rel_type.color if rel_type else None) or free)
        self.memo = QtWidgets.QPlainTextEdit((rel_type.memo if rel_type else None) or "")
        self.memo.setPlaceholderText(tr("Definition: when does this type apply?"))
        self.memo.setTabChangesFocus(True)
        self.memo.setFixedHeight(90)
        self.error = w.label("", 'hint', wrap=True)
        self.error.hide()

        self.rows: list[RoleRow] = []
        self._role_box = w.vbox()
        for role in rel_type.roles if rel_type else []:
            self._add_row(RoleRow(role.name, role.min_count, role.max_count, role.roleid))
        if not rel_type:
            self._default_roles()
        more = w.Button(tr("Add role"), 'quiet', 'add')
        more.clicked.connect(lambda: self._add_row(RoleRow()).name.setFocus())

        form = QtWidgets.QGridLayout()
        form.setHorizontalSpacing(t.SPACE_M)
        form.setVerticalSpacing(t.SPACE_S)
        form.setColumnStretch(1, 1)
        for row, (text, field) in enumerate(((tr("Name"), self.name), (tr("Direction"), self.directed),
                                             (tr("Inverse name"), self.inverse), (tr("Group"), self.group),
                                             (tr("Colour"), self.color))):
            caption = w.label(text, 'hint')
            caption.setBuddy(field)
            form.addWidget(caption, row, 0)
            form.addWidget(field, row, 1)
        cancel, save = w.Button(tr("Cancel"), 'quiet'), w.Button(tr("Save"), 'primary')
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.save)
        save.setDefault(True)
        content = w.holder(w.vbox(w.label(self.windowTitle(), 'title'), form,
                                  w.vbox(w.section(tr("Roles")), self._role_box, w.hbox(more, None)),
                                  w.vbox(w.section(tr("Definition")), self.memo), None,
                                  spacing=t.SPACE_L, margin=t.SPACE_L))
        bottom = w.vbox(self.error, w.hbox(None, cancel, save), margin=t.SPACE_M)
        layout = w.vbox(w.scroll(content), bottom, spacing=0)
        layout.setStretch(0, 1)
        self.setLayout(layout)
        self.resize(580, 640)
        self.directed.changed.connect(self._direction_changed)
        self.inverse.setEnabled(self.directed.value())
        self.name.setFocus()

    def _default_roles(self) -> None:
        if self.directed.value():
            self._add_row(RoleRow(tr("Source")))
            self._add_row(RoleRow(tr("Target")))
        else:
            self._add_row(RoleRow(tr("Participants"), 2))

    def _add_row(self, row: RoleRow) -> RoleRow:
        self.rows.append(row)
        self._role_box.addWidget(row)
        row.removed.connect(lambda: self._remove_row(row))
        return row

    def _remove_row(self, row: RoleRow) -> None:
        self.rows.remove(row)
        self._role_box.removeWidget(row)
        row.hide()
        row.deleteLater()

    def _direction_changed(self, directed: bool) -> None:
        """A new type with untouched roles gets the roles that fit the direction (REL-03)."""

        self.inverse.setEnabled(directed)
        names = [r.name.text() for r in self.rows]
        if self.rtid is None and names in ([tr("Source"), tr("Target")], [tr("Participants")], []):
            for row in list(self.rows):
                self._remove_row(row)
            self._default_roles()

    def save(self) -> None:
        fields = {'name': self.name.text(), 'directed': self.directed.value(),
                  'inverse_name': self.inverse.text().strip() or None,
                  'groupname': self.group.currentText().strip() or None, 'color': self.color.value(),
                  'memo': self.memo.toPlainText().strip() or None}
        roles = [r.values() for r in self.rows]
        try:
            with self.model.write():
                if not roles:
                    raise RelationsError(tr("A relation type needs at least one role."))
                if self.rtid is None:
                    rtid = self.model.create_type(roles=roles, **fields)
                else:
                    rtid = self.rtid
                    self.model.update_type(rtid, **fields)
                    self.model.update_roles(rtid, roles)
        except RelationsError as err:
            self.error.setText(str(err))
            self.error.show()
            return
        self.rtid = rtid
        self.accept()


class TemplateDialog(w.PaneDialog):
    """Choose template types (REL-04). Types whose name exists already cannot be chosen."""

    def __init__(self, parent, model: RelationsModel, base_size: int | None = None):
        super().__init__(parent, base_size=base_size)
        self.setWindowTitle(tr("Templates for relation types"))
        self.model = model
        self.boxes: list[tuple[w.CheckBox, dict]] = []
        content = w.vbox(w.label(self.windowTitle(), 'title'),
                         w.label(tr("Suggestions to start with. You can change or delete every type later."), 'hint',
                                 wrap=True), spacing=t.SPACE_M, margin=t.SPACE_L)
        for title, types in ((tr("Starter set"), templates.starter_set()),
                             (tr("Grounded Theory"), templates.paradigm_model())):
            content.addWidget(w.section(title))
            for values in types:
                box = w.CheckBox(values['name'])
                exists = model.find_type(values['name']) is not None
                box.setChecked(not exists and title == tr("Starter set"))
                box.setEnabled(not exists)
                hint = w.label(tr("Exists already") if exists else values['memo'], 'hint', wrap=True)
                hint.setContentsMargins(22, 0, 0, 0)
                content.addLayout(w.vbox(box, hint, spacing=0))
                self.boxes.append((box, values))
                box.toggled.connect(self._update)
        content.addStretch(1)
        cancel, self.add = w.Button(tr("Cancel"), 'quiet'), w.Button(tr("Add"), 'primary')
        cancel.clicked.connect(self.reject)
        self.add.clicked.connect(self.save)
        self.add.setDefault(True)
        layout = w.vbox(w.scroll(w.holder(content)), w.hbox(None, cancel, self.add, margin=t.SPACE_M), spacing=0)
        layout.setStretch(0, 1)
        self.setLayout(layout)
        self.resize(520, 640)
        self._update()

    def _update(self) -> None:
        self.add.setEnabled(any(box.isChecked() for box, _ in self.boxes))

    def save(self) -> None:
        templates.add_types(self.model, [values for box, values in self.boxes if box.isChecked()])
        self.accept()
