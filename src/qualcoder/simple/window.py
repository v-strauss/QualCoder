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

"""The window of the simple look (SIM-01, SIM-03, SIM-09): sidebar, library and the pages."""

from pathlib import Path

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from ..relations.model import Passage, RelationsModel
from ..relations.ui_common import ask, inform
from . import add, library, web
from .board import NODES_MIME, Board
from .details import Node, confirm_code_delete, confirm_merge
from .map import MapPage
from .parts import DropCover, LineDialog, Toast
from .reader import Editor, Reader
from .store import Coding, NameTaken, Source, Store

SIDEBAR_WIDTH = 220
RECENT = 8
FID_ROLE = Qt.ItemDataRole.UserRole
WATCHED = {'source', 'code_name', 'code_cat', 'code_text', 'code_image', 'code_av', 'relation'}


class LibraryPage(QtWidgets.QWidget):
    """All sources, the newest on top. Empty, it says how to begin."""

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.search = w.SearchField(tr("Search everything"))
        self.search.setMaximumWidth(280)
        self._timer = QtCore.QTimer(self, singleShot=True, interval=200)
        self._timer.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda: self._timer.start())
        self.list = w.Tree()
        self.list.setRootIsDecorated(False)
        self.list.setAccessibleName(tr("Library"))
        self.list.itemClicked.connect(lambda row: window.open_source(row.data(0, FID_ROLE)))
        self.list.itemActivated.connect(lambda row: window.open_source(row.data(0, FID_ROLE)))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.nothing = w.label("", 'hint')
        files, note = w.Button(tr("Choose files …"), 'primary'), w.Button(tr("Write a note"))
        files.clicked.connect(window.choose_files)
        note.clicked.connect(window.new_note)
        project = w.Button(tr("Bring in a QualCoder project …"), 'quiet')
        project.clicked.connect(window.choose_project)
        title = w.label(tr("Drop something here"), 'title')
        text = w.label(tr("A file, a link or a piece of text. Then read it and code what matters."), 'hint')
        self.welcome = w.holder(w.vbox(
            None, w.hbox(None, w.IconLabel('drop', 'accent', 44), None), w.hbox(None, title, None),
            w.hbox(None, text, None), w.hbox(None, files, note, None), w.hbox(None, project, None), None, None,
            spacing=t.SPACE_M))
        layout = w.vbox(w.hbox(w.label(tr("Library"), 'title'), None, self.search), self.nothing, self.list,
                        self.welcome, spacing=t.SPACE_M)
        layout.setContentsMargins(t.SPACE_XL, t.SPACE_L, t.SPACE_XL, t.SPACE_M)
        layout.setStretch(2, 1)
        layout.setStretch(3, 1)
        self.setLayout(layout)

    def refresh(self) -> None:
        store, search = self.window_.store, self.search.text().strip()
        sources = store.sources(search)
        empty = not sources and not search
        self.welcome.setVisible(empty)
        self.search.setVisible(not empty)
        self.list.setVisible(bool(sources))
        self.nothing.setVisible(not sources and not empty)
        self.nothing.setText(tr("Nothing found."))
        position = self.list.verticalScrollBar().value()
        self.list.clear()
        for source in sources:
            row = w.fill_row(QtWidgets.QTreeWidgetItem(self.list, [source.name]), source.codings or None,
                             icon_name=self.window_.icon_of(source), note="")
            row.setData(0, FID_ROLE, source.fid)
            row.setToolTip(0, f"{source.name}\n{self.window_.kind_name(source)} · {source.date[:10]}")
        self.list.verticalScrollBar().setValue(position)

    def _menu(self, position: QtCore.QPoint) -> None:
        row = self.list.itemAt(position)
        if row is not None:
            self.window_.source_menu(row.data(0, FID_ROLE), self.list.viewport().mapToGlobal(position))


