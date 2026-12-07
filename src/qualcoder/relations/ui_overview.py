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

"""Relation overview (REL-20): table of all relations with filters, and its export to xlsx."""

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from PyQt6 import QtCore, QtWidgets
from PyQt6.QtCore import Qt

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from .model import RelationsModel, RelationSummary
from .ui_common import (
    Item,
    SearchPopup,
    inform,
    item_entries,
    item_kind,
    passage_text,
    status_choices,
)


def member_text(model: RelationsModel, relid: int) -> str:
    """Members by role: Cause: A, B; Effect: C"""

    roles: dict[int, list[str]] = {}
    for member in model.members(relid):
        info = model.item_info(member.item_type, member.item_id)
        roles.setdefault(member.roleid, []).append(info.name if info else "?")
    return "; ".join(f"{model.get_role(roleid).name}: {', '.join(names)}" for roleid, names in roles.items())


def export_xlsx(model: RelationsModel, relations: list[RelationSummary], path: str) -> None:
    """Write relations, their members and their evidence on three sheets."""

    status = dict(status_choices())
    labels = {r.relid: model.relation_label(r.relid) for r in relations}
    book = Workbook()
    book.remove(book.active)
    sheets = {
        tr("Relations"): (
            [tr("ID"), tr("Relation"), tr("Type"), tr("Members"), tr("Status"), tr("Weight"), tr("Incomplete"),
             tr("Evidence"), tr("Sources"), tr("Memo"), tr("Coder"), tr("Date")], (8, 34, 20, 60, 14, 10, 14, 10, 10, 50, 14, 20),
            [[r.relid, labels[r.relid], r.type_name, member_text(model, r.relid), status[r.status], r.weight,
              tr("yes") if r.incomplete else "", r.evidence, r.sources, full.memo, full.owner, full.date]
             for r in relations for full in [model.get_relation(r.relid)]]),
        tr("Members"): (
            [tr("ID"), tr("Relation"), tr("Type"), tr("Role"), tr("Kind"), tr("Member"), tr("Place")],
            (8, 34, 20, 18, 18, 50, 24),
            [[r.relid, labels[r.relid], r.type_name, model.get_role(m.roleid).name, item_kind(m.item_type), info.name,
              info.place] for r in relations for m in model.members(r.relid)
             for info in [model.item_info(m.item_type, m.item_id)] if info]),
        tr("Evidence"): (
            [tr("ID"), tr("Relation"), tr("Type"), tr("Source"), tr("From"), tr("To"), tr("Text"), tr("Comment"),
             tr("Coder"), tr("Date")], (8, 34, 20, 24, 10, 10, 70, 40, 14, 20),
            [[r.relid, labels[r.relid], r.type_name, model.source_info(e.passage.fid)[0], e.passage.pos0,
              e.passage.pos1, passage_text(e.passage), e.comment, e.owner, e.date]
             for r in relations for e in model.evidence(r.relid)]),
    }
    for title, (header, widths, rows) in sheets.items():
        sheet = book.create_sheet(title)
        for r, row in enumerate([header, *rows], 1):
            for c, value in enumerate(row, 1):
                cell = sheet.cell(r, c)
                if isinstance(value, str):  # text stays text, also when it begins with =
                    cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
                    cell.data_type = 's'
                    cell.alignment = Alignment(vertical='top', wrap_text=r > 1)
                else:
                    cell.value = value
                    cell.alignment = Alignment(vertical='top')
                if r == 1:
                    cell.font = Font(bold=True)
        for c, width in enumerate(widths, 1):
            sheet.column_dimensions[sheet.cell(1, c).column_letter].width = width
        sheet.freeze_panes = 'A2'
        sheet.auto_filter.ref = sheet.dimensions
    book.save(path)


class _Cell(QtWidgets.QTableWidgetItem):
    """Cell that sorts by a value instead of its text."""

    def __init__(self, text: str, value):
        super().__init__(text)
        self.value = value

    def __lt__(self, other):
        return self.value < other.value


SHORT_COLUMNS = (1, 3, 4, 5, 6)  # as wide as their content


