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

"""Preview of the design system (DES-06). Volker approves it before views are built with it.

Shows how the views of level 2 will look, the card for editing a relation and all building blocks, light,
dark or side by side. The content is invented and nothing is saved. The texts are German
only, because this window is not part of the program.

    uv run python tools/design_preview.py
    uv run python tools/design_preview.py --screenshots folder   # PNG files instead of a window
"""

import argparse
import sys
from pathlib import Path

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from qualcoder import fork_i18n
from qualcoder.design import style
from qualcoder.design import tokens as t
from qualcoder.design import widgets as w
from qualcoder.design.colors import ink_on
from qualcoder.design.marks import EvidenceLayer, Mark

CAUSES, CONTRADICTS, SUPPORTS = t.RELATION_COLORS[0], t.RELATION_COLORS[1], t.RELATION_COLORS[3]
CODES = {'Zeitdruck': '#f2b84b', 'Personalmangel': '#e58a8a', 'Rückzug': '#8fb8e8', 'Fehler': '#a9d18e'}
STATUS = [('hypothesis', "Hypothese"), ('supported', "Belegt"), ('rejected', "Verworfen")]

PARAGRAPHS = [
    "I: Wie hat sich die Arbeit im letzten Jahr verändert?",
    ("B: Wir sind zwei Leute weniger als früher, und die Aufgaben sind nicht weniger geworden. Am Ende des Tages "
    "bleibt immer etwas liegen. Da macht man dann Dinge schnell, schnell, und genau dabei passieren die Fehler."),
    "I: Wie gehen Sie damit um?",
    ("B: Am Anfang habe ich das in der Besprechung angesprochen. Inzwischen sage ich weniger. Man zieht sich zurück, "
    "macht seine Sachen und hofft, dass es reicht. Einige im Team sehen das anders, die sagen, der Druck schweißt "
    "uns zusammen."),
    "I: Was würde helfen?",
    "B: Wenn jemand einmal in Ruhe schauen würde, was wirklich wichtig ist. Nicht alles auf einmal.",
]
CODED = [("Wir sind zwei Leute weniger als früher", 'Personalmangel'), ("bleibt immer etwas liegen", 'Zeitdruck'),
         ("genau dabei passieren die Fehler", 'Fehler'), ("Man zieht sich zurück", 'Rückzug')]
EVIDENCE = [("Da macht man dann Dinge schnell, schnell, und genau dabei passieren die Fehler", CAUSES),
            ("Wir sind zwei Leute weniger als früher, und die Aufgaben sind nicht weniger geworden", CAUSES),
            ("der Druck schweißt uns zusammen", CONTRADICTS)]


