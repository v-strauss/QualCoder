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

"""The simple look (SIM-01 to SIM-12): one library, drop something in, code, group, connect.

It is a second face of the same program. QualCoder's main window, here called the full look,
stays as it is. While the simple look is in front, the full one runs unseen behind it and owns
App, database and project, so both always show the same data."""

from PyQt6 import QtCore, QtGui
from PyQt6.QtCore import Qt

from ..fork_i18n import tr
from . import library


def choose(app) -> None:
    """FORK-HOOK(SIM-01), called in gui() before the main window is made."""

    app.start_simple = library.settings(app).value("look", "simple") != "full"


def install(window) -> None:
    """FORK-HOOK(SIM-01), called at the end of MainWindow.init_ui, before the window is shown."""

    window.look = Look(window)
    if getattr(window.app, 'start_simple', False):
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window._offer_first_ai_setup = lambda: None  # the AI menu of the full look still has the setup


def start(window, project_path: str | None) -> str | None:
    """FORK-HOOK(SIM-01), called in gui() before QualCoder opens the last project.
    Returns:
        the project that QualCoder opens, None when the simple look has opened the library
    """

    if not getattr(window.app, 'start_simple', False):
        return project_path
    if window.look.show_simple():
        return None
    window.look.show_full()
    return project_path


class Look(QtCore.QObject):
    """Switches between both looks."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window  # QualCoder's MainWindow
        self.simple = None  # SimpleWindow, made with the first use
        self.is_simple = False
        bar = window.ui.menubar
        self.menu = bar.addMenu(tr("Look"))
        bar.insertMenu(window.ui.menuHelp.menuAction(), self.menu)
        action = QtGui.QAction(tr("Simple look"), self.menu)
        action.triggered.connect(lambda: self.show_simple())
        self.menu.addAction(action)

    @property
    def front(self):
        """Window that dialogs belong to."""

        return self.simple if self.is_simple else self.window

    def show_simple(self) -> bool:
        """Open the library in the simple look. False when that did not work or the user stopped it."""

        from .window import SimpleWindow

        window = self.window
        if self.is_simple:
            return True
        if window.app.conn is not None and not window.confirm_leave_unsaved():
            return False
        if not library.open_library(window):
            return False
        self._remember("simple")
        if self.simple is None:
            self.simple = SimpleWindow(window)
        self.is_simple = True
        window.force_quit = True  # the simple look has nothing unsaved, so quitting needs no question
        self.simple.show_library_data()
        self.simple.show()
        self.simple.raise_()
        self.simple.activateWindow()
        window.hide()
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        return True

    def show_full(self) -> None:
        window = self.window
        self._remember("full")
        self.is_simple = False
        window.force_quit = False
        window.hide()
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, False)
        window.show()
        window.raise_()
        window.activateWindow()
        if self.simple is not None:
            self.simple.save_open_edits()
            self.simple.hide()

    def _remember(self, look: str) -> None:
        library.settings(self.window.app).setValue("look", look)

    def project_closed(self) -> None:
        if self.simple is not None and self.is_simple:
            self.simple.save_open_edits()
