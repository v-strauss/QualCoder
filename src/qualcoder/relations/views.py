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

"""Connects level 2 with QualCoder's main window: docks, menu, shortcuts, coding views.

One RelationViews belongs to the main window and lives as app.relation_views, where the hooks
find it. The views ask it for the model and tell it about changes; it knows the project."""

import builtins
import logging
import re
from pathlib import Path

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt

from ..design import style
from ..design import widgets as w
from ..design.icons import icon
from ..fork_i18n import set_language, tr
from . import report, schema
from .model import RelationsError, RelationsModel
from .ui_card import RelationCard
from .ui_common import Item, Question, ask, inform, tree_item
from .ui_evidence import CodeRelationDialog, PdfEvidence, TextEvidence, hide_old_links
from .ui_network import NetworkView
from .ui_overview import Overview
from .ui_profile import Profile
from .ui_tray import Tray
from .ui_tree import RelationTree
from .ui_type import TypeDialog

logger = logging.getLogger(__name__)

# Changes of these tables by QualCoder can change what the views show.
WATCHED_TABLES = {'code_name', 'code_cat', 'code_text', 'code_image', 'code_av', 'source', 'relation'}
EVIDENCE_VIEWS = {'DialogCodeText': TextEvidence, 'DialogCodePdf': PdfEvidence}


def install(window) -> None:
    """FORK-HOOK(DES-05), called at the end of MainWindow.init_ui."""

    set_language(window.app.settings.get('language', 'en'))  # the docks and the menu are built before a project opens
    window.relation_views = RelationViews(window)


def project_opened(window) -> None:
    """FORK-HOOK(DES-05), called when a project is open and migrated."""

    if getattr(window, 'relation_views', None) is not None:
        window.relation_views.project_opened()


def project_closed(window) -> None:
    """FORK-HOOK(DES-05), called before QualCoder closes the project's database."""

    if getattr(window, 'look', None) is not None:
        window.look.project_closed()
    if getattr(window, 'relation_views', None) is not None:
        window.relation_views.project_closed()


def dialog_opened(window, dialog) -> None:
    """FORK-HOOK(UI-03), called when QualCoder puts a dialog into one of its tabs."""

    if getattr(window, 'relation_views', None) is not None:
        window.relation_views.dialog_opened(dialog)


