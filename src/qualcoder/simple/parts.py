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

"""Small parts that the pages of the simple look share."""

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from ..relations.ui_common import Entry, SearchPopup
from .store import Coding, Store

PANEL_WIDTH = 320


def clear(layout: QtWidgets.QLayout) -> None:
    """Remove everything from a layout."""

    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            clear(item.layout())
            item.layout().deleteLater()


def drop_focus(widget: QtWidgets.QWidget) -> None:
    """Return and Esc end writing in a field, as in the Finder."""

    widget.clearFocus()


# ---- fields that save by themselves ------------------------------------------------------------

class NameField(QtWidgets.QLineEdit):
    """A name that can be changed where it stands. Esc takes the change back."""

    renamed = pyqtSignal(str)

    def __init__(self, kind: str = 'title'):
        super().__init__()
        self.setProperty('kind', kind)
        self.setAccessibleName(tr("Name"))
        self._stored = ""
        self.editingFinished.connect(self.save)

    def set_name(self, name: str) -> None:
        self._stored = name
        if self.text() != name:
            self.setText(name)
            self.setCursorPosition(0)

    def save(self) -> None:
        name = " ".join(self.text().split())
        if not name:
            self.setText(self._stored)
        elif name != self._stored:
            self._stored = name
            self.renamed.emit(name)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.setText(self._stored)
            drop_focus(self)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            drop_focus(self)  # that saves
        else:
            super().keyPressEvent(event)


class NoteField(QtWidgets.QPlainTextEdit):
    """A note of any length, as high as its text. It saves after a short pause and when it is left."""

    written = pyqtSignal(str)

    def __init__(self, placeholder: str):
        super().__init__()
        self.setProperty('kind', 'bare')
        self.setPlaceholderText(placeholder)
        self.setAccessibleName(tr("Note"))
        self.setTabChangesFocus(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)
        self._stored = ""
        self._timer = QtCore.QTimer(self, singleShot=True, interval=700)
        self._timer.timeout.connect(self.save)
        self.textChanged.connect(self._changed)

    def set_note(self, text: str) -> None:
        self._stored = text
        if self.toPlainText() != text:
            self.setPlainText(text)
        self._timer.stop()
        self._fit()

    def _changed(self) -> None:
        self._timer.start()
        self._fit()

    def save(self) -> None:
        self._timer.stop()
        if self.toPlainText() != self._stored:
            self._stored = self.toPlainText()
            self.written.emit(self._stored)

    def _fit(self) -> None:
        lines, block = 0, self.document().firstBlock()
        while block.isValid():
            lines += max(1, block.layout().lineCount() if block.layout() else 1)
            block = block.next()
        self.setFixedHeight(max(1, lines) * self.fontMetrics().lineSpacing() + 6)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QtCore.QTimer.singleShot(0, self._fit)  # only now the lines are wrapped anew

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.save()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            drop_focus(self)
        else:
            super().keyPressEvent(event)


# ---- questions -----------------------------------------------------------------------------

class LineDialog(w.PaneDialog):
    """Asks for one line: a name or a link."""

    def __init__(self, parent, title: str, placeholder: str, action: str, text: str = "", base_size=None):
        super().__init__(parent, base_size=base_size)
        self.setWindowTitle(title)
        self.field = QtWidgets.QLineEdit(text)
        self.field.setPlaceholderText(placeholder)
        self.field.setAccessibleName(title)
        cancel, done = w.Button(tr("Cancel"), 'quiet'), w.Button(action, 'primary')
        done.setDefault(True)
        done.setEnabled(bool(text.strip()))
        cancel.clicked.connect(self.reject)
        done.clicked.connect(self.accept)
        self.field.textChanged.connect(lambda now: done.setEnabled(bool(now.strip())))
        self.setLayout(w.vbox(w.label(title, 'heading'), self.field, w.hbox(None, cancel, done), spacing=t.SPACE_M,
                              margin=t.SPACE_L))
        self.setMinimumWidth(420)
        self.field.selectAll()
        self.field.setFocus()

    @classmethod
    def ask(cls, parent, title: str, placeholder: str, action: str, text: str = "", base_size=None) -> str:
        dialog = cls(parent, title, placeholder, action, text, base_size)
        return dialog.field.text().strip() if dialog.exec() else ""