def scroll(content: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
    area = QtWidgets.QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content.setProperty('kind', 'plain')
    area.setWidget(content)
    area.viewport().setAutoFillBackground(False)
    return area


def holder(layout: QtWidgets.QLayout) -> QtWidgets.QWidget:
    widget = QtWidgets.QWidget()
    widget.setProperty('kind', 'plain')
    widget.setLayout(layout)
    return widget


# ---- example view ----------------------------------------------------------------------

def fill_row(item: QtWidgets.QTreeWidgetItem, count=None, color=None, icon=None, warn=False, bold=False):
    for role, value in ((w.COUNT_ROLE, count), (w.COLOR_ROLE, color), (w.ICON_ROLE, icon), (w.WARN_ROLE, warn)):
        item.setData(0, role, value)
    if bold:
        font = QtGui.QFont()
        font.setWeight(QtGui.QFont.Weight.DemiBold)
        item.setFont(0, font)
    item.setToolTip(0, "Eine Rolle ist unbesetzt" if warn else item.text(0))
    return item


def relation_tree() -> w.Tree:
    tree = w.Tree()

    def add(parent, text, *args, **kwargs):
        return fill_row(QtWidgets.QTreeWidgetItem(parent, [text]), *args, **kwargs)

    causal = add(tree, "Kausal", icon='group', bold=True)
    causes = add(causal, "verursacht", 9, CAUSES)
    selected = add(causes, "Druck führt zu Fehlern", 5)
    add(causes, "Weniger Personal", 4)
    add(causes, "Unklare Ziele", 0, warn=True)
    add(causal, "begünstigt", 2, SUPPORTS)
    contrast_group = add(tree, "Gegensatz", icon='group', bold=True)
    add(contrast_group, "widerspricht", 3, CONTRADICTS)
    add(contrast_group, "ist Alternative zu", 0, t.RELATION_COLORS[2])
    tree.expandAll()
    tree.setCurrentItem(selected)
    return tree


def navigation() -> QtWidgets.QWidget:
    areas = w.Tree(whole=True)
    for text, icon, count in (("Quellen", 'text', None), ("Codes", 'code', None), ("Relationen", 'relation', None),
                              ("Relation in Arbeit", 'tray', 3)):
        fill_row(QtWidgets.QTreeWidgetItem(areas, [text]), count, icon=icon)
    footer = w.hbox(w.Button("Neuer Typ", 'quiet', 'add'), None, w.IconButton('search', "Suchen"),
                    w.IconButton('filter', "Filtern"), spacing=2)
    side = holder(w.vbox(areas, relation_tree(), footer, spacing=t.SPACE_M, margin=t.SPACE_M))
    side.setProperty('kind', 'sidebar')
    side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    return side


def document() -> QtWidgets.QTextEdit:
    edit = QtWidgets.QTextEdit()
    edit.setProperty('kind', 'document')
    edit.setReadOnly(True)
    edit.setPlainText("\n".join(PARAGRAPHS))
    edit.document().setDocumentMargin(0)
    cursor = QtGui.QTextCursor(edit.document())
    cursor.select(QtGui.QTextCursor.SelectionType.Document)
    block_format = QtGui.QTextBlockFormat()
    block_format.setLineHeight(155, QtGui.QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
    block_format.setBottomMargin(t.SPACE_M)
    cursor.mergeBlockFormat(block_format)
    text = edit.toPlainText()
    for passage, code in CODED:
        cursor.setPosition(text.index(passage))
        cursor.setPosition(text.index(passage) + len(passage), QtGui.QTextCursor.MoveMode.KeepAnchor)
        char_format = QtGui.QTextCharFormat()
        char_format.setBackground(QtGui.QColor(CODES[code]))
        char_format.setForeground(QtGui.QColor(ink_on(CODES[code])))
        char_format.setToolTip(code)
        cursor.mergeCharFormat(char_format)
    layer = EvidenceLayer(edit)
    layer.set_marks([Mark(text.index(p), text.index(p) + len(p), color) for p, color in EVIDENCE])
    return edit


def work_area() -> QtWidgets.QWidget:
    tabs = QtWidgets.QTabWidget()
    tabs.setDocumentMode(True)
    tabs.tabBar().setDrawBase(False)
    page = w.vbox(w.vbox(w.label("Interview 03", 'title'), w.label("4 Codes, 3 Belege", 'hint'),
                         spacing=t.SPACE_XS), document(), spacing=t.SPACE_L)
    page.setContentsMargins(0, t.SPACE_L, 0, 0)
    tabs.addTab(holder(page), "Interview 03")
    tabs.addTab(w.EmptyState('pdf', "Jahresbericht.pdf", "In der Vorschau hat dieser Reiter keinen Inhalt."),
                "Jahresbericht.pdf")
    layout = w.vbox(tabs)
    layout.setContentsMargins(t.SPACE_XL, t.SPACE_XS, t.SPACE_XL, t.SPACE_M)
    area = holder(layout)
    area.setMinimumWidth(320)
    return area


def profile() -> QtWidgets.QWidget:
    def relation(title, role, *quotes):
        return w.vbox(w.vbox(w.label(title, wrap=True), w.label(role, 'hint', wrap=True), spacing=2), *quotes,
                      spacing=t.SPACE_M)

    quotes = [w.Quote("Da macht man dann Dinge schnell, schnell, und genau dabei passieren die Fehler.",
                      "Interview 03", CAUSES),
              w.Quote("Die Zahl der Rückfragen stieg in Monaten mit Unterbesetzung.", "Jahresbericht.pdf, S. 12",
                      CAUSES, 'pdf')]
    head = w.hbox(w.ColorDot(CODES['Zeitdruck']), w.label("Zeitdruck", 'title'), None)
    return holder(w.vbox(
        w.vbox(head, w.label("14 Segmente in 6 Quellen", 'hint'), spacing=t.SPACE_XS),
        w.vbox(w.section("verursacht"), relation("Druck führt zu Fehlern", "Ursache · Belegt", *quotes)),
        w.vbox(w.section("widerspricht"), relation("Zusammenhalt oder Rückzug", "Position A · Hypothese")), None,
        spacing=t.SPACE_XL - 4, margin=t.SPACE_L))


def tray() -> QtWidgets.QWidget:
    chips = [w.Chip("Personalmangel", CODES['Personalmangel']), w.Chip("Arbeitsbedingungen", icon_name='category'),
             w.Chip("„Inzwischen sage ich weniger“", icon_name='segment')]
    for chip in chips:
        chip.removed.connect(chip.hide)
    return w.Card(w.label("Relation in Arbeit", 'heading'), w.vbox(*chips, spacing=0),
                  w.hbox(w.Button("Leeren", 'quiet'), None, w.Button("Verbinden …", 'primary')),
                  spacing=t.SPACE_S, margin=t.SPACE_M)


def example_view() -> QtWidgets.QWidget:
    right = w.vbox(scroll(profile()), tray(), spacing=0)
    right.setStretch(0, 1)
    split = QtWidgets.QSplitter(Qt.Orientation.Horizontal)
    for part in (navigation(), work_area(), holder(right)):
        split.addWidget(part)
    split.setStretchFactor(1, 1)
    split.setSizes([270, 710, 340])
    split.setHandleWidth(1)
    split.setChildrenCollapsible(False)
    return split


# ---- relation card ---------------------------------------------------------------------

def relation_card() -> QtWidgets.QWidget:
    title = QtWidgets.QLineEdit("Druck führt zu Fehlern")
    title.setProperty('kind', 'bare')
    title.setPlaceholderText("Neue Relation")
    memo = QtWidgets.QPlainTextEdit("Beide Ursachen treten in den Interviews fast immer zusammen auf.")
    memo.setProperty('kind', 'bare')
    memo.setPlaceholderText("Memo")
    memo.document().setDocumentMargin(0)
    memo.setFixedHeight(round(2.6 * memo.fontMetrics().height()))
    cause, effect = w.RoleField("Ursache"), w.RoleField("Wirkung")
    for field, names in ((cause, ['Zeitdruck', 'Personalmangel']), (effect, ['Rückzug', 'Fehler'])):
        for name in names:
            field.add_chip(w.Chip(name, CODES[name]))
    roles = w.hbox(cause, effect, spacing=t.SPACE_XL)
    roles.setStretch(0, 1)
    roles.setStretch(1, 1)
    kinds = w.ChoicePill("Typ", [(n, n) for n in ("verursacht", "begünstigt", "widerspricht")])
    head = QtWidgets.QGridLayout()  # the memo starts below the title, not below the colour
    head.setHorizontalSpacing(t.SPACE_M)
    head.setVerticalSpacing(t.SPACE_XS)
    head.addWidget(w.ColorDot(CAUSES, ring=True), 0, 0)
    head.addWidget(title, 0, 1)
    head.addWidget(memo, 1, 1)
    card = w.Card(
        head, roles,
        w.hbox(kinds, w.ChoicePill("Status", STATUS, 'supported'), None, w.IconButton('evidence', "Belege"),
               w.IconButton('delete', "Relation löschen"), w.IconButton('more', "Gewicht festlegen")),
        spacing=t.SPACE_L)
    card.setMaximumWidth(680)
    card.setMinimumWidth(420)
    buttons = w.hbox(None, w.Button("Abbrechen", 'quiet'), w.Button("Sichern", 'primary'))
    buttons.setContentsMargins(t.SHADOW_SIZE, 0, t.SHADOW_SIZE, 0)
    column = holder(w.vbox(card, buttons, spacing=t.SPACE_XS))
    column.setMaximumWidth(680)
    return scroll(holder(w.vbox(w.hbox(column), None, margin=t.SPACE_XL)))


# ---- building blocks -------------------------------------------------------------------

def swatch(name: str, color: str, theme: t.Theme) -> QtWidgets.QWidget:
    area = QtWidgets.QLabel(color)
    area.setAlignment(Qt.AlignmentFlag.AlignCenter)
    area.setMinimumHeight(36)
    area.setStyleSheet(f"background: {color}; color: {ink_on(color)}; border: 1px solid {theme.border}; "
                       f"border-radius: {t.RADIUS_S}px;")
    return holder(w.vbox(area, w.label(name, 'hint'), spacing=2))


def group(title: str, *items) -> QtWidgets.QWidget:
    return holder(w.vbox(w.section(title), *items, spacing=t.SPACE_M))


def blocks(theme: t.Theme, base_size: int) -> QtWidgets.QWidget:
    family = t.FONT_FAMILY if style.font_family() == t.FONT_FAMILY else "Schrift des Systems"
    text = group("Schrift", w.label("Titel", 'title'), w.label("Überschrift", 'heading'), w.label("Text"),
                 w.label(f"Hilfstext: {family}, {base_size} Punkt", 'hint', wrap=True))

    grid = QtWidgets.QGridLayout()
    grid.setSpacing(t.SPACE_S)
    grid.setContentsMargins(0, 0, 0, 0)
    names = [("Fläche", theme.window), ("Seitenleiste", theme.sidebar), ("Auswahl", theme.selected),
             ("Akzent", theme.accent), ("Text", theme.text), ("Hilfstext", theme.text_muted),
             ("Fehler", theme.danger), ("Warnung", theme.warning), ("Erfolg", theme.success)]
    for i, (name, color) in enumerate(names):
        grid.addWidget(swatch(name, color, theme), i // 3, i % 3)
    colors = group("Farben", holder(grid), w.label("Vorschläge für Relationstypen", 'hint'),
                   w.hbox(*(w.ColorDot(c, ring=True) for c in t.RELATION_COLORS), None))

    off = w.Button("Gesperrt")
    off.setEnabled(False)
    buttons = group("Schaltflächen",
                    w.hbox(w.Button("Sichern", 'primary'), w.Button("Öffnen"), w.Button("Abbrechen", 'quiet'),
                           w.Button("Löschen …", 'danger'), off, None),
                    w.hbox(*(w.IconButton(n, n) for n in ('add', 'edit', 'search', 'filter', 'relation', 'evidence',
                                                          'memo', 'export')), None, spacing=2))

    wrong = QtWidgets.QLineEdit("verursacht")
    wrong.setProperty('invalid', 'true')
    combo = w.ComboBox()
    combo.addItems(["verursacht", "begünstigt", "widerspricht"])
    check = w.CheckBox("Nur unvollständige Relationen")
    check.setChecked(True)
    fields = group("Felder", w.SearchField("Code suchen"), combo, wrong,
                   w.label("Diesen Relationstyp gibt es schon.", 'hint'), check,
                   w.hbox(w.ChoicePill("Status", STATUS), w.Segmented([(0, "Baum"), (1, "Liste")]), None))

    states = group("Zustände",
                   w.hbox(w.badge("Hypothese"), w.badge("Belegt", 'success'), w.badge("Verworfen", 'danger'),
                          w.badge("Unvollständig", 'warning'), None),
                   w.Banner("Beim Löschen von „Zeitdruck“ werden 2 Relationen unvollständig.", 'warning'),
                   w.Banner("Die Datei konnte nicht gelesen werden.", 'danger'))

    active = w.RoleField("Wirkung")
    active.set_active(True)
    role_row = w.hbox(w.RoleField("Ursache"), active, spacing=t.SPACE_L)
    parts = group("Rollen, rechts beim Ziehen", role_row)

    rows = [("Druck führt zu Fehlern", "verursacht", "5", "3"), ("Weniger Personal", "verursacht", "4", "2"),
            ("Zusammenhalt oder Rückzug", "widerspricht", "3", "2"), ("Unklare Ziele", "verursacht", "0", "0")]
    table = QtWidgets.QTableWidget(len(rows), 4)
    table.setHorizontalHeaderLabels(["Relation", "Typ", "Belege", "Quellen"])
    table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            item = QtWidgets.QTableWidgetItem(value)
            if c > 1:
                item.setTextAlignment(right)
                table.horizontalHeaderItem(c).setTextAlignment(right)
            table.setItem(r, c, item)
    table.verticalHeader().hide()
    table.setShowGrid(False)
    table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
    table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
    table.horizontalHeader().setHighlightSections(False)
    table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
    for column in (1, 2, 3):
        table.horizontalHeader().setSectionResizeMode(column, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
    table.selectRow(1)
    table.setFixedHeight(round(13 * base_size))
    overview = group("Übersicht", table)

    empty = group("Leere Ansicht", w.EmptyState(
        'relation', "Noch keine Relationen", "Eine Relation verbindet Codes, Kategorien und Stellen.",
        w.Button("Neue Relation", 'primary')))

    columns = w.hbox(w.vbox(text, colors, buttons, overview, None, spacing=t.SPACE_XL),
                     w.vbox(fields, states, parts, empty, None, spacing=t.SPACE_XL), spacing=2 * t.SPACE_XL,
                     margin=t.SPACE_XL)
    columns.setStretch(0, 1)
    columns.setStretch(1, 1)
    return scroll(holder(columns))


# ---- window ----------------------------------------------------------------------------

class Preview(QtWidgets.QWidget):
    """Window with a switch for light, dark and both."""

    VIEWS = ("Beispielansicht", "Relation bearbeiten", "Bausteine")

    def __init__(self, mode: str | None = None, view: int = 0, base_size: int = t.DEFAULT_POINT_SIZE):
        super().__init__()
        self.setWindowTitle("Design-Vorschau")
        self.resize(1320, 860)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._view, self._size = view, base_size
        self._mode = mode or style.current_theme().name
        self.setLayout(w.vbox(spacing=0))
        self._build()

    def _build(self) -> None:
        while self.layout().count():
            old = self.layout().takeAt(0).widget()
            old.hide()
            old.deleteLater()
        bar = w.Pane(theme=t.DARK if self._mode == 'dark' else t.LIGHT, base_size=self._size)
        views = w.Segmented(list(enumerate(self.VIEWS)), self._view)
        modes = w.Segmented([('light', "Hell"), ('dark', "Dunkel"), ('both', "Nebeneinander")], self._mode)
        size = w.ComboBox()
        for value in (11, 12, 13, 15, 18):
            size.addItem(f"{value} Punkt", value)
        size.setCurrentIndex(max(0, size.findData(self._size)))
        bar.setLayout(w.vbox(w.hbox(views, None, size, modes, margin=t.SPACE_M, spacing=t.SPACE_M), w.line(),
                             spacing=0))
        bar.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Fixed)
        self.layout().addWidget(bar)
        body = QtWidgets.QWidget()
        row = w.hbox(spacing=0)
        for theme in (t.LIGHT, t.DARK):
            if self._mode in (theme.name, 'both'):
                pane = w.Pane(theme=theme, base_size=self._size)
                content = (example_view, relation_card, lambda th=theme: blocks(th, self._size))[self._view]()
                pane.setLayout(w.vbox(content))
                row.addWidget(pane, 1)
        body.setLayout(row)
        self.layout().addWidget(body, 1)
        self.setFocus()  # no control starts with a focus frame
        # Rebuild after the click has been handled, because the switches are replaced too.
        views.changed.connect(lambda v: self._change(_view=v))
        modes.changed.connect(lambda v: self._change(_mode=v))
        size.activated.connect(lambda _: self._change(_size=size.currentData()))

    def _change(self, **values) -> None:
        self.__dict__.update(values)
        QtCore.QTimer.singleShot(0, self._build)


def save_screenshots(app: QtWidgets.QApplication, folder: Path, base_size: int) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    result = []
    for view, name in enumerate(("beispiel", "relation", "bausteine")):
        for mode in ('light', 'dark'):
            preview = Preview(mode, view, base_size)
            preview.resize(1320, 1240 if view == 2 else 860)
            preview.show()
            for _ in range(5):
                app.processEvents()
            path = folder / f"{name}-{mode}.png"
            preview.grab().save(str(path))
            result.append(path)
            preview.close()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Preview of the design system")
    parser.add_argument("--screenshots", type=Path, help="save PNG files in this folder and quit")
    parser.add_argument("--size", type=int, default=t.DEFAULT_POINT_SIZE, help="font size in points")
    args = parser.parse_args()
    fork_i18n.set_language("de")
    app = QtWidgets.QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    if args.screenshots:
        for path in save_screenshots(app, args.screenshots, args.size):
            print(path)
        return 0
    preview = Preview(base_size=args.size)
    preview.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