class SimpleWindow(QtWidgets.QMainWindow):
    def __init__(self, full):
        """full: QualCoder's MainWindow, which owns App, database and project"""

        super().__init__()
        self.full = full
        self._events = None
        self._bringer: add.Bringer | None = None
        self._queue: list = []
        self._added: list[int] = []
        self._known: list[int] = []
        self._failed: list[tuple[str, str]] = []
        self.setWindowTitle("QualCoder")
        self.setAcceptDrops(True)
        self.setMinimumSize(900, 560)
        self.pane = w.Pane(base_size=self.base_size)
        self.setCentralWidget(self.pane)
        self.toast, self.cover = Toast(self.pane), DropCover(self.pane)
        self.page_library, self.page_reader, self.page_editor = LibraryPage(self), Reader(self), Editor(self)
        self.page_board, self.page_map = Board(self), MapPage(self)
        self.pages = QtWidgets.QStackedWidget()
        for page in (self.page_library, self.page_board, self.page_map, self.page_reader, self.page_editor):
            self.pages.addWidget(page)
        layout = w.hbox(self._sidebar(), self.pages, spacing=0)
        layout.setStretch(1, 1)
        self.pane.setLayout(layout)
        self._refresh_timer = QtCore.QTimer(self, singleShot=True, interval=60)
        self._refresh_timer.timeout.connect(self.refresh)
        self._build_menus()
        size = library.settings(self.app).value("simple_window")
        if not (size and self.restoreGeometry(size)):
            screen = self.screen().availableGeometry()
            self.resize(min(1280, screen.width() - 80), min(820, screen.height() - 80))

    def _sidebar(self) -> QtWidgets.QWidget:
        self.nav = w.Tree(whole=True)
        self.nav.setAccessibleName(tr("Places"))
        for name, icon_name in ((tr("Library"), 'library'), (tr("Topics"), 'topics'), (tr("Map"), 'network')):
            w.fill_row(QtWidgets.QTreeWidgetItem(self.nav, [name]), icon_name=icon_name)
        self.nav.itemClicked.connect(lambda row: self._go(self.nav.indexOfTopLevelItem(row)))
        self.nav.itemActivated.connect(lambda row: self._go(self.nav.indexOfTopLevelItem(row)))
        self.recent_label = w.label(tr("Recent"), 'hint')
        self.recent_label.setContentsMargins(t.SPACE_S, t.SPACE_M, 0, 0)
        self.recent = w.Tree()
        self.recent.setRootIsDecorated(False)
        self.recent.setAccessibleName(tr("Recent"))
        self.recent.itemClicked.connect(lambda row: self.open_source(row.data(0, FID_ROLE)))
        self.recent.itemActivated.connect(lambda row: self.open_source(row.data(0, FID_ROLE)))
        self.add_button = w.Button(tr("Add"), 'quiet', 'add')
        self.add_button.clicked.connect(self._add_menu)
        more = w.IconButton('more', tr("More"))
        more.clicked.connect(lambda: self._more_menu(more))
        bottom = w.hbox(self.add_button, None, more)
        side = QtWidgets.QWidget()
        side.setProperty('kind', 'sidebar')
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        side.setFixedWidth(SIDEBAR_WIDTH)
        layout = w.vbox(self.nav, self.recent_label, self.recent, bottom, spacing=t.SPACE_S)
        layout.setContentsMargins(t.SPACE_S, t.SPACE_L, t.SPACE_S, t.SPACE_S)
        layout.setStretch(2, 1)
        side.setLayout(layout)
        return side

    def _build_menus(self) -> None:
        bar = self.menuBar()

        def entry(menu, text: str, function, keys=None) -> None:
            action = menu.addAction(text)
            action.triggered.connect(lambda: function())
            if keys is not None:
                action.setShortcut(keys)

        standard = QtGui.QKeySequence.StandardKey
        file = bar.addMenu(tr("File"))
        entry(file, tr("New note"), self.new_note, standard.New)
        entry(file, tr("Add files …"), self.choose_files, standard.Open)
        entry(file, tr("Add link …"), self.ask_link, "Ctrl+L")
        file.addSeparator()
        entry(file, tr("Bring in a QualCoder project …"), self.choose_project)
        edit = bar.addMenu(tr("Edit"))
        entry(edit, tr("Paste into the library"), self.paste, standard.Paste)
        entry(edit, tr("Find"), self.find, standard.Find)
        look = bar.addMenu(tr("Look"))
        for number, name in enumerate((tr("Library"), tr("Topics"), tr("Map"))):
            entry(look, name, lambda n=number: self._go(n), f"Ctrl+{number + 1}")
        look.addSeparator()
        entry(look, tr("Full look"), self.show_full)

    def _add_menu(self) -> None:
        menu = QtWidgets.QMenu(self.pane)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for text, function in ((tr("Files …"), self.choose_files), (tr("Link …"), self.ask_link),
                               (tr("New note"), self.new_note)):
            menu.addAction(text).triggered.connect(lambda _=False, f=function: f())
        menu.popup(self.add_button.mapToGlobal(QtCore.QPoint(0, -menu.sizeHint().height())))

    def _more_menu(self, button: QtWidgets.QWidget) -> None:
        menu = QtWidgets.QMenu(self.pane)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction(tr("Bring in a QualCoder project …")).triggered.connect(lambda: self.choose_project())
        menu.addSeparator()
        menu.addAction(tr("Full look")).triggered.connect(lambda: self.show_full())
        menu.popup(button.mapToGlobal(QtCore.QPoint(0, -menu.sizeHint().height())))

    # ---- what the pages need -------------------------------------------------------------------

    @property
    def app(self):
        return self.full.app

    @property
    def store(self) -> Store:
        return Store(self.app.conn, self.app.settings['codername'])

    @property
    def relation_views(self):
        return self.full.relation_views

    @property
    def model(self) -> RelationsModel:
        return RelationsModel(self.app.conn, self.app.settings['codername'])

    @property
    def base_size(self) -> int:
        return int(self.app.settings['fontsize'])

    def changed(self, tables: list[str]) -> None:
        """A page has stored something."""

        self.app.delete_backup = False
        self.app.project_events.emit_table_changes(tables, source=self)
        self.refresh()

    def _project_data_changed(self, tables, source) -> None:
        if source is not self and WATCHED.intersection(tables or ()) and self.isVisible():
            self._refresh_timer.start()

    def show_library_data(self) -> None:
        """The library was opened, or the window comes to the front again."""

        events = self.app.project_events
        if events is not self._events:
            events.project_data_changed.connect(self._project_data_changed)
            self._events = events
        if self.pane.base_size != self.base_size:
            self.pane.set_base_size(self.base_size)
        self.page_map._fresh = True
        if self.page_reader.fid is not None and self.store.source(self.page_reader.fid) is None:
            self.page_reader.close()
            self.pages.setCurrentWidget(self.page_library)
        if self.pages.currentWidget() is self.page_reader:
            self.open_source(self.page_reader.fid)  # the full look may have changed the text
        self.refresh()

    def refresh(self) -> None:
        self._refresh_timer.stop()
        if self.app.conn is None:
            return
        self._fill_recent()
        page = self.pages.currentWidget()
        if page is not self.page_editor:
            page.refresh()

    def _fill_recent(self) -> None:
        sources = {s.fid: s for s in self.store.sources()}
        stored = str(library.settings(self.app).value("recent", "") or "")
        fids = [int(x) for x in stored.split() if x.isdigit() and int(x) in sources]
        fids += [fid for fid in sources if fid not in fids]
        self.recent.clear()
        current = self.page_reader.fid if self.pages.currentWidget() is self.page_reader else None
        for fid in fids[:RECENT]:
            row = w.fill_row(QtWidgets.QTreeWidgetItem(self.recent, [sources[fid].name]),
                             icon_name=self.icon_of(sources[fid]))
            row.setData(0, FID_ROLE, fid)
            row.setSelected(fid == current)
        self.recent_label.setVisible(bool(fids))
        index = self.pages.currentIndex()
        self.nav.clearSelection()
        if index < self.nav.topLevelItemCount():
            self.nav.topLevelItem(index).setSelected(True)

    @staticmethod
    def icon_of(source: Source) -> str:
        if source.kind != 'text':
            return source.kind
        return 'link' if web.is_link(next(iter(source.memo.splitlines()), "")) else 'text' if source.mediapath else 'memo'

    def kind_name(self, source: Source) -> str:
        return {'pdf': tr("PDF"), 'image': tr("Picture"), 'audio': tr("Audio"), 'video': tr("Video"), 'link': tr("Web page"),
                'memo': tr("Note"), 'text': tr("Text")}[self.icon_of(source)]

    # ---- going about ---------------------------------------------------------------------------

    def save_open_edits(self) -> None:
        if self.app.conn is None:
            return
        page = self.pages.currentWidget()
        if page is self.page_editor:
            page.save()
        elif page is not self.page_library:
            page.save_open_edits()

    def _go(self, index: int) -> None:
        self.save_open_edits()
        self.pages.setCurrentIndex(index)
        self.refresh()

    def show_library(self) -> None:
        self._go(0)

    def open_source(self, fid: int) -> None:
        self.save_open_edits()
        if self.store.source(fid) is None:
            self.show_library()
            return
        settings = library.settings(self.app)
        recent = [x for x in str(settings.value("recent", "") or "").split() if x != str(fid)]
        settings.setValue("recent", " ".join([str(fid), *recent][:30]))
        self.pages.setCurrentWidget(self.page_reader)
        self.page_reader.open(fid)
        self._fill_recent()

    def open_coding(self, coding: Coding) -> None:
        self.open_source(coding.fid)
        if self.page_reader.views.currentWidget() is not self.page_reader.other:
            QtCore.QTimer.singleShot(50, lambda: self.page_reader.viewer.show_coding(coding))

    def show_passage(self, passage: Passage) -> None:
        """Evidence of a relation, asked for by the views of level 2."""

        rect = (passage.x1, passage.y1, passage.width, passage.height) if passage.kind == 'image' else None
        self.open_coding(Coding('imid' if rect else 'ctid', 0, 0, passage.fid, "", passage.seltext or "",
                                passage.pos0 or 0, passage.pos1 or 0, passage.pdf_page, rect, "", ""))
        self.raise_()
        self.activateWindow()

    def show_code(self, cid: int) -> None:
        """Everything about a code: on the board, with its passages from all sources."""

        self.save_open_edits()
        self.page_board.picked = {('code', cid): None}
        self.page_board.search.clear()
        self._go(1)

    def find(self) -> None:
        page = self.pages.currentWidget()
        if page is self.page_reader:
            page.start_find()
        elif page is not self.page_editor:
            page.search.setFocus()

    def show_full(self) -> None:
        self.save_open_edits()
        self.full.look.show_full()

    def open_in_full(self, fid: int) -> None:
        kind = self.store.source(fid).kind
        self.show_full()
        if kind in ('audio', 'video'):
            self.full.av_coding()

    # ---- adding (SIM-03) -------------------------------------------------------------------------

    @staticmethod
    def items_of(mime: QtCore.QMimeData) -> list:
        """Files, links, text or a picture from a drop or the clipboard."""

        if mime.hasFormat(NODES_MIME):
            return []
        if mime.hasUrls():
            items = [Path(url.toLocalFile()) if url.isLocalFile() else url.toString(
                QtCore.QUrl.ComponentFormattingOption.FullyEncoded) for url in mime.urls()]
            items = [item for item in items if isinstance(item, Path) or web.is_link(item)]
            if items:
                return items
        if mime.hasText() and mime.text().strip():
            lines = [line.strip() for line in mime.text().splitlines() if line.strip()]
            return lines if all(web.is_link(line) for line in lines) else [mime.text()]
        if mime.hasImage():
            image = QtGui.QImage(mime.imageData())
            return [] if image.isNull() else [image]
        return []

    def dragEnterEvent(self, event):
        if not event.mimeData().hasFormat(NODES_MIME) and (
                event.mimeData().hasUrls() or event.mimeData().hasText() or event.mimeData().hasImage()):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.cover.cover()

    def dragMoveEvent(self, event):
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def dragLeaveEvent(self, event):
        self.cover.hide()

    def dropEvent(self, event):
        self.cover.hide()
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        self.add_items(self.items_of(event.mimeData()))

    def paste(self) -> None:
        field = QtWidgets.QApplication.focusWidget()
        if isinstance(field, (QtWidgets.QLineEdit, QtWidgets.QPlainTextEdit)):
            field.paste()
        else:
            self.add_items(self.items_of(QtGui.QGuiApplication.clipboard().mimeData()))

    def add_items(self, items: list) -> None:
        """Add files, links, text and pictures. One that arrives alone is opened."""

        projects = [item for item in items if isinstance(item, Path) and item.suffix.lower() == ".qda" and item.is_dir()]
        for project in projects:
            self.bring_in(project)
        files = add.all_files([item for item in items if isinstance(item, Path) and item not in projects])
        items = files + [item for item in items if not isinstance(item, Path)]
        if not items:
            return
        self.save_open_edits()
        self._queue += items
        self.toast.say(tr("Adding “%s” …") % add.name_of(items[0]) if len(items) == 1
                       else tr("Adding %d …") % len(items), seconds=0)
        if self._bringer is None:
            self._bring_next()

    def _bring_next(self) -> None:
        self._bringer = add.Bringer(self._queue, Path(self.app.project_path), self)
        self._queue = []
        self._bringer.brought.connect(self._brought)
        self._bringer.failed.connect(lambda name, text: self._failed.append((name, text)))
        self._bringer.finished.connect(self._all_brought)
        self._bringer.start()

    def _brought(self, brought: add.Brought) -> None:
        if self.app.conn is None:  # the window is being closed
            return

        def progress(page: int, pages: int) -> None:
            if page % 10 == 0:
                self.toast.say(tr("Reading “%s”: page %d of %d") % (brought.name, page, pages), seconds=0)
                self.toast.repaint()

        try:
            fid, new = add.finish(brought, self.store, progress)
        except add.AddError as err:
            self._failed.append((brought.name, str(err)))
            return
        (self._added if new else self._known).append(fid)
        if new:
            self._source_added(fid)

    def _source_added(self, fid: int) -> None:
        source = self.store.source(fid)
        if source.kind in ('text', 'pdf'):
            self.app.vectorstore_import_document(fid, source.name, self.store.text(fid))  # only when it is switched on
        self.app.delete_backup = False
        self.app.project_events.emit_table_changes(['source', 'attribute'], source=self)

    def _all_brought(self) -> None:
        self._bringer.deleteLater()
        self._bringer = None
        if self.app.conn is None:
            return
        if self._queue:
            self._bring_next()
            return
        added, known, failed = self._added, self._known, self._failed
        self._added, self._known, self._failed = [], [], []
        self.toast.hide()
        if len(added) + len(known) == 1:
            self.open_source((added + known)[0])
            if known:
                self.toast.say(tr("This is in your library already."))
        elif added or known:
            self.show_library()
            self.toast.say(tr("%d added") % len(added))
        if failed:
            inform(self, tr("This could not be added"), "\n\n".join(f"{name}\n{text}" for name, text in failed[:8]))

    def choose_files(self) -> None:
        kinds = add.TEXTS | {'.pdf'} | add.IMAGES | add.OTHER_IMAGES | add.AUDIO | add.VIDEO
        names, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, tr("Add files"), str(Path.home()),
            tr("Files") + " (" + " ".join(f"*{kind}" for kind in sorted(kinds)) + ")")
        self.add_items([Path(name) for name in names])

    def ask_link(self) -> None:
        copied = QtGui.QGuiApplication.clipboard().text().strip()
        link = LineDialog.ask(self, tr("Add link"), "https://", tr("Add"), copied if web.is_link(copied) else "",
                              self.base_size)
        if link and "://" not in link:
            link = "https://" + link
        if link and not web.is_link(link):
            self.toast.say(tr("This is not a web address."))
        elif link:
            self.add_items([link])

    def new_note(self) -> None:
        self.save_open_edits()
        self.pages.setCurrentWidget(self.page_editor)
        self.page_editor.open(None)
        self._fill_recent()

    def add_note(self, text: str) -> int:
        fid, _ = add.finish(add.Brought(add.title_of(text), text=text), self.store)
        self._source_added(fid)
        return fid

    def edit_text(self, fid: int) -> None:
        self.save_open_edits()
        self.pages.setCurrentWidget(self.page_editor)
        self.page_editor.open(fid)

    def text_changed(self, fid: int) -> None:
        self.app.vectorstore_import_document(fid, self.store.source(fid).name, self.store.text(fid))
        self.changed(['source', 'code_text', 'annotation', 'case_text'])

    def choose_project(self) -> None:
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, tr("Choose the project folder (.qda)"),
                                                            self.app.settings['directory'] or str(Path.home()))
        if folder:
            self.bring_in(Path(folder))

    def bring_in(self, project: Path) -> None:
        """Copy another project into the library (SIM-02)."""

        if not ask(self, tr("Bring this project into your library?"),
                   tr("All sources, codes and connections of “%s” are copied. The project itself stays as it is.")
                   % project.name.removesuffix(".qda"), tr("Bring in")):
            return
        self.save_open_edits()
        error = library.bring_in(self.full, project)
        if error:
            inform(self, tr("The project could not be brought in."), error)
            return
        self.page_map._fresh = True
        self.show_library()
        self.toast.say(tr("“%s” is in your library now.") % project.name.removesuffix(".qda"))

    # ---- sources -------------------------------------------------------------------------------

    def source_menu(self, fid: int, position: QtCore.QPoint) -> None:
        menu = QtWidgets.QMenu(self.pane)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        source = self.store.source(fid)
        link = next(iter(source.memo.splitlines()), "").strip()
        if web.is_link(link):
            menu.addAction(tr("Open in the browser")).triggered.connect(
                lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(link)))
        if self.pages.currentWidget() is self.page_reader:
            menu.addAction(tr("Find")).triggered.connect(lambda: self.page_reader.start_find())
        menu.addAction(tr("Delete …")).triggered.connect(lambda: self.delete_source(fid))
        menu.popup(position)

    def delete_source(self, fid: int) -> None:
        source = next(s for s in self.store.sources() if s.fid == fid)
        text = tr("“%s” is removed from your library. This cannot be undone.") % source.name
        if source.codings:
            text += " " + tr("Its %d coded passages go too, the codes stay.") % source.codings
        if not ask(self, tr("Delete source?"), text, tr("Delete"), 'danger'):
            return
        if self.page_reader.fid == fid:
            self.page_reader.close()
        self.store.delete_source(fid, Path(self.app.project_path))
        self.app.vectorstore_delete_document(fid)
        self.pages.setCurrentWidget(self.page_library)
        self.changed(['source', 'code_text', 'code_image', 'code_av', 'annotation', 'case_text', 'attribute'])

    # ---- codes, topics, connections ----------------------------------------------------------------

    def remove_coding(self, coding: Coding) -> None:
        removed, tables = self.store.remove_coding(coding.kind, coding.id), ['code_text', 'code_image']
        self.changed(tables)

        def undo() -> None:
            self.store.restore_coding(removed)
            self.changed(tables)

        self.toast.say(tr("Code removed from the passage"), tr("Undo"), undo)

    def rename_code(self, cid: int, name: str) -> None:
        """A name that another code has offers to merge both."""

        try:
            self.store.rename_code(cid, name)
        except NameTaken as err:
            if confirm_merge(self, err.name):
                self.store.merge_codes(cid, err.item)
                self.page_board.picked = {('code', err.item): None}
                self.page_board.details.node = self.page_map.details.node = None
                self.page_map.canvas.chosen = None
        # Later: a field that is just saving itself must not be removed.
        QtCore.QTimer.singleShot(0, lambda: self.changed(['code_name', 'code_text', 'code_image', 'code_av', 'relation']))

    def delete_node(self, node: Node) -> None:
        kind, id_ = node
        if kind == 'code':
            if not confirm_code_delete(self, id_):
                return
            self.store.delete_code(id_)
        elif kind == 'category':
            if not self.relation_views.confirm_delete([], [id_]):
                return
            self.store.delete_topic(id_)
        else:
            self.relation_views.delete_relation(id_, self)
        self.page_board.details.show_node(None)
        self.page_map.pick(None)
        self.changed(['code_name', 'code_cat', 'code_text', 'code_image', 'code_av', 'relation'])

    def turn_relation(self, relid: int) -> None:
        """Cause becomes effect and the other way round."""

        model = self.model
        relation = model.get_relation(relid)
        first, second = (role.roleid for role in model.get_type(relation.rtid).roles)
        model.save_relation(relid, relation.rtid,
                            [(second if m.roleid == first else first, m.item_type, m.item_id) for m in relation.members],
                            [(e.psid, e.comment) for e in relation.evidence])
        self.changed(['relation'])

    def is_on_map_page(self) -> bool:
        return self.pages.currentWidget() is self.page_map

    def store_places(self, places: dict[Node, tuple[float, float]]) -> None:
        self.store.set_places(places)
        self.app.delete_backup = False

    def put_on_map(self, node: Node) -> None:
        self._go(2)
        if node not in self.page_map.canvas.items_by_node:
            self.page_map.bring([node], self.page_map._middle())
        self.page_map.canvas.centerOn(self.page_map.canvas.items_by_node[node])
        self.page_map.pick(node)

    def take_from_map(self, node: Node) -> None:
        self.store.take_from_map(node)
        self.page_map.pick(None)
        self.page_map.refresh()

    # ---- end ---------------------------------------------------------------------------------

    def closeEvent(self, event):
        """Closing this window ends the program, also the full look behind it."""

        self.save_open_edits()
        if self._bringer is not None:
            self._bringer.requestInterruption()
            self._bringer.wait()
        library.settings(self.app).setValue("simple_window", self.saveGeometry())
        event.accept()
        self.page_reader.close()
        if self.full.look.is_simple:
            self.full.force_quit = True
            self.full.close()
            QtWidgets.QApplication.quit()
