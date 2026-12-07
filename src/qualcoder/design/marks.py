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

"""Evidence marks in texts (UI-03): a dashed line under the passage in the colour of the
relation type. Codes are filled or underlined with a solid line, so both stay apart.

The marks lie on a transparent layer above the text. The text itself and its formats are not
changed, so upstream's code highlighting and the marks never overwrite each other.
"""

from dataclasses import dataclass

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt

from . import tokens as t
from .widgets import dashed_pen, theme_of


@dataclass(frozen=True)
class Mark:
    pos0: int
    pos1: int
    color: str | None
    key: object = None  # e.g. the relid


class EvidenceLayer(QtWidgets.QWidget):
    """Draws marks over a QTextEdit or QPlainTextEdit."""

    def __init__(self, text_edit: QtWidgets.QTextEdit | QtWidgets.QPlainTextEdit):
        super().__init__(text_edit)
        self._edit = text_edit
        self._marks: list[tuple[Mark, int]] = []
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        text_edit.viewport().installEventFilter(self)
        for signal in (text_edit.verticalScrollBar().valueChanged, text_edit.horizontalScrollBar().valueChanged,
                       text_edit.textChanged):
            signal.connect(self.update)
        self._fit()
        self.raise_()
        self.show()

    def set_marks(self, marks: list[Mark]) -> None:
        """Overlapping marks get their own line below each other."""

        self._marks = []
        ends: list[int] = []
        for mark in sorted(marks, key=lambda m: (m.pos0, -m.pos1)):
            level = next((i for i, end in enumerate(ends) if end <= mark.pos0), len(ends))
            if level == len(ends):
                ends.append(0)
            ends[level] = mark.pos1
            self._marks.append((mark, level))
        self.update()

    def marks_at(self, position: int) -> list[Mark]:
        """Marks at a text position, e.g. for the tooltip."""

        return [m for m, _ in self._marks if m.pos0 <= position < m.pos1]

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QtCore.QEvent.Type.Resize, QtCore.QEvent.Type.Move, QtCore.QEvent.Type.Show):
            self._fit()
        return False

    def _fit(self) -> None:
        self.setGeometry(self._edit.viewport().geometry())

    def segments(self, mark: Mark) -> list[tuple[float, float, float]]:
        """x0, x1 and y of the lines under a passage, in coordinates of the layer."""

        document = self._edit.document()
        result = []
        block = document.findBlock(mark.pos0)
        while block.isValid() and block.position() < mark.pos1:
            origin = self._block_origin(block)
            layout = block.layout()
            for i in range(layout.lineCount()):
                text_line = layout.lineAt(i)
                start = max(mark.pos0 - block.position(), text_line.textStart())
                end = min(mark.pos1 - block.position(), text_line.textStart() + text_line.textLength())
                text = block.text()
                while end > start and text[end - 1].isspace():
                    end -= 1  # no line under the space where the text wraps
                if start < end:
                    x0, x1 = text_line.cursorToX(start)[0], text_line.cursorToX(end)[0]
                    y = origin.y() + text_line.y() + text_line.ascent() + text_line.descent()
                    result.append((origin.x() + x0, origin.x() + x1, y))
            block = block.next()
        return result

    def _block_origin(self, block: QtGui.QTextBlock) -> QtCore.QPointF:
        """Top left of a paragraph in coordinates of the layer. QPlainTextEdit scrolls by lines, not pixels."""

        if isinstance(self._edit, QtWidgets.QPlainTextEdit):
            return self._edit.blockBoundingGeometry(block).translated(self._edit.contentOffset()).topLeft()
        origin = self._edit.document().documentLayout().blockBoundingRect(block).topLeft()
        return origin - QtCore.QPointF(self._edit.horizontalScrollBar().value(),
                                       self._edit.verticalScrollBar().value())

    def _visible_range(self) -> tuple[int, int]:
        """Text positions on the screen; only marks there are worth their geometry."""

        first = self._edit.cursorForPosition(QtCore.QPoint(0, 0)).block().position()
        last = self._edit.cursorForPosition(QtCore.QPoint(self.width(), self.height())).block()
        return first, last.position() + last.length()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        theme = theme_of(self)
        first, last = self._visible_range()
        for mark, level in self._marks:
            if mark.pos1 <= first or mark.pos0 >= last:
                continue
            painter.setPen(dashed_pen(mark.color, theme))
            for x0, x1, y in self.segments(mark):
                y += level * (t.MARK_WIDTH + 2) + t.MARK_WIDTH / 2
                if -10 <= y <= self.height() + 10:
                    painter.drawLine(QtCore.QPointF(x0, y), QtCore.QPointF(x1, y))