class RelationViews(QtCore.QObject):
    CODE_KEYS = "Ctrl+Shift+R"
    TRAY_KEYS = "Ctrl+Shift+A"

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._connected = None  # project events this object listens to
        self.is_open = False
        self.cards: list[RelationCard] = []
        self.overview: Overview | None = None
        self._refresh_timer = QtCore.QTimer(self, singleShot=True, interval=120)
        self._refresh_timer.timeout.connect(self.refresh)
        self.tree, self.profile, self.tray = RelationTree(self), Profile(self), Tray(self)
        sides = Qt.DockWidgetArea
        self.docks = {
            'tree': self._dock('fork_relation_tree', tr("Relations"), self.tree, sides.LeftDockWidgetArea),
            'profile': self._dock('fork_code_profile', tr("Code profile"), self.profile, sides.RightDockWidgetArea),
            'tray': self._dock('fork_relation_tray', tr("Relation in progress"), self.tray, sides.RightDockWidgetArea)}
        self._default_layout = window.saveState()
        self.network = NetworkView(self)
        self._add_network_tab()
        self._actions: list[QtGui.QAction] = []
        self._build_menu()
        self._follow_app()
        window.installEventFilter(self)
        self._show_docks(False)

    @property
    def app(self):
        """QualCoder's App. Creating a project replaces it, so it is never kept."""

        return self.window.app

    def _follow_app(self) -> None:
        """Make this object known to the current App and listen to its changes."""

        self.app.relation_views = self
        events = self.app.project_events
        if events is not self._connected:
            events.project_data_changed.connect(self._project_data_changed)
            self._connected = events

    # ---- what the views need -----------------------------------------------------------------

    @property
    def model(self) -> RelationsModel | None:
        """The relations of the open project."""

        if not self.is_open or self.app.conn is None:
            return None
        return RelationsModel(self.app.conn, self.app.settings['codername'])

    @property
    def front(self) -> QtWidgets.QWidget:
        """The window the user sees: QualCoder's own or the simple look (SIM-01)."""

        look = getattr(self.window, 'look', None)
        return self.window if look is None else look.front

    @property
    def base_size(self) -> int:
        return int(self.app.settings['fontsize'])

    @property
    def project_name(self) -> str:
        return self.app.project_name.removesuffix(".qda")

    @property
    def export_folder(self) -> Path:
        """Where QualCoder exported last, otherwise the home folder."""

        folder = Path(self.app.last_export_directory or "")
        return folder if self.app.last_export_directory and folder.is_dir() else Path.home()

    def log(self, text: str) -> None:
        self.window.ui.textEdit.append(text)

    def changed(self) -> None:
        """A view has stored something."""

        self.app.delete_backup = False  # QualCoder otherwise drops the backup of an unchanged project
        self.app.project_events.emit_table_changes(['relation'], source=self)
        self.refresh()

    def refresh(self) -> None:
        self._refresh_timer.stop()
        if not self.is_open:
            return
        for name, pane in (('tree', self.tree), ('profile', self.profile), ('tray', self.tray)):
            if not self.docks[name].isHidden():
                pane.refresh()
        for view in self._evidence_views():
            view.refresh()
        for card in list(self.cards):
            card.project_changed()
        overview = self._live_overview()
        if overview is not None:
            overview.refresh()
        if self.network.isVisible():  # otherwise the tab does it when it is shown
            self.network.refresh()

    def _project_data_changed(self, tables, source) -> None:
        if source is not self and WATCHED_TABLES.intersection(tables or ()):
            self._refresh_timer.start()

    def eventFilter(self, watched, event) -> bool:
        """The settings dialog sets a new stylesheet on the window when the font size changes."""

        if event.type() == QtCore.QEvent.Type.StyleChange:
            for pane in [self.tree, self.profile, self.tray, *self.cards, self._live_overview(), self.network]:
                if pane is not None and pane.base_size != self.base_size:
                    pane.set_base_size(self.base_size)
        return False

    # ---- window ------------------------------------------------------------------------------

    def _dock(self, name: str, title: str, pane: w.Pane, side) -> QtWidgets.QDockWidget:
        dock = QtWidgets.QDockWidget(title, self.window)
        dock.setObjectName(name)  # saveState() needs it
        dock.setWidget(pane)
        self.window.addDockWidget(side, dock)
        dock.visibilityChanged.connect(lambda visible: visible and self.is_open and pane.refresh())
        return dock

    def _add_network_tab(self) -> None:
        """The network is a main tab of its own, after the reports (UI-06). It is there while a project is open."""

        window, tabs, title = self.window, self.window.ui.tabWidget, tr("Network")
        try:
            image = icon('network', style.current_theme(), self.app.highlight_color())
        except Exception as err:  # as in QualCoder: without the icon font the tab has no icon
            logger.warning(str(err))
            image = QtGui.QIcon()
        index = tabs.insertTab(tabs.indexOf(window.ui.tab_reports) + 1, self.network, image, title)
        rail = getattr(window, 'main_tab_rail', None)
        if rail is not None and rail.enabled:  # icons only: the rail keeps the titles of the tabs it knows
            rail.original_texts[self.network], rail.original_tooltips[self.network] = title, ""
            tabs.setTabText(index, "")
            tabs.setTabToolTip(index, title)
            if hasattr(tabs.tabBar(), 'setAccessibleTabName'):
                tabs.tabBar().setAccessibleTabName(index, title)
        tabs.currentChanged.connect(lambda: self.is_open and tabs.currentWidget() is self.network
                                    and self.network.refresh())
        self._show_network_tab(False)

    def _show_network_tab(self, visible: bool) -> None:
        tabs = self.window.ui.tabWidget
        if not visible and tabs.currentWidget() is self.network:
            tabs.setCurrentWidget(self.window.ui.tab_action_log)
        tabs.setTabVisible(tabs.indexOf(self.network), visible)

    def _build_menu(self) -> None:
        bar = self.window.ui.menubar
        menu = QtWidgets.QMenu(tr("Relations"), bar)
        bar.insertMenu(self.window.ui.menuAnalysis.menuAction(), menu)
        self.menu = menu

        def add(text: str, function, keys: str = "") -> None:
            action = menu.addAction(text)
            action.triggered.connect(lambda: function())
            if keys:
                action.setShortcut(keys)
            self._actions.append(action)

        add(tr("New relation …"), lambda: self.open_relation(None))
        add(tr("Code relation …"), self.code_relation, self.CODE_KEYS)
        add(tr("Add to relation in progress"), self.add_to_tray, self.TRAY_KEYS)
        menu.addSeparator()
        add(tr("New relation type …"), lambda: self.new_type(self.window))
        add(tr("Templates for relation types …"), self.tree.add_templates)
        menu.addSeparator()
        add(tr("Overview of relations"), self.show_overview)
        add(tr("Network of relations"), self.show_network)
        menu.addSeparator()
        for dock in self.docks.values():
            action = dock.toggleViewAction()
            menu.addAction(action)
            self._actions.append(action)
        for action in self._actions:
            action.setEnabled(False)

    def _settings(self) -> QtCore.QSettings:
        return QtCore.QSettings(str(Path(self.app.confighome) / "fork_layout.ini"), QtCore.QSettings.Format.IniFormat)

    def _show_docks(self, visible: bool) -> None:
        for dock in self.docks.values():
            dock.setVisible(visible)
            dock.toggleViewAction().setEnabled(visible or self.is_open)

    def show_pane(self, name: str) -> None:
        self.docks[name].show()
        self.docks[name].raise_()

    # ---- project -----------------------------------------------------------------------------

    def project_opened(self) -> None:
        self._follow_app()
        if not schema.tables_exist(self.app.conn):
            return
        self.is_open = True
        self._show_network_tab(True)
        for action in self._actions:
            action.setEnabled(True)
        state = self._settings().value("docks")
        if not (state and self.window.restoreState(state)):
            self.window.restoreState(self._default_layout)
            self.docks['profile'].hide()  # appear with the first use
            self.docks['tray'].hide()
            self.docks['tree'].show()
            self.window.resizeDocks([self.docks['tree'], self.docks['profile']], [280, 320],
                                    Qt.Orientation.Horizontal)
        self.refresh()

    def project_closed(self) -> None:
        if not self.is_open:
            return
        for card in list(self.cards):
            card.finish_before_close()
        self.tray.clear()
        self._settings().setValue("docks", self.window.saveState())
        self.is_open = False
        self._refresh_timer.stop()
        self.profile.show_item(None)
        self.tree.refresh()
        self.network.clear()
        self._show_network_tab(False)
        self._show_docks(False)
        for action in self._actions:
            action.setEnabled(False)

    # ---- coding views (UI-03, UI-05) -----------------------------------------------------------

    def dialog_opened(self, dialog) -> None:
        """Connect a dialog of QualCoder: its code tree, and text or PDF with the evidence."""

        code_tree = getattr(dialog, 'code_tree', None)
        if code_tree is not None and hasattr(code_tree, 'menu_requested'):
            code_tree.menu_requested.connect(self.extend_code_menu)
        evidence = EVIDENCE_VIEWS.get(type(dialog).__name__)
        if evidence is not None and self.is_open:
            dialog.relation_evidence = evidence(self, dialog)

    def _evidence_views(self) -> list:
        layout = self.window.ui.tab_coding.layout()
        widgets = [layout.itemAt(i).widget() for i in range(layout.count())] if layout is not None else []
        return [d.relation_evidence for d in widgets if getattr(d, 'relation_evidence', None) is not None]

    def extend_code_menu(self, menu: QtWidgets.QMenu, selected) -> None:
        """Entries for a code or category in the code tree."""

        item = tree_item(selected)
        if item is None or not self.is_open:
            return
        first = menu.actions()[0] if menu.actions() else None
        for text, function in ((tr("Code profile"), lambda: self.show_profile(item)),
                               (tr("Show in the network"), lambda: self.show_network(item)),
                               (tr("New relation with this member …"), lambda: self.open_relation(None, items=[item])),
                               (tr("Add to relation in progress"), lambda: self.collect([item]))):
            action = QtGui.QAction(text, menu)
            action.triggered.connect(lambda _=False, f=function: QtCore.QTimer.singleShot(0, f))
            menu.insertAction(first, action)
        if first is not None:
            menu.insertSeparator(first)

    def extend_context_menu(self, evidence, menu: QtWidgets.QMenu, position: QtCore.QPoint) -> None:
        if self.is_open:
            hide_old_links(menu, getattr(builtins, '_', str))
            evidence.context_menu(menu, position)

    # ---- actions -----------------------------------------------------------------------------

    def show_profile(self, item: Item) -> None:
        self.show_pane('profile')
        self.profile.show_item(item)

    def collect(self, items: list[Item]) -> None:
        self.show_pane('tray')
        self.tray.take_items(items)

    def show_overview(self) -> None:
        overview = self._live_overview()
        if overview is not None:
            self.window.ui.tabWidget.setCurrentWidget(self.window.ui.tab_reports)
            return
        self.window.ui.textBrowser_reports.hide()
        overview = Overview(self)
        overview.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if self.window.tab_layout_helper(self.window.ui.tab_reports, overview):
            self.overview = overview
            overview.destroyed.connect(lambda: self._overview_gone(overview))

    def show_network(self, start: Item | None = None) -> None:
        """Show the network, from a code or category when one is given (REL-22)."""

        self.window.ui.tabWidget.setCurrentWidget(self.network)
        if start is not None:
            self.network.start_from(start)

    def _overview_gone(self, overview) -> None:
        if self.overview is overview:
            self.overview = None

    def _live_overview(self) -> Overview | None:
        """The overview while it is in the reports tab; QualCoder replaces it with the next report."""

        layout = self.window.ui.tab_reports.layout()
        if self.overview is None or layout is None or layout.indexOf(self.overview) < 0:
            self.overview = None
        return self.overview

    def export_report(self, relids: list[int], name: str, parent=None) -> None:
        """Ask for a file and write a report of these relations (REL-24).
        Args:
            name: what the report is about, e.g. the name of a type; part of title and file name
        """

        parent, word, page = parent or self.front, tr("Word document") + " (*.docx)", tr("Web page") + " (*.html)"
        file_name = re.sub(r'[\\/:*?"<>|\s]+', "_", f"{self.project_name}_{name}")[:100].strip("_.") + ".docx"
        path, chosen = QtWidgets.QFileDialog.getSaveFileName(parent, tr("Save report"),
                                                             str(self.export_folder / file_name), f"{word};;{page}")
        if not path:
            return
        if Path(path).suffix.lower() not in (".docx", ".html", ".htm"):
            path += ".html" if chosen == page else ".docx"
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)  # finding the pages reads the PDFs
        try:
            model = self.model
            blocks = report.report(model, relids, f"{self.project_name}: {name}",
                                   report.Pages(model, self.app.project_path))
            report.write(blocks, path)
            error = None
        except OSError as err:  # e.g. the file is open in Word
            error = str(err)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if error is not None:
            inform(parent, tr("The file could not be written"), error)
            return
        self.log(tr("Report saved: ") + path)

    def new_type(self, parent, name: str = "") -> int | None:
        """Create a type from anywhere, also while coding (REL-05)."""

        dialog = TypeDialog(parent, self.model, name=name, base_size=self.base_size)
        if not dialog.exec():
            return None
        self.changed()
        return dialog.rtid

    def open_relation(self, relid: int | None, rtid: int | None = None, items: list[Item] = (),
                      evidence: list[tuple[int, str]] = ()) -> RelationCard:
        """Show the card of a relation, or of a new one. See RelationCard for the arguments."""

        for card in self.cards:
            if relid is not None and card.relid == relid:
                if rtid:
                    card.set_type(rtid)
                card.raise_()
                card.activateWindow()
                return card
        card = RelationCard(self.front, self, relid, rtid, items, evidence)
        self.cards.append(card)
        card.finished.connect(lambda: self._card_closed(card, [psid for psid, _ in evidence]))
        card.show()
        return card

    def _card_closed(self, card: RelationCard, psids: list[int]) -> None:
        if card in self.cards:
            self.cards.remove(card)
        for psid in psids:
            self.discard(psid)

    def discard(self, psid: int) -> None:
        """Remove a passage that was only made for a step the user then cancelled."""

        used = ('passage', psid) in self.tray.items or any(row.psid == psid for card in self.cards
                                                           for row in card.evidence_rows)
        if self.model and not used:
            self.model.discard_passage(psid)

    def delete_relation(self, relid: int, parent=None) -> bool:
        label = self.model.relation_label(relid)
        if not ask(parent or self.front, tr("Delete relation?"),
                   tr("“%s” and its list of evidence will be deleted. Codes and codings stay.") % label,
                   tr("Delete"), 'danger'):
            return False
        self.model.delete_relation(relid)
        self.changed()
        return True

    def remove_evidence(self, reid: int, psid: int) -> None:
        self.model.remove_evidence(reid)
        self.discard(psid)
        self.changed()

    def _passage(self, ctid: int | None) -> int | None:
        """Passage of a coding, of the selection or of the coding at the text cursor."""

        model = self.model
        if ctid is not None:
            return model.passage_for_coding('ctid', ctid)
        for view in self._evidence_views():
            selected = view.selection()
            if selected is not None:
                return model.add_passage(view.fid, 'text', *selected)
            for coding in view.current_codings()[:1]:
                return model.passage_for_coding('ctid', coding['ctid'])
        inform(self.window, tr("No passage selected"),
               tr("Select a passage in “Code text” or “Code PDF” first."))
        return None

    def code_relation(self, ctid: int | None = None) -> None:
        """Make a passage evidence for a relation, existing or new (REL-09)."""

        try:
            psid = self._passage(ctid)
        except RelationsError as err:
            inform(self.window, tr("Not possible"), str(err))
            return
        if psid is None:
            return
        model = self.model
        passage = model.get_passage(psid)
        cids = model.coding_codes(passage.fid, passage.pos0, passage.pos1)
        suggested = [('code', cid) for cid in cids]
        if not model.list_relations():
            self.open_relation(None, items=suggested, evidence=[(psid, "")])
            return
        dialog = CodeRelationDialog(self.window, self, psid, cids)
        accepted, comment = dialog.exec(), dialog.comment.text().strip()
        if accepted and dialog.new_relation:
            self.open_relation(None, items=suggested, evidence=[(psid, comment)])
        elif accepted:
            for relid in dialog.relids:
                model.add_evidence(relid, psid, comment or None)
            self.changed()
        else:
            self.discard(psid)

    def add_to_tray(self) -> None:
        try:
            psid = self._passage(None)
        except RelationsError as err:
            inform(self.window, tr("Not possible"), str(err))
            return
        if psid is not None:
            self.collect([('passage', psid)])

    def go_to(self, psid: int) -> None:
        """Show a passage in its source."""

        passage = self.model.get_passage(psid)
        if passage is None:
            return
        if self.front is not self.window:
            self.front.show_passage(passage)
            return
        if passage.kind != 'text':
            inform(self.window, tr("Not possible yet"),
                   tr("Passages in images, audio and video can be shown with a later version."))
            return
        self.window.text_coding(task='documents', doc_id=passage.fid, doc_sel_start=passage.pos0,
                                doc_sel_end=passage.pos1)
        self.window.activateWindow()
        if not any(view.fid == passage.fid for view in self._evidence_views()):
            inform(self.window, tr("Source not shown"),
                   tr("The source is not in the file list. A file filter may hide it."))

    def confirm_delete(self, cids=(), catids=()) -> bool:
        """KON-02, REL-13: what becomes of the relations of codes and categories that are deleted?"""

        model = self.model
        relids = model.relations_of_items(cids, catids) if model else []
        if not relids:
            return True
        names = "\n".join("• " + model.relation_label(relid) for relid in relids[:8])
        if len(relids) > 8:
            names += "\n" + tr("and %d more") % (len(relids) - 8)
        text = tr("These relations lose members:") + f"\n{names}\n\n" + tr(
            "If you keep them, a relation whose role becomes empty is marked as incomplete.")
        dialog = Question(self.front, tr("What should happen to the relations?"), text, [
            ('cancel', tr("Cancel"), 'quiet'), ('delete', tr("Delete them too"), 'danger'),
            ('keep', tr("Keep them"), 'primary')], self.base_size)
        dialog.exec()
        if dialog.value == 'delete':
            # Without a commit: QualCoder's own deletion commits or rolls back both together.
            pending = RelationsModel(self.app.conn, autocommit=False)
            for relid in relids:
                pending.delete_relation(relid)
        return dialog.value != 'cancel'