class NoteDialog(w.PaneDialog):
    """A note to a passage or on the map."""

    def __init__(self, parent, title: str, about: str, text: str, base_size=None):
        super().__init__(parent, base_size=base_size)
        self.setWindowTitle(title)
        self.field = QtWidgets.QPlainTextEdit(text)
        self.field.setAccessibleName(title)
        self.field.setMinimumHeight(140)
        cancel, done = w.Button(tr("Cancel"), 'quiet'), w.Button(tr("Save"), 'primary')
        cancel.clicked.connect(self.reject)
        done.clicked.connect(self.accept)
        done.setShortcut("Ctrl+Return")
        layout = w.vbox(w.label(title, 'heading'), spacing=t.SPACE_M, margin=t.SPACE_L)
        if about:
            layout.addWidget(w.label(about, 'hint', wrap=True))
        layout.addWidget(self.field, 1)
        layout.addLayout(w.hbox(None, cancel, done))
        self.setLayout(layout)
        self.setMinimumWidth(460)
        self.field.setFocus()
        self.field.moveCursor(QtGui.QTextCursor.MoveOperation.End)

    @classmethod
    def ask(cls, parent, title: str, about: str, text: str, base_size=None) -> str | None:
        """The text, None when it was cancelled."""

        dialog = cls(parent, title, about, text, base_size)
        return dialog.field.toPlainText().strip() if dialog.exec() else None


class ChoicePopup(SearchPopup):
    """Search list that also makes something new from the typed text. The new entry stands on
    top unless an existing one starts with the text; Ctrl+Return always makes the new one."""

    def refresh(self) -> None:
        self.list.clear()
        text = self.field.text().strip()
        entries = self._find(text)
        wanted = text.casefold()
        exact = any(entry.text.casefold() == wanted for entry in entries)
        rows = [(entry, 0 if entry.text.casefold() == wanted else 1 if entry.text.casefold().startswith(wanted) else 3)
                for entry in entries]
        if text and not exact and self._create_text:
            rows.append((Entry(None, f"{self._create_text} " + tr("“%s”") % text, icon_name='add'), 2))
        for entry, _ in sorted(rows, key=lambda row: row[1]):
            row = w.fill_row(QtWidgets.QTreeWidgetItem(self.list, [entry.text]), None, entry.color, entry.icon_name,
                             code=entry.code, note=entry.note)
            row.setData(0, Qt.ItemDataRole.UserRole, entry.key)
        self.list.setCurrentItem(self.list.topLevelItem(0))

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QtCore.QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier and self.field.text().strip():
            text = self.field.text().strip()
            self.close()
            self.create.emit(text)
            return True
        return super().eventFilter(watched, event)

    def open_at(self, position: QtCore.QPoint) -> None:
        """Show the popup at a place on the screen, e.g. below a selection."""

        screen = (QtGui.QGuiApplication.screenAt(position) or QtGui.QGuiApplication.primaryScreen()).availableGeometry()
        x = max(screen.left(), min(position.x(), screen.right() - self.width()))
        y = position.y()
        if y + self.height() > screen.bottom():
            y = max(screen.top(), position.y() - self.height() - 40)  # above the line
        self.move(x, y)
        self.show()
        self.field.setFocus()


