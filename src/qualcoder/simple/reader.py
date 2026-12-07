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

"""Read and code one source (SIM-04, SIM-05): the source in the middle, its codes at the side."""

import re
from pathlib import Path

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from . import web
from .parts import PANEL_WIDTH, CodePopup, NameField, NoteDialog, NoteField, PassageRow, clear, coding_text
from .store import Coding, NameTaken, Source, media_file, qt_length
from .viewers import PageViewer, Selection, TextViewer

SHOWN = 3  # passages of a code before "more"


class CodesPanel(QtWidgets.QWidget):
    """The codes of the open source, the newest on top, each with its passages."""

    def __init__(self, reader: "Reader"):
        super().__init__()
        self.reader = reader
        self.setFixedWidth(PANEL_WIDTH)
        self._open: set[int] = set()  # codes that show all passages
        self._rows: dict[int, QtWidgets.QWidget] = {}
        self._layout = w.vbox(spacing=t.SPACE_M)
        self._layout.setContentsMargins(0, 0, t.SPACE_S, t.SPACE_XL)
        self.area = w.scroll(w.holder(self._layout))
        self.note = NoteField(tr("Note on this source"))
        self.note.written.connect(reader.write_source_note)
        layout = w.vbox(w.label(tr("Codes"), 'heading'), self.area, spacing=t.SPACE_M)
        layout.setContentsMargins(t.SPACE_M, t.SPACE_L, t.SPACE_S, 0)
        layout.setStretch(1, 1)
        self.setLayout(layout)

    def fill(self, codings: list[Coding]) -> None:
        position = self.area.verticalScrollBar().value()
        self.note.setParent(None)
        clear(self._layout)
        self._rows = {}
        groups: dict[int, list[Coding]] = {}
        for coding in codings:
            groups.setdefault(coding.cid, []).append(coding)
        if not groups:
            self._layout.addWidget(w.label(self.reader.hint(), 'hint', wrap=True))
        for cid, found in groups.items():
            code = self.reader.codes.get(cid)
            if code is None:
                continue
            row = QtWidgets.QWidget()
            name = w.LinkLabel(code.name)
            name.setToolTip(tr("All passages of this code"))
            name.clicked.connect(lambda cid=cid: self.reader.window_.show_code(cid))
            head = w.hbox(w.ColorDot(code.color), name, w.label(str(len(found)), 'hint'), spacing=t.SPACE_S)
            head.setStretch(1, 1)
            layout = w.vbox(head, spacing=2)
            shown = found if cid in self._open else found[:SHOWN]
            for coding in shown:
                passage = PassageRow(coding, code.color)
                passage.clicked.connect(lambda c=coding: self.reader.viewer.show_coding(c))
                passage.remove.connect(lambda c=coding: self.reader.remove(c))
                passage.menu_wanted.connect(lambda at, c=coding: self.reader.coding_menu([c], at))
                layout.addWidget(passage)
            if len(found) > len(shown):
                more = w.Button(tr("%d more") % (len(found) - len(shown)), 'quiet')
                more.clicked.connect(lambda _=False, cid=cid: self.open_code(cid))
                layout.addLayout(w.hbox(more, None))
            row.setLayout(layout)
            self._rows[cid] = row
            self._layout.addWidget(row)
        self._layout.addSpacing(t.SPACE_S)
        self._layout.addWidget(w.line())
        self._layout.addWidget(self.note)
        self.note.show()
        self._layout.addStretch(1)
        QtCore.QTimer.singleShot(0, lambda: self.area.verticalScrollBar().setValue(position))

    def open_code(self, cid: int) -> None:
        self._open.add(cid)
        self.reader.fill()

    def reveal(self, coding: Coding) -> None:
        """Show the row of a passage that was clicked in the source."""

        row = self._rows.get(coding.cid)
        if row is None:
            return
        passages = row.findChildren(PassageRow)
        found = next((p for p in passages if p.coding.key == coding.key), None)
        if found is None:
            self.open_code(coding.cid)
            row = self._rows[coding.cid]
            found = next((p for p in row.findChildren(PassageRow) if p.coding.key == coding.key), row)
        QtCore.QTimer.singleShot(0, lambda: self._focus(found))

    def _focus(self, widget: QtWidgets.QWidget) -> None:
        self.area.ensureWidgetVisible(widget, 0, 60)
        widget.setFocus()


