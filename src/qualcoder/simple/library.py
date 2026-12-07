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

"""The one library behind the simple look (SIM-02, SIM-10). It is an ordinary QualCoder project."""

import datetime
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from PyQt6 import QtCore, QtWidgets

from .. import merge_projects
from ..fork_i18n import tr

logger = logging.getLogger(__name__)

NAME = "QualCoder Library"
KEPT_COPIES = 10


def settings(app) -> QtCore.QSettings:
    return QtCore.QSettings(str(Path(app.confighome) / "fork_layout.ini"), QtCore.QSettings.Format.IniFormat)


def library_path(app) -> Path:
    return Path(settings(app).value("library", "") or Path.home() / f"{NAME}.qda")


class _NoProgress:
    """Stands in for the progress window: opening the library should show nothing."""

    def __getattr__(self, name):
        return lambda *args: None


@contextmanager
def _without(owner, **replaced) -> Iterator[None]:
    """Replace functions of an object for a moment."""

    before = {name: vars(owner).get(name) for name in replaced if hasattr(owner, name)}
    for name, value in replaced.items():
        setattr(owner, name, value)
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                delattr(owner, name)
            else:
                setattr(owner, name, value)


def open_library(window) -> bool:
    """Open the library, make it first when there is none. No questions, no progress window."""

    path = library_path(window.app)
    if window.app.conn is not None and Path(window.app.project_path) == path:
        return True
    with _without(window, _show_project_open_progress=lambda name: _NoProgress()):
        if not (path / "data.qda").is_file():
            if path.exists():
                QtWidgets.QMessageBox.warning(None, tr("The library cannot be opened"), str(path))
                return False
            # new_project() asks for a name with this function; the library has one already.
            chosen = staticmethod(lambda *args, **kwargs: (str(path)[:-4], ""))
            with _without(QtWidgets.QFileDialog, getSaveFileName=chosen):
                window.new_project()
        else:
            _keep_coder_name(path, window.app.settings['codername'])
            copies = window.app.settings['backup_on_open']
            window.app.settings['backup_on_open'] = 'False'  # copies the whole folder; see back_up()
            try:
                window.open_project(str(path))
            finally:
                window.app.settings['backup_on_open'] = copies
    if window.app.conn is None or Path(window.app.project_path) != path:
        return False
    settings(window.app).setValue("library", str(path))
    try:
        back_up(window.app.conn, path)
    except (OSError, sqlite3.Error) as err:
        logger.warning("Backup of the library: %s", err)
    return True


def _keep_coder_name(path: Path, name: str) -> None:
    """QualCoder asks when the name in the settings is not the last one of the project. In the
    library the name from the settings always goes on, as with the answer "Keep"."""

    try:
        conn = sqlite3.connect(path / "data.qda")
        try:
            conn.execute("UPDATE project SET codername = ?", [name])
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error as err:  # then QualCoder asks
        logger.warning(str(err))


def back_up(conn: sqlite3.Connection, path: Path, always: bool = False) -> Path | None:
    """Copy the database into the folder "backups" of the library, once a day.
    always: also when there is a copy of today already
    """

    folder = path / "backups"
    folder.mkdir(exist_ok=True)
    now = datetime.datetime.now()
    target = folder / f"data {now:%Y-%m-%d}.qda"
    if target.exists():
        if not always:
            return None
        target = folder / f"data {now:%Y-%m-%d %H.%M.%S}.qda"
    copy = sqlite3.connect(target)
    try:
        conn.backup(copy)
    finally:
        copy.close()
    for old in sorted(folder.glob("data *.qda"))[:-KEPT_COPIES]:
        old.unlink()
    return target


def bring_in(window, project: Path) -> str | None:
    """Copy everything of another project into the library; that project stays as it is.
    Returns:
        what went wrong, None when it worked
    """

    app = window.app
    if project.resolve() == Path(app.project_path).resolve():
        return tr("This is the library itself.")
    if not (project / "data.qda").is_file():
        return tr("This folder is not a QualCoder project.")
    said: list[str] = []

    class Quiet:  # for the messages at the end of a merge
        def __init__(self, app_, title, text="", icon=""):
            said.append(text)

        def exec(self):
            return 0

    back_up(app.conn, Path(app.project_path), always=True)
    app.conn.commit()
    with _without(merge_projects, Message=Quiet), _without(app, save_backup=lambda suffix="": ("", "")):
        merger = merge_projects.MergeProjects(app, str(project), show_preview=False)
    window.ui.textEdit.append(merger.summary_msg)
    if merger.projects_merged:
        return None
    return "\n".join(said[-1:]) or tr("The project could not be brought in.")