class CodePopup(ChoicePopup):
    """Pick or make a code for the selected passage (SIM-04)."""

    def __init__(self, parent, store: Store, passage: str = "", base_size=None):
        codes, topics = store.codes(), {topic.catid: topic.name for topic in store.topics()}

        def find(text: str) -> list[Entry]:
            words = text.casefold().split()
            return [Entry(c.cid, c.name, c.color, note=topics.get(c.catid, ""), code=True) for c in codes
                    if all(word in c.name.casefold() for word in words)]

        self._passage = passage
        super().__init__(parent, tr("Type a code"), find, tr("New code"), base_size)
        self.resize(320, 300)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QtCore.QEvent.Type.KeyPress and event.matches(QtGui.QKeySequence.StandardKey.Copy) \
                and self._passage and not self.field.hasSelectedText():
            QtGui.QGuiApplication.clipboard().setText(self._passage)
            self.close()
            return True
        return super().eventFilter(watched, event)


class TopicPopup(ChoicePopup):
    """Pick or make a topic. key 0 stands for "no topic"."""

    def __init__(self, parent, store: Store, without: set[int] = frozenset(), base_size=None):
        topics = store.topics()
        names = {topic.catid: topic.name for topic in topics}

        def find(text: str) -> list[Entry]:
            found = [Entry(topic.catid, topic.name, icon_name='category', note=names.get(topic.supercatid, ""))
                     for topic in topics if text.casefold() in topic.name.casefold() and topic.catid not in without]
            return found + ([] if text else [Entry(0, tr("No topic"), icon_name='remove')])

        super().__init__(parent, tr("Topic"), find, tr("New topic"), base_size)
        self.resize(320, 280)


# ---- passages ------------------------------------------------------------------------------

def coding_text(coding: Coding) -> str:
    if coding.kind == 'ctid':
        return " ".join(coding.text.split())
    return tr("Area on page %d") % (coding.page + 1) if coding.page is not None else tr("Area")


class PassageRow(QtWidgets.QWidget):
    """A coded passage in a list: at most three lines, a click shows it in its source."""

    clicked = pyqtSignal()
    remove = pyqtSignal()
    menu_wanted = pyqtSignal(QtCore.QPoint)

    def __init__(self, coding: Coding, color: str, place: str = ""):
        super().__init__()
        self.coding, self._color = coding, color
        self._text = coding_text(coding)
        self._extra = [line for line in (coding.memo.strip(), place) if line]
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAccessibleName(self._text)
        self.setToolTip("\n\n".join([self._text[:800], *self._extra]))
        policy = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def _small(self) -> QtGui.QFont:
        font = QtGui.QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * t.TEXT_STEPS['hint'][0])
        return font

    def _layout(self, width: int) -> tuple[list[str], list[str]]:
        """Lines of the passage, and one line for the note and one for the source."""

        metrics, lines = self.fontMetrics(), []
        layout = QtGui.QTextLayout(self._text, self.font())
        layout.beginLayout()
        while len(lines) < 3:
            row = layout.createLine()
            if not row.isValid():
                break
            row.setLineWidth(width)
            start, length = row.textStart(), row.textLength()
            rest = self._text[start:] if len(lines) == 2 else self._text[start:start + length]
            lines.append(metrics.elidedText(rest, Qt.TextElideMode.ElideRight, width))
        layout.endLayout()
        small = QtGui.QFontMetrics(self._small())
        return lines, [small.elidedText(" ".join(e.split()), Qt.TextElideMode.ElideRight, width) for e in self._extra]

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        lines, extra = self._layout(max(40, width - 2 * t.SPACE_M))
        return (len(lines) * self.fontMetrics().lineSpacing()
                + len(extra) * QtGui.QFontMetrics(self._small()).lineSpacing() + 2 * t.SPACE_XS + 2)

    def sizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(200, self.heightForWidth(self.width() if self.width() > 60 else 240))

    def paintEvent(self, event):
        theme, painter = w.theme_of(self), QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.accent)) if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(theme.hover) if self.underMouse() else Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), t.RADIUS_S, t.RADIUS_S)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(self._color))
        painter.drawRoundedRect(QtCore.QRectF(4, t.SPACE_XS + 2, 3, self.height() - 2 * t.SPACE_XS - 4), 1.5, 1.5)
        lines, extra = self._layout(max(40, self.width() - 2 * t.SPACE_M))
        y = t.SPACE_XS + 1
        for text, font, color in [(x, self.font(), theme.text) for x in lines] \
                + [(x, self._small(), theme.text_muted) for x in extra]:
            painter.setFont(font)
            painter.setPen(QtGui.QColor(color))
            height = QtGui.QFontMetrics(font).lineSpacing()
            painter.drawText(QtCore.QRect(t.SPACE_M + 2, y, self.width(), height), Qt.AlignmentFlag.AlignVCenter, text)
            y += height

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def contextMenuEvent(self, event):
        self.menu_wanted.emit(event.globalPos())

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove.emit()
        else:
            super().keyPressEvent(event)