class Reader(QtWidgets.QWidget):
    """window_: the SimpleWindow, for the store, messages and the way to other pages"""

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.fid: int | None = None
        self.source: Source | None = None
        self._found_at = -1
        self.codes = {}
        self.title = NameField()
        self.title.renamed.connect(self._rename)
        self.facts = w.label("", 'hint')
        self.find = w.SearchField(tr("Find in this source"))
        self.find.setMaximumWidth(260)
        self.find.returnPressed.connect(self.find_next)
        self.find.installEventFilter(self)
        self.find.hide()
        self.edit_button = w.IconButton('edit', tr("Edit text"))
        self.edit_button.clicked.connect(lambda: self.window_.edit_text(self.fid))
        self.more = w.IconButton('more', tr("More"))
        self.more.clicked.connect(lambda: self.window_.source_menu(self.fid, self.more.mapToGlobal(
            QtCore.QPoint(0, self.more.height()))))
        self.text_view, self.page_view = TextViewer(), PageViewer()
        self.other = QtWidgets.QWidget()
        self.other_text = w.label("", 'hint', wrap=True)
        self.other_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.full_button = w.Button(tr("Open in the full look"))
        self.full_button.clicked.connect(lambda: self.window_.open_in_full(self.fid))
        self.other.setLayout(w.vbox(None, self.other_text, w.hbox(None, self.full_button, None), None,
                                    spacing=t.SPACE_M, margin=t.SPACE_XL))
        self.views = QtWidgets.QStackedWidget()
        for view in (self.text_view, self.page_view, self.other):
            self.views.addWidget(view)
        for view in (self.text_view, self.page_view):
            view.selected.connect(self.offer_codes)
            view.coding_clicked.connect(lambda found: self.panel.reveal(found[0]))
            view.coding_menu.connect(self.coding_menu)
        self.panel = CodesPanel(self)
        head = w.hbox(self.title, self.find, self.edit_button, self.more, spacing=t.SPACE_S)
        head.setStretch(0, 1)
        top = w.vbox(head, self.facts, spacing=2)
        top.setContentsMargins(t.SPACE_XL, t.SPACE_L, t.SPACE_L, t.SPACE_M)
        middle = w.vbox(top, self.views, spacing=0)
        middle.setStretch(1, 1)
        self.setLayout(w.hbox(w.holder(middle), self.panel, spacing=0))

    @property
    def viewer(self) -> TextViewer | PageViewer:
        return self.page_view if self.views.currentWidget() is self.page_view else self.text_view

    def hint(self) -> str:
        if self.source is None or self.source.kind in ('audio', 'video'):
            return ""
        if self.source.kind == 'image':
            return tr("Drag a frame over a part of the picture and type a code.")
        if self.source.kind == 'pdf' and self.page_view.document is not None and not self.page_view.document.has_text:
            return tr("This PDF has no readable text. Drag a frame over a part of a page and type a code.")
        return tr("Select a passage and type a code. Your codes then appear here.")

    # ---- content ---------------------------------------------------------------------------

    def open(self, fid: int) -> None:
        store = self.window_.store
        source = store.source(fid)
        if source is None:
            return
        self.save_open_edits()
        self.fid, self.source = fid, source
        self.find.hide()
        self.find.clear()
        self.panel._open.clear()
        self.page_view.clear()
        self.edit_button.setVisible(source.kind == 'text')
        text = store.text(fid) if source.kind in ('text', 'pdf') else ""
        if source.kind == 'text':
            self.views.setCurrentWidget(self.text_view)
            self.text_view.load(text)
        elif source.kind in ('pdf', 'image'):
            self.views.setCurrentWidget(self.page_view)
            try:
                self.page_view.load(media_file(Path(self.window_.app.project_path), source.mediapath), text,
                                    source.kind == 'pdf')
            except Exception as err:  # missing or damaged file; with a text it can still be read
                self.page_view.clear()
                if text.strip():
                    self.views.setCurrentWidget(self.text_view)
                    self.text_view.load(text)
                else:
                    self._cannot_show(tr("The file cannot be shown.") + f"\n{err}")
        else:
            self._cannot_show(tr("Audio and video can be played and coded in the full look."))
        self.panel.area.verticalScrollBar().setValue(0)
        self.refresh()
        self.viewer.setFocus()

    def _cannot_show(self, text: str) -> None:
        self.other_text.setText(text)
        self.views.setCurrentWidget(self.other)

    def refresh(self) -> None:
        """Read everything about the open source again, e.g. after a change in the full look."""

        source = self.window_.store.source(self.fid) if self.fid is not None else None
        if source is None:
            return
        self.source = source
        self.title.set_name(source.name)
        first = next(iter(source.memo.splitlines()), "").strip()
        self.facts.setTextFormat(Qt.TextFormat.PlainText)
        self.facts.setText(" · ".join(x for x in (self.window_.kind_name(source), source.date[:10],
                                                  first if web.is_link(first) else "") if x))
        if not self.panel.note.hasFocus():
            self.panel.note.set_note(source.memo)
        self.fill()

    def fill(self) -> None:
        store = self.window_.store
        self.codes = {c.cid: c for c in store.codes()}
        codings = store.codings(fid=self.fid)
        self.panel.fill(codings)
        marked = [(c, self.codes[c.cid].color) for c in codings if c.cid in self.codes]
        self.viewer.set_codings(marked)

    def close(self) -> None:
        """Forget the source, e.g. before its file is deleted."""

        self.page_view.clear()
        self.text_view.load("")
        self.fid = self.source = None

    def save_open_edits(self) -> None:
        if self.fid is not None:
            self.title.save()
            self.panel.note.save()

    # ---- coding ----------------------------------------------------------------------------

    def offer_codes(self, selection: Selection, position: QtCore.QPoint) -> CodePopup:
        popup = CodePopup(self.window_, self.window_.store, selection.text, self.window_.base_size)
        popup.picked.connect(lambda cid: self.code(selection, cid))
        popup.create.connect(lambda name: self.code(selection, self.window_.store.create_code(name)))
        popup.destroyed.connect(self._popup_gone)
        popup.open_at(position)
        return popup

    def _popup_gone(self) -> None:
        try:
            self.viewer.clear_selection()
        except RuntimeError:  # the window is being closed
            pass

    def code(self, selection: Selection, cid: int) -> None:
        store = self.window_.store
        if selection.rect is not None:
            store.code_area(cid, self.fid, selection.page, selection.rect)
        elif store.code_text(cid, self.fid, selection.pos0, selection.pos1, selection.text) is None:
            self.window_.toast.say(tr("This passage has this code already."))
            return
        self.panel.area.verticalScrollBar().setValue(0)
        self.window_.changed(['code_name', 'code_image' if selection.rect is not None else 'code_text'])

    def coding_menu(self, codings: list[Coding], position: QtCore.QPoint) -> QtWidgets.QMenu:
        menu = QtWidgets.QMenu(self)
        for coding in codings:
            name = self.codes[coding.cid].name
            if len(codings) > 1:
                menu.addSection(name)
            menu.addAction(tr("Note …")).triggered.connect(lambda _=False, c=coding: self.edit_note(c))
            menu.addAction(tr("Remove “%s”") % name).triggered.connect(lambda _=False, c=coding: self.remove(c))
        menu.addSeparator()
        first = codings[0]
        again = Selection(first.pos0, first.pos1, first.text, first.page, first.rect)
        menu.addAction(tr("Another code …")).triggered.connect(lambda: self.offer_codes(again, position))
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(position)
        return menu

    def edit_note(self, coding: Coding) -> None:
        text = NoteDialog.ask(self.window_, tr("Note"), coding_text(coding)[:300], coding.memo, self.window_.base_size)
        if text is not None and text != coding.memo:
            self.window_.store.set_memo(coding.kind, coding.id, text)
            self.window_.changed(['code_text', 'code_image'])

    def remove(self, coding: Coding) -> None:
        self.window_.remove_coding(coding)

    # ---- the source itself ---------------------------------------------------------------------

    def _rename(self, name: str) -> None:
        try:
            self.window_.store.rename_source(self.fid, name)
        except NameTaken:
            self.window_.toast.say(tr("Another source has the name “%s”.") % name)
            self.title.set_name(self.source.name)
            return
        self.window_.changed(['source'])

    def write_source_note(self, text: str) -> None:
        if self.fid is not None:
            self.window_.store.set_memo('source', self.fid, text)
            self.window_.changed(['source'])

    # ---- find --------------------------------------------------------------------------------

    def start_find(self) -> None:
        self.find.show()
        self.find.setFocus()
        self.find.selectAll()
        self._found_at = -1

    def find_next(self) -> bool:
        """Go to the next place, from the end back to the start."""

        text, wanted = self.window_.store.text(self.fid), re.compile(re.escape(self.find.text()), re.IGNORECASE)
        if not wanted.pattern:
            return False
        found = wanted.search(text, self._found_at + 1) or wanted.search(text)
        if found is None:
            self.window_.toast.say(tr("Not found: %s") % self.find.text())
            return False
        (start, end), self._found_at = found.span(), found.start()
        if self.viewer is self.text_view:
            start, end = qt_length(text[:start]), qt_length(text[:end])
        self.viewer.select(start, end)
        return True

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QtCore.QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.find.hide()
            self.viewer.clear_selection()
            self.viewer.setFocus()
            return True
        return False


