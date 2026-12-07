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

"""Show a text, a PDF or a picture with its coded passages and let the user select (SIM-04).

TextViewer and PageViewer offer the same: set_codings(), show_coding(), select() and the
signals. A selection is a range of the text or an area of a page."""

from dataclasses import dataclass
from pathlib import Path

import pymupdf
from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from ..pdf_utils import W_LINE, W_POS0, W_POS1, W_X0, W_X1, W_Y0, W_Y1, _build_page_text, _page_words_raw
from .store import Coding

COLUMN = 720  # widest line of a text that reads well
PAGE_WIDTH = 900
PAGE_GAP = 16
SMALLEST_AREA = 8


@dataclass(frozen=True)
class Selection:
    """Text from pos0 to pos1, or an area (x, y, width, height) of a page."""
    pos0: int = 0
    pos1: int = 0
    text: str = ""
    page: int | None = None
    rect: tuple[float, float, float, float] | None = None


def mark_color(color: str, strength: float) -> QtGui.QColor:
    result = QtGui.QColor(color)
    if not result.isValid():
        result = QtGui.QColor(t.CODE_COLORS[0])
    result.setAlphaF(strength)
    return result


class TextViewer(QtWidgets.QTextEdit):
    selected = pyqtSignal(object, QtCore.QPoint)  # Selection and where the popup goes
    coding_clicked = pyqtSignal(object)  # list of Coding
    coding_menu = pyqtSignal(object, QtCore.QPoint)

    def __init__(self):
        super().__init__()
        self.setProperty('kind', 'document')
        self.setReadOnly(True)
        self.setAcceptDrops(False)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                     | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAccessibleName(tr("Text"))
        self._codings: list[tuple[Coding, str]] = []
        self._flash: tuple[int, int] | None = None
        self._pressed: QtCore.QPoint | None = None
        self._later = QtCore.QTimer(self, singleShot=True, interval=350)  # a third click selects the paragraph
        self._later.timeout.connect(self._offer)

    def load(self, text: str) -> None:
        self._codings = []
        self.setPlainText(text)
        cursor = QtGui.QTextCursor(self.document())
        cursor.select(QtGui.QTextCursor.SelectionType.Document)
        block = QtGui.QTextBlockFormat()
        block.setLineHeight(140, QtGui.QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        cursor.mergeBlockFormat(block)
        self.moveCursor(QtGui.QTextCursor.MoveOperation.Start)
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """The text stands in a column below the title; its lines do not get longer than readable."""

        left = t.SPACE_XL - round(self.document().documentMargin())
        right = max(t.SPACE_M, self.width() - left - COLUMN)
        if self.viewportMargins().right() != right:
            self.setViewportMargins(left, 0, right, 0)

    # ---- codings ---------------------------------------------------------------------------

    def set_codings(self, codings: list[tuple[Coding, str]]) -> None:
        """Args:
            codings: passages with the colour of their code
        """

        self._codings = [(c, color) for c, color in codings if c.kind == 'ctid']
        self._paint()

    def _paint(self) -> None:
        theme, marks = w.theme_of(self), []
        last = self.document().characterCount() - 1
        places = [(c.pos0, c.pos1, mark_color(color, 0.32 if theme.dark else 0.42)) for c, color in self._codings]
        if self._flash:
            places.append((*self._flash, mark_color(theme.accent, 0.35)))
        for pos0, pos1, color in places:
            mark = QtWidgets.QTextEdit.ExtraSelection()
            mark.cursor = QtGui.QTextCursor(self.document())
            mark.cursor.setPosition(min(pos0, last))
            mark.cursor.setPosition(min(pos1, last), QtGui.QTextCursor.MoveMode.KeepAnchor)
            mark.format.setBackground(color)
            marks.append(mark)
        self.setExtraSelections(marks)

    def codings_at(self, point: QtCore.QPoint) -> list[Coding]:
        cursor = self.cursorForPosition(point)
        place = self.cursorRect(cursor)
        if not place.adjusted(-40, -4, 40, 8).contains(point):  # behind the end of a line
            return []
        return [c for c, _ in self._codings if c.pos0 <= cursor.position() <= c.pos1]

    def show_coding(self, coding: Coding) -> None:
        self._go_to(coding.pos0, coding.pos1)

    def _go_to(self, pos0: int, pos1: int) -> None:
        cursor = self.textCursor()
        cursor.setPosition(min(pos0, self.document().characterCount() - 1))
        self.setTextCursor(cursor)
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() + self.cursorRect().top() - self.viewport().height() // 3)
        self._flash = (pos0, pos1)
        self._paint()
        QtCore.QTimer.singleShot(1200, self._end_flash)

    def _end_flash(self) -> None:
        self._flash = None
        self._paint()

    def select(self, pos0: int, pos1: int) -> None:
        """Select without offering codes, for a place that was searched."""

        self._go_to(pos0, pos1)
        cursor = self.textCursor()
        cursor.setPosition(pos0)
        cursor.setPosition(pos1, QtGui.QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)

    def clear_selection(self) -> None:
        cursor = self.textCursor()
        cursor.clearSelection()
        self.setTextCursor(cursor)

    # ---- selecting ---------------------------------------------------------------------------

    def selection(self) -> Selection | None:
        """The selected passage without the spaces around it."""

        cursor = self.textCursor()
        pos0, text = cursor.selectionStart(), cursor.selectedText().replace(' ', "\n").replace(' ', "\n")
        pos0 += len(text) - len(text.lstrip())
        text = text.strip()
        if not text:
            return None
        return Selection(pos0, pos0 + len(text.encode('utf-16-le')) // 2, text)

    def _offer(self) -> None:
        found = self.selection()
        if found is not None and self.isVisible():
            cursor = self.textCursor()
            cursor.setPosition(cursor.selectionEnd())
            place = self.cursorRect(cursor).bottomLeft() + QtCore.QPoint(-40, 8)
            place.setY(max(0, min(place.y(), self.viewport().height())))
            self.selected.emit(found, self.viewport().mapToGlobal(place))

    def mousePressEvent(self, event):
        self._later.stop()
        self._pressed = event.position().toPoint() if event.button() == Qt.MouseButton.LeftButton else None
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        self._pressed = None
        super().mouseDoubleClickEvent(event)
        self._later.start()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.textCursor().hasSelection():
            if self._pressed is not None and (event.position().toPoint() - self._pressed).manhattanLength() > 3:
                self._offer()
            else:
                self._later.start()  # two or three clicks
        elif found := self.codings_at(event.position().toPoint()):
            self.coding_clicked.emit(found)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.textCursor().hasSelection():
            self._offer()
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        found = self.codings_at(self.viewport().mapFrom(self, event.pos()) if event.reason() != event.Reason.Mouse
                                else self.viewport().mapFromGlobal(event.globalPos()))
        if found:
            self.coding_menu.emit(found, event.globalPos())

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            event.ignore()  # QTextEdit would change the font size, the settings do that
        else:
            super().wheelEvent(event)


# ---- pages ---------------------------------------------------------------------------------

class PdfDocument:
    """Pages of a PDF with the place of every word in the stored text."""

    def __init__(self, path: Path, text: str):
        self._document = pymupdf.open(path)
        self._text = text
        self.sizes = [(page.rect.width, page.rect.height) for page in self._document]
        self._join = True
        self._words: list[list[tuple]] = []
        self._ends: list[int] = []  # position behind each page
        self.has_text = bool(text.strip()) and self._fits()

    def _fits(self) -> bool:
        """QualCoder has stored PDFs in two ways: with joined lines, or line by line."""

        for self._join in (True, False):
            offset, matches = 0, 0
            for page in self._document:
                built, words, offset = _build_page_text(*_page_words_raw(page), offset, self._join)
                if built != self._text[offset - len(built):offset]:
                    break
                matches += len(words)
                if matches > 400:  # enough to tell both ways apart
                    return True
            else:
                return True
        return False

    def words(self, page: int) -> list[tuple]:
        if not self.has_text:
            return []
        while len(self._words) <= page:
            offset = self._ends[-1] if self._ends else 0
            _, words, end = _build_page_text(*_page_words_raw(self._document[len(self._words)]), offset, self._join)
            self._words.append(words)
            self._ends.append(end)
        return self._words[page]

    def page_of(self, position: int) -> int:
        for page in range(len(self.sizes)):
            self.words(page)
            if not self.has_text or position < self._ends[page]:
                return page
        return len(self.sizes) - 1

    def picture(self, page: int, scale: float) -> QtGui.QImage:
        pixels = self._document[page].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False, annots=True)
        return QtGui.QImage(pixels.samples, pixels.width, pixels.height, pixels.stride,
                            QtGui.QImage.Format.Format_RGB888).copy()

    def close(self) -> None:
        self._document.close()


class ImageDocument:
    """A picture as a document with one page."""

    has_text = False

    def __init__(self, path: Path):
        self._image = QtGui.QImage(str(path))
        if self._image.isNull():
            raise OSError(tr("The picture cannot be read."))
        self.sizes = [(self._image.width(), self._image.height())]

    def words(self, page: int) -> list[tuple]:
        return []

    def page_of(self, position: int) -> int:
        return 0

    def picture(self, page: int, scale: float) -> QtGui.QImage:
        size = self._image.size() * min(1.0, scale)
        return self._image.scaled(size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)

    def close(self) -> None:
        pass


class PageViewer(QtWidgets.QAbstractScrollArea):
    """Pages below each other. Dragging over words selects text, dragging elsewhere an area."""

    selected = pyqtSignal(object, QtCore.QPoint)
    coding_clicked = pyqtSignal(object)
    coding_menu = pyqtSignal(object, QtCore.QPoint)

    def __init__(self):
        super().__init__()
        self.document: PdfDocument | ImageDocument | None = None
        self._text = ""
        self._is_pdf = False
        self._codings: list[tuple[Coding, str]] = []
        self._pictures: dict[int, tuple[float, QtGui.QImage]] = {}
        self._known_lines: dict[tuple[int, int, int], list[QtCore.QRectF]] = {}
        self._zoom = 1.0
        self._start: tuple[int, QtCore.QPointF] | None = None
        self._from_word: tuple | None = None
        self._moved = False
        self._range: tuple[int, int] | None = None
        self._area: tuple[int, QtCore.QRectF] | None = None
        self._flash: Coding | None = None
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(tr("Pages"))
        self.viewport().setMouseTracking(True)
        self.viewport().setAutoFillBackground(False)
        self.verticalScrollBar().setSingleStep(40)

    # ---- content ---------------------------------------------------------------------------

    def load(self, path: Path, text: str, is_pdf: bool) -> None:
        """Raises an error when the file cannot be read."""

        self.clear()
        self.document = PdfDocument(path, text) if is_pdf else ImageDocument(path)
        self._text, self._is_pdf = text, is_pdf
        self._zoom = 1.0
        self._measure()
        self.verticalScrollBar().setValue(0)

    def clear(self) -> None:
        if self.document is not None:
            self.document.close()
        self.document = None
        self._codings, self._pictures, self._known_lines = [], {}, {}
        self._range = self._area = self._start = self._flash = None

    def _scale(self) -> float:
        width, height = max((s[0] for s in self.document.sizes), default=1), self.document.sizes[0][1]
        room = max(200, self.viewport().width() - 2 * t.SPACE_M)
        if self._is_pdf:
            return min(room, PAGE_WIDTH) / width * self._zoom
        return min(1.0, room / width, max(200, self.viewport().height() - 2 * PAGE_GAP) / height) * self._zoom

    def _measure(self) -> None:
        if self.document is None:
            return
        scale = self._scale()
        self._tops, y = [], PAGE_GAP
        for _, height in self.document.sizes:
            self._tops.append(y)
            y += height * scale + PAGE_GAP
        widest = max(width for width, _ in self.document.sizes) * scale + 2 * t.SPACE_M
        view = self.viewport()
        self.verticalScrollBar().setRange(0, max(0, round(y - view.height())))
        self.verticalScrollBar().setPageStep(view.height())
        self.horizontalScrollBar().setRange(0, max(0, round(widest - view.width())))
        self.horizontalScrollBar().setPageStep(view.width())
        view.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.document is None or event.size().width() == event.oldSize().width() and self._is_pdf:
            self._measure()
            return
        bar = self.verticalScrollBar()
        share = bar.value() / max(1, bar.maximum())
        self._measure()
        bar.setValue(round(share * bar.maximum()))

    def _origin(self, page: int) -> QtCore.QPointF:
        """Top left of a page in the viewport."""

        width = self.document.sizes[page][0] * self._scale()
        room = max(self.viewport().width(), width + 2 * t.SPACE_M)
        return QtCore.QPointF((room - width) / 2 - self.horizontalScrollBar().value(),
                              self._tops[page] - self.verticalScrollBar().value())

    def _place(self, point: QtCore.QPointF) -> tuple[int, QtCore.QPointF]:
        """Page below a point of the viewport, and the place on it."""

        y = point.y() + self.verticalScrollBar().value()
        page = max((i for i, top in enumerate(self._tops) if top - PAGE_GAP / 2 <= y), default=0)
        return page, (point - self._origin(page)) / self._scale()

    def _visible(self) -> list[int]:
        low = self.verticalScrollBar().value()
        high, scale = low + self.viewport().height(), self._scale()
        return [i for i, top in enumerate(self._tops) if top < high and top + self.document.sizes[i][1] * scale > low]

    # ---- painting ----------------------------------------------------------------------------

    def set_codings(self, codings: list[tuple[Coding, str]]) -> None:
        self._codings = codings
        self.viewport().update()

    def _lines(self, page: int, pos0: int, pos1: int) -> list[QtCore.QRectF]:
        """One rectangle for each line of a passage."""

        if (page, pos0, pos1) in self._known_lines:  # painting asks for all of them again and again
            return self._known_lines[page, pos0, pos1]
        lines: dict[int, QtCore.QRectF] = {}
        for word in self.document.words(page):
            if word[W_POS1] > pos0 and word[W_POS0] < pos1:
                rect = QtCore.QRectF(QtCore.QPointF(word[W_X0], word[W_Y0]), QtCore.QPointF(word[W_X1], word[W_Y1]))
                lines[word[W_LINE]] = lines.get(word[W_LINE], rect).united(rect)
        if len(self._known_lines) > 20000:
            self._known_lines.clear()
        self._known_lines[page, pos0, pos1] = list(lines.values())
        return self._known_lines[page, pos0, pos1]

    def _rects(self, coding: Coding, page: int) -> list[QtCore.QRectF]:
        if coding.kind == 'imid':
            return [QtCore.QRectF(*coding.rect)] if (coding.page or 0) == page else []
        return self._lines(page, coding.pos0, coding.pos1)

    def _picture(self, page: int) -> QtGui.QImage:
        wanted = self._scale() * self.devicePixelRatioF()
        found = self._pictures.get(page)
        if found is None or abs(found[0] - wanted) > 0.01:
            if len(self._pictures) > 12:
                del self._pictures[max(self._pictures, key=lambda p: abs(p - page))]
            found = self._pictures[page] = (wanted, self.document.picture(page, wanted))
        return found[1]

    def paintEvent(self, event):
        theme, painter = w.theme_of(self), QtGui.QPainter(self.viewport())
        painter.fillRect(self.viewport().rect(), QtGui.QColor(theme.window))
        if self.document is None:
            return
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        scale = self._scale()
        for page in self._visible():
            width, height = self.document.sizes[page]
            painter.save()
            painter.translate(self._origin(page))
            frame = QtCore.QRectF(0, 0, width * scale, height * scale)
            painter.drawImage(frame, self._picture(page))
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.border), 1))
            painter.drawRect(frame)
            painter.scale(scale, scale)
            # Multiply keeps the print black under the colour, like a marker on paper.
            painter.setCompositionMode(painter.CompositionMode.CompositionMode_Multiply)
            for coding, color in self._codings:
                self._mark(painter, coding.kind, self._rects(coding, page), mark_color(color, 0.5), scale)
            blue = mark_color(t.LIGHT.accent, 0.3)
            if self._flash is not None:
                self._mark(painter, self._flash.kind, self._rects(self._flash, page), blue, scale)
            if self._range is not None:
                self._mark(painter, 'ctid', self._lines(page, *self._range), blue, scale)
            if self._area is not None and self._area[0] == page:
                self._mark(painter, 'imid', [self._area[1]], blue, scale)
            painter.restore()

    @staticmethod
    def _mark(painter, kind: str, rects: list[QtCore.QRectF], color: QtGui.QColor, scale: float) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        if kind == 'imid':
            edge = QtGui.QColor(color)
            edge.setAlphaF(1)
            painter.setPen(QtGui.QPen(edge, 2 / scale))
            color = QtGui.QColor(color)
            color.setAlphaF(0.18)
        painter.setBrush(color)
        for rect in rects:
            painter.drawRect(rect)

    # ---- moving about --------------------------------------------------------------------------

    def show_coding(self, coding: Coding) -> None:
        page = (coding.page or 0) if coding.kind == 'imid' else self.document.page_of(coding.pos0)
        rects = self._rects(coding, page)
        self._scroll_to(page, rects[0].top() if rects else 0)
        self._flash = coding
        self.viewport().update()
        QtCore.QTimer.singleShot(1200, self._end_flash)

    def _scroll_to(self, page: int, y: float) -> None:
        self.verticalScrollBar().setValue(round(self._tops[page] + y * self._scale() - self.viewport().height() / 3))

    def _end_flash(self) -> None:
        self._flash = None
        self.viewport().update()

    def select(self, pos0: int, pos1: int) -> None:
        if self.document is None or not self.document.has_text:
            return
        page = self.document.page_of(pos0)
        rects = self._lines(page, pos0, pos1)
        self._scroll_to(page, rects[0].top() if rects else 0)
        self._range, self._area = (pos0, pos1), None
        self.viewport().update()

    def clear_selection(self) -> None:
        self._range = self._area = None
        self.viewport().update()

    def zoom(self, factor: float) -> None:
        if self.document is None:
            return
        bar = self.verticalScrollBar()
        share = (bar.value() + self.viewport().height() / 2) / max(1, bar.maximum() + self.viewport().height())
        self._zoom = max(0.5, min(5.0, self._zoom * factor))
        self._measure()
        bar.setValue(round(share * (bar.maximum() + self.viewport().height()) - self.viewport().height() / 2))

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(1.0015 ** event.angleDelta().y())
            event.accept()
        else:
            super().wheelEvent(event)

    def viewportEvent(self, event) -> bool:
        if event.type() == QtCore.QEvent.Type.NativeGesture \
                and event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            self.zoom(1 + event.value())
            return True
        return super().viewportEvent(event)

    def keyPressEvent(self, event):
        bar = self.verticalScrollBar()
        step = {Qt.Key.Key_Space: bar.pageStep() * 0.9, Qt.Key.Key_PageDown: bar.pageStep() * 0.9,
                Qt.Key.Key_PageUp: -bar.pageStep() * 0.9, Qt.Key.Key_Down: bar.singleStep(),
                Qt.Key.Key_Up: -bar.singleStep(), Qt.Key.Key_Home: -bar.maximum(),
                Qt.Key.Key_End: bar.maximum()}.get(event.key())
        if step is not None:
            bar.setValue(round(bar.value() + step))
        elif event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom(1.2)
        elif event.key() == Qt.Key.Key_Minus:
            self.zoom(1 / 1.2)
        elif event.key() == Qt.Key.Key_0:
            self.zoom(1 / self._zoom)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self._range:
            self._offer(self.viewport().rect().center())
        elif event.matches(QtGui.QKeySequence.StandardKey.Copy) and self._range:
            QtGui.QGuiApplication.clipboard().setText(self._text[slice(*self._range)])
        else:
            super().keyPressEvent(event)

    # ---- selecting ---------------------------------------------------------------------------

    def _word_near(self, page: int, place: QtCore.QPointF, reach: float | None = None) -> tuple | None:
        """The word at a place, otherwise the nearest one; with reach only when it is that near."""

        best, distance = None, float("inf")
        for word in self.document.words(page):
            dx = max(word[W_X0] - place.x(), 0, place.x() - word[W_X1])
            dy = max(word[W_Y0] - place.y(), 0, place.y() - word[W_Y1])
            if dx + 4 * dy < distance:  # words of the same line are nearer
                best, distance = word, dx + 4 * dy
        return best if reach is None or distance <= reach else None

    def codings_at(self, point: QtCore.QPointF) -> list[Coding]:
        if self.document is None:
            return []
        page, place = self._place(point)
        return [c for c, _ in self._codings if any(r.adjusted(-1, -1, 1, 1).contains(place)
                                                   for r in self._rects(c, page))]

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.document is None:
            return
        self._start, self._moved = self._place(event.position()), False
        self._from_word = self._word_near(*self._start, reach=14)
        self.clear_selection()

    def mouseMoveEvent(self, event):
        if self.document is None:
            return
        page, place = self._place(event.position())
        if self._start is None:
            over_text = self._word_near(page, place, reach=14) is not None
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor if over_text else Qt.CursorShape.CrossCursor)
            return
        self._moved = self._moved or (place - self._start[1]).manhattanLength() * self._scale() > 4
        if not self._moved:
            return
        if self._from_word is not None:
            word = self._word_near(page, place)
            if word is not None:
                self._range = (min(self._from_word[W_POS0], word[W_POS0]), max(self._from_word[W_POS1], word[W_POS1]))
        else:
            width, height = self.document.sizes[self._start[0]]
            if page != self._start[0]:  # the area ends with its page
                place = QtCore.QPointF(place.x(), height if page > self._start[0] else 0)
            frame = QtCore.QRectF(0, 0, width, height)
            self._area = (self._start[0], QtCore.QRectF(self._start[1], place).normalized() & frame)
        edge = event.position().y()
        if edge < 0 or edge > self.viewport().height():
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + (30 if edge > 0 else -30))
        self.viewport().update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self._start is None:
            return
        self._start = None
        if self._area is not None and min(self._area[1].width(), self._area[1].height()) * self._scale() < SMALLEST_AREA:
            self._area = None
        if self._range is not None or self._area is not None:
            self._offer(event.position().toPoint() + QtCore.QPoint(-40, 18))
        elif not self._moved and (found := self.codings_at(event.position())):
            self.coding_clicked.emit(found)
        self.viewport().update()

    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.document is None:
            return
        word = self._word_near(*self._place(event.position()), reach=4)
        if word is not None:
            self._range = (word[W_POS0], word[W_POS1])
            self.viewport().update()
            self._offer(event.position().toPoint() + QtCore.QPoint(-40, 18))

    def _offer(self, point: QtCore.QPoint) -> None:
        if self._range is not None:
            found = Selection(*self._range, self._text[slice(*self._range)])
        else:
            page, rect = self._area
            found = Selection(page=page if self._is_pdf else None, rect=rect.getRect())
        self.selected.emit(found, self.viewport().mapToGlobal(point))

    def contextMenuEvent(self, event):
        found = self.codings_at(QtCore.QPointF(self.viewport().mapFromGlobal(event.globalPos())))
        if found:
            self.coding_menu.emit(found, event.globalPos())