# ---- messages ------------------------------------------------------------------------------

class Toast(QtWidgets.QWidget):
    """Short message at the bottom of the window, with one thing to do. It goes by itself."""

    def __init__(self, parent: QtWidgets.QWidget):
        super().__init__(parent)
        self._text = w.label("", 'text')
        self._text.setMaximumWidth(560)
        self._action = w.Button("", 'quiet')
        self._action.clicked.connect(self._do)
        self._function = None
        card = w.Card(w.hbox(self._text, self._action, spacing=t.SPACE_M), margin=t.SPACE_M)
        self.setLayout(w.vbox(card))
        self._timer = QtCore.QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.hide)
        parent.installEventFilter(self)
        self.hide()

    def say(self, text: str, action: str = "", function=None, seconds: float = 6) -> None:
        """seconds: 0 leaves the message until the next one."""

        self._text.setText(text)
        self._text.setWordWrap(self._text.fontMetrics().horizontalAdvance(text) > 540)
        self._action.setText(action)
        self._action.setVisible(bool(action))
        self._function = function
        self._timer.stop()
        if seconds:
            self._timer.start(int(seconds * 1000))
        self.show()
        self.raise_()
        self._place()

    @property
    def text(self) -> str:
        return self._text.text() if self.isVisible() else ""

    def _do(self) -> None:
        self.hide()
        if self._function is not None:
            self._function()

    def _place(self) -> None:
        self.adjustSize()
        parent = self.parentWidget()
        self.move((parent.width() - self.width()) // 2, parent.height() - self.height() - t.SPACE_S)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QtCore.QEvent.Type.Resize and self.isVisible():
            self._place()
        return False


class DropCover(QtWidgets.QWidget):
    """Lies over the window while something is dragged in from outside."""

    def __init__(self, parent: QtWidgets.QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def cover(self) -> None:
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()

    def paintEvent(self, event):
        theme, painter = w.theme_of(self), QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        veil = QtGui.QColor(theme.window)
        veil.setAlphaF(0.86)
        painter.fillRect(self.rect(), veil)
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.accent), 2))
        painter.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(12, 12, -12, -12), t.RADIUS_L, t.RADIUS_L)
        font = QtGui.QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * t.TEXT_STEPS['title'][0])
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(theme.accent))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("Drop to add it to your library"))


# ---- layout --------------------------------------------------------------------------------

class Flow(QtWidgets.QLayout):
    """Puts widgets beside each other and starts a new row when there is no room."""

    def __init__(self, spacing: int = t.SPACE_XS):
        super().__init__()
        self._items: list[QtWidgets.QLayoutItem] = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QtCore.QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        return QtCore.QSize(max((min(i.sizeHint().width(), 120) for i in self._items), default=0), 24)

    def _arrange(self, rect: QtCore.QRect, move: bool) -> int:
        x, y, height = rect.x(), rect.y(), 0
        for item in self._items:
            size = item.sizeHint()
            width = min(size.width(), rect.width())
            if x > rect.x() and x + width > rect.right() + 1:
                x, y, height = rect.x(), y + height + self.spacing(), 0
            if move:
                item.setGeometry(QtCore.QRect(x, y, width, size.height()))
            x, height = x + width + self.spacing(), max(height, size.height())
        return y + height - rect.y()