class Editor(QtWidgets.QWidget):
    """Write a note, or change a text. Coded passages stay with their words."""

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.fid: int | None = None
        self._text = ""
        self.heading = w.label("", 'title')
        self.field = QtWidgets.QPlainTextEdit()
        self.field.setProperty('kind', 'bare')
        self.field.setAccessibleName(tr("Text"))
        self.field.setPlaceholderText(tr("Write something. The first line becomes the title."))
        cancel, done = w.Button(tr("Cancel"), 'quiet'), w.Button(tr("Done"), 'primary')
        cancel.clicked.connect(self.cancel)
        done.clicked.connect(self.finish)
        done.setShortcut("Ctrl+Return")
        self.setLayout(w.vbox(w.hbox(self.heading, None, cancel, done), self.field, spacing=t.SPACE_L,
                              margin=t.SPACE_XL))

    def open(self, fid: int | None) -> None:
        """Args:
            fid: None for a new note
        """

        self.fid = fid
        self._text = self.window_.store.text(fid) if fid is not None else ""
        self.heading.setText(tr("New note") if fid is None else self.window_.store.source(fid).name)
        self.field.setPlainText(self._text)
        self.field.setFocus()
        self.field.moveCursor(QtGui.QTextCursor.MoveOperation.End if fid is None
                              else QtGui.QTextCursor.MoveOperation.Start)

    @property
    def changed(self) -> bool:
        return self.field.toPlainText() != self._text and bool(self.field.toPlainText().strip())

    def save(self) -> int | None:
        """Store what was written; the window calls this also when the page is left."""

        if self.changed:
            text = self.field.toPlainText()
            self._text = text
            if self.fid is None:
                self.fid = self.window_.add_note(text)
            else:
                self.window_.store.edit_text(self.fid, text)
                self.window_.text_changed(self.fid)
        return self.fid

    def finish(self) -> None:
        fid = self.save()
        if fid is None:
            self.window_.show_library()
        else:
            self.window_.open_source(fid)

    def cancel(self) -> None:
        self.field.setPlainText(self._text)
        self.finish()