class Overview(w.Pane):
    def __init__(self, views):
        super().__init__(base_size=views.base_size)
        self.views = views
        self.item: Item | None = None
        self.relations: list[RelationSummary] = []
        self.type, self.status, self.source = w.ComboBox(), w.ComboBox(), w.ComboBox()
        for box, name in ((self.type, tr("Type")), (self.status, tr("Status")), (self.source, tr("Source of evidence"))):
            box.setAccessibleName(name)
            box.setToolTip(name)
            box.setSizeAdjustPolicy(box.SizeAdjustPolicy.AdjustToContents)
            box.setMaximumWidth(220)
            box.activated.connect(self.fill)
        self.status.addItem(tr("Every status"), None)
        for value, text in status_choices():
            self.status.addItem(text, value)
        self.status.addItem(tr("Incomplete"), 'incomplete')
        self.member = w.Button(tr("Every member"), 'secondary')
        self.member.clicked.connect(self._choose_member)
        self.reset = w.Button(tr("Clear filters"), 'quiet')
        self.reset.clicked.connect(self.clear_filters)
        export = w.Button(tr("Export to Excel …"), 'secondary', 'export')
        export.clicked.connect(self.export)
        self.count = w.label("", 'hint')
        columns = [tr("Relation"), tr("Type"), tr("Members"), tr("Status"), tr("Weight"), tr("Evidence"), tr("Sources")]
        self.table = QtWidgets.QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.cellDoubleClicked.connect(lambda row, _: self._open(row))
        self.table.installEventFilter(self)
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for c in range(len(columns)):
            if c > 3:
                self.table.horizontalHeaderItem(c).setTextAlignment(Qt.AlignmentFlag.AlignRight
                                                                    | Qt.AlignmentFlag.AlignVCenter)
        self.table.setSortingEnabled(True)
        header.setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        self.setLayout(w.vbox(
            w.hbox(w.vbox(w.label(tr("Relations"), 'title'), self.count, spacing=t.SPACE_XS), None, export),
            w.hbox(self.type, self.member, self.status, self.source, self.reset, None),
            self.table, spacing=t.SPACE_L, margin=t.SPACE_L))
        self.refresh()

    def refresh(self) -> None:
        """Update the filter lists and the table after a change in the project."""

        model = self.views.model
        if model is None:
            return
        self._fill_box(self.type, tr("Every type"), [(r.rtid, r.name) for r in model.list_types()])
        self._fill_box(self.source, tr("Every source"), model.evidence_sources())
        if self.item and not model.item_exists(*self.item):
            self.item = None
        self.fill()

    @staticmethod
    def _fill_box(box: w.ComboBox, every: str, entries: list[tuple[int, str]]) -> None:
        current = box.currentData()
        box.clear()
        box.addItem(every, None)
        for value, text in entries:
            box.addItem(text, value)
        box.setCurrentIndex(max(0, box.findData(current)) if current is not None else 0)

    def fill(self) -> None:
        model, status = self.views.model, self.status.currentData()
        self.relations = model.list_relations(
            rtid=self.type.currentData(), status=None if status == 'incomplete' else status, item=self.item,
            evidence_fid=self.source.currentData(), incomplete=True if status == 'incomplete' else None)
        info = model.item_info(*self.item) if self.item else None
        self.member.setText(self.fontMetrics().elidedText(info.name, Qt.TextElideMode.ElideRight, 200) if info
                            else tr("Every member"))
        total = len(model.list_relations())
        shown = len(self.relations)
        self.count.setText(tr("%d relations") % total if shown == total
                           else tr("%(shown)d of %(total)d relations") % {'shown': shown, 'total': total})
        self.reset.setVisible(bool(self.item or self.type.currentData() or self.status.currentData()
                                   or self.source.currentData()))
        status = dict(status_choices())
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        self.table.setRowCount(shown)
        for row, relation in enumerate(self.relations):
            label, members = model.relation_label(relation.relid), member_text(model, relation.relid)
            weight = "" if relation.weight is None else QtCore.QLocale().toString(float(relation.weight), 'g', 3)
            state = status[relation.status] + (f" · {tr('Incomplete')}" if relation.incomplete else "")
            cells = [(label, label.casefold()), (relation.type_name, relation.type_name.casefold()),
                     (members, members.casefold()), (state, state), (weight, -2 if relation.weight is None
                                                                     else relation.weight),
                     (str(relation.evidence), relation.evidence), (str(relation.sources), relation.sources)]
            for column, (text, value) in enumerate(cells):
                cell = _Cell(text, value)
                cell.setToolTip(text)
                cell.setData(Qt.ItemDataRole.UserRole, relation.relid)
                if column > 3:
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, column, cell)
        self.table.setSortingEnabled(True)
        for column in SHORT_COLUMNS:  # once at the end; the header's own mode measures all rows for every cell
            self.table.resizeColumnToContents(column)
        self._fit_columns()

    def _fit_columns(self) -> None:
        """Name and members share what the short columns leave, but stay readable."""

        rest = self.table.viewport().width() - sum(self.table.columnWidth(c) for c in SHORT_COLUMNS)
        self.table.setColumnWidth(0, max(180, rest * 2 // 5))
        self.table.setColumnWidth(2, max(220, rest - max(180, rest * 2 // 5)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QtCore.QTimer.singleShot(0, self._fit_columns)

    def set_member(self, item: Item | None) -> None:
        self.item = item
        self.fill()

    def _choose_member(self) -> None:
        popup = SearchPopup(self, tr("Search codes, categories and segments"),
                            lambda text: item_entries(self.views.model, text), base_size=self.views.base_size)
        popup.picked.connect(self.set_member)
        popup.open_below(self.member)

    def clear_filters(self) -> None:
        self.item = None
        for box in (self.type, self.status, self.source):
            box.setCurrentIndex(0)
        self.fill()

    def _open(self, row: int) -> None:
        self.views.open_relation(self.table.item(row, 0).data(Qt.ItemDataRole.UserRole))

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QtCore.QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and self.table.currentRow() >= 0:
            self._open(self.table.currentRow())
            return True
        return False

    def export(self) -> None:
        """Export what the filters show, in the order of the table."""

        name = f"{self.views.project_name}_{tr('Relations')}.xlsx"
        path, _filter = QtWidgets.QFileDialog.getSaveFileName(
            self, tr("Export to Excel"), str(self.views.export_folder / name), "Excel (*.xlsx)")
        if not path:
            return
        by_id = {r.relid: r for r in self.relations}
        order = [by_id[self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)] for row in range(self.table.rowCount())]
        try:
            export_xlsx(self.views.model, order, path)
        except OSError as err:  # e.g. the file is open in Excel
            inform(self, tr("The file could not be written"), str(err))
            return
        self.views.log(tr("Relations exported to: ") + path)
