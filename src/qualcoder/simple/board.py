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

"""Group codes (SIM-06): all codes on one surface. A code dropped on another one makes a topic."""

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from .details import Details, node_menu
from .parts import Flow, LineDialog, clear
from .store import Code, Topic

NODES_MIME = 'application/x-qualcoder-simple-nodes'
CARD_WIDTH = 250
SCROLL_EDGE, SCROLL_STEP = 40, 14
CHIP_WIDTH = 300  # of a code outside the topics


def dragged_nodes(event: QtGui.QDropEvent) -> list[tuple[str, int]]:
    data = bytes(event.mimeData().data(NODES_MIME)).decode()
    return [(kind, int(id_)) for kind, _, id_ in (part.partition(":") for part in data.split()) if id_]


def start_drag(widget: QtWidgets.QWidget, nodes: list[tuple[str, int]], picture: QtGui.QPixmap) -> None:
    drag = QtGui.QDrag(widget)
    mime = QtCore.QMimeData()
    mime.setData(NODES_MIME, " ".join(f"{kind}:{id_}" for kind, id_ in nodes).encode())
    drag.setMimeData(mime)
    drag.setPixmap(picture)
    drag.setHotSpot(QtCore.QPoint(20, 12))
    drag.exec(Qt.DropAction.MoveAction)


class Target:
    """Mixin for widgets that take codes and topics."""

    active = False

    def takes(self, nodes: list[tuple[str, int]]) -> bool:
        return True

    def take(self, nodes: list[tuple[str, int]]) -> None:
        raise NotImplementedError

    def _show_active(self, active: bool) -> None:
        self.active = active
        self.update()

    def dragEnterEvent(self, event):
        nodes = dragged_nodes(event)
        if nodes and self.takes(nodes):
            self._show_active(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        """Scroll when the mouse comes near the upper or lower edge."""

        event.accept()
        area = self.parentWidget()
        while area is not None and not isinstance(area, QtWidgets.QScrollArea):
            area = area.parentWidget()
        if area is not None:
            y = self.mapTo(area, event.position().toPoint()).y()
            step = -SCROLL_STEP if y < SCROLL_EDGE else SCROLL_STEP if y > area.height() - SCROLL_EDGE else 0
            if step:
                area.verticalScrollBar().setValue(area.verticalScrollBar().value() + step)

    def dragLeaveEvent(self, event):
        self._show_active(False)

    def dropEvent(self, event):
        self._show_active(False)
        nodes = dragged_nodes(event)
        event.acceptProposedAction()
        # Only after the drag has ended: the drop removes the widget the drag started from.
        QtCore.QTimer.singleShot(0, lambda: self.take(nodes))


class CodeChip(Target, QtWidgets.QWidget):
    """A code on the board. Click shows it, Ctrl or Shift and click picks several."""

    def __init__(self, board: "Board", code: Code, widest: int, depth: int = 0):
        super().__init__()
        self.board, self.code, self._widest, self._depth = board, code, widest, depth
        self._pressed: QtCore.QPointF | None = None
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(code.name)
        self.setToolTip(code.name + (f"\n\n{code.memo}" if code.memo.strip() else ""))

    @property
    def node(self) -> tuple[str, int]:
        return 'code', self.code.cid

    def _name(self) -> str:
        """The name in at most two lines."""

        metrics = self.fontMetrics()
        room = self._widest - 46 - self._depth * 16 - metrics.horizontalAdvance(f" {self.code.codings}")
        return w.fold(self.code.name, metrics, room)

    def sizeHint(self) -> QtCore.QSize:
        metrics, lines = self.fontMetrics(), self._name().split("\n")
        width = max(metrics.horizontalAdvance(line) for line in lines) \
            + metrics.horizontalAdvance(f" {self.code.codings}")
        return QtCore.QSize(width + 45 + self._depth * 16, len(lines) * metrics.height() + 12)

    def paintEvent(self, event):
        theme, painter = w.theme_of(self), QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        chosen = self.node in self.board.picked
        rect = QtCore.QRectF(self.rect()).adjusted(self._depth * 16 + 0.5, 0.5, -0.5, -0.5)
        line = theme.accent if self.active or chosen or self.hasFocus() else theme.border
        painter.setPen(QtGui.QPen(QtGui.QColor(line), 2 if self.active else 1))
        painter.setBrush(QtGui.QColor(theme.selected if chosen or self.active else theme.hover if self.underMouse()
                                      else theme.surface))
        painter.drawRoundedRect(rect, t.RADIUS_S, t.RADIUS_S)
        w.draw_dot(painter, QtCore.QRectF(rect.left() + 8, rect.center().y() - 5, 11, 11), self.code.color, theme, False)
        count = str(self.code.codings)
        text = rect.adjusted(25, 0, -8, 0)
        painter.setPen(QtGui.QColor(theme.text))
        painter.drawText(text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._name())
        painter.setPen(QtGui.QColor(theme.text_muted))
        painter.drawText(text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, count)

    def takes(self, nodes) -> bool:
        return all(kind == 'code' for kind, _ in nodes) and self.node not in nodes

    def take(self, nodes) -> None:
        self.board.drop_on_code(self.code, [cid for _, cid in nodes])

    def mousePressEvent(self, event):
        self._pressed = event.position() if event.button() == Qt.MouseButton.LeftButton else None

    def mouseMoveEvent(self, event):
        if self._pressed is None or (event.position() - self._pressed).manhattanLength() \
                < QtWidgets.QApplication.startDragDistance():
            return
        self._pressed = None
        nodes = list(self.board.picked) if self.node in self.board.picked else [self.node]
        start_drag(self, nodes, self.grab())

    def mouseReleaseEvent(self, event):
        if self._pressed is not None:
            self._pressed = None
            several = event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            self.board.pick(self.node, bool(several))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.board.pick(self.node, bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.board.window_.delete_node(self.node)
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        node_menu(self.board.window_, self.node, self.board).popup(event.globalPos())


class TopicCard(Target, QtWidgets.QWidget):
    """A topic with its codes and the topics in it."""

    def __init__(self, board: "Board", topic: Topic, inner: bool):
        super().__init__()
        self.board, self.topic, self._inner = board, topic, inner
        self._pressed: QtCore.QPointF | None = None
        self.setAcceptDrops(True)
        self.title = w.ElidedLabel(topic.name, 'heading')
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.body = w.vbox(spacing=t.SPACE_XS)
        self.setLayout(w.vbox(self.title, self.body, margin=t.SPACE_M, spacing=t.SPACE_S))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(topic.name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.title.setToolTip(topic.name + (f"\n\n{topic.memo}" if topic.memo.strip() else ""))

    @property
    def node(self) -> tuple[str, int]:
        return 'category', self.topic.catid

    def paintEvent(self, event):
        theme, painter = w.theme_of(self), QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        chosen = self.node in self.board.picked
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.accent), 2 if self.active else 1)
                       if self.active or chosen or self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(theme.selected if self.active else theme.window if self._inner
                                      else theme.surface_alt))
        painter.drawRoundedRect(QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1), t.RADIUS_L, t.RADIUS_L)

    def takes(self, nodes) -> bool:
        return self.node not in nodes

    def take(self, nodes) -> None:
        self.board.drop_on_topic(self.topic.catid, nodes)

    mousePressEvent = CodeChip.mousePressEvent
    mouseMoveEvent = CodeChip.mouseMoveEvent
    mouseReleaseEvent = CodeChip.mouseReleaseEvent
    keyPressEvent = CodeChip.keyPressEvent
    contextMenuEvent = CodeChip.contextMenuEvent


class _Surface(Target, QtWidgets.QWidget):
    """Shows codes beside each other or topics in columns. Dropping here takes out of a topic."""

    def __init__(self, board: "Board"):
        super().__init__()
        self.board = board
        self.setAcceptDrops(True)
        self.cards: list[TopicCard] = []
        self.loose = QtWidgets.QWidget(self)
        self.loose.setProperty('kind', 'plain')
        self.flow = Flow(t.SPACE_S)
        self.loose.setLayout(self.flow)

    def take(self, nodes) -> None:
        inside = [node for node in nodes if self.board.parent_of(node) is not None]
        if inside:
            self.board.drop_on_topic(None, inside)

    def _show_active(self, active: bool) -> None:
        pass  # the whole surface would light up with every drag

    def mousePressEvent(self, event):
        self.board.pick(None)

    def arrange(self) -> None:
        """Each card goes into the column that is shortest so far."""

        width, gap = self.width(), t.SPACE_M
        top = 0
        if self.flow.count():
            top = self.flow.heightForWidth(width)
            self.loose.setGeometry(0, 0, width, top)
            top += t.SPACE_L
        self.loose.setVisible(self.flow.count() > 0)
        columns = max(1, (width + gap) // (CARD_WIDTH + gap))
        ends = [top] * columns
        for card in self.cards:
            column = ends.index(min(ends))
            height = card.sizeHint().height()
            card.setGeometry(column * (CARD_WIDTH + gap), ends[column], min(CARD_WIDTH, width), height)
            card.show()
            ends[column] += height + gap
        self.setMinimumHeight(max(ends) + t.SPACE_XL)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()


class Board(QtWidgets.QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.picked: dict[tuple[str, int], None] = {}  # keeps the order
        self.codes: list[Code] = []
        self.topics: list[Topic] = []
        self.search = w.SearchField(tr("Search codes"))
        self.search.setMaximumWidth(220)
        self.search.textChanged.connect(lambda: self.refresh())
        self.together = w.Button("", 'primary')
        self.together.clicked.connect(self.group_picked)
        self.new_topic = w.Button(tr("New topic"), 'secondary', 'add')
        self.new_topic.clicked.connect(lambda: self.make_topic([]))
        self.hint = w.label("", 'hint', wrap=True)
        self.loose, self.grouped = _Surface(self), _Surface(self)  # codes without a topic, topics
        self.areas = [w.scroll(self.loose), w.scroll(self.grouped)]
        both = w.hbox(*self.areas, spacing=t.SPACE_L)
        for n in range(2):
            both.setStretch(n, 1)
        self.details = Details(window)
        self.details.closed.connect(lambda: self.pick(None))
        head = w.hbox(w.label(tr("Topics"), 'title'), None, self.together, self.new_topic, self.search)
        middle = w.vbox(head, self.hint, both, spacing=t.SPACE_M)
        middle.setContentsMargins(t.SPACE_XL, t.SPACE_L, t.SPACE_L, 0)
        middle.setStretch(2, 1)
        self.setLayout(w.hbox(w.holder(middle), self.details, spacing=0))

    # ---- content ---------------------------------------------------------------------------

    def parent_of(self, node: tuple[str, int]) -> int | None:
        """Topic (or code) that a code or topic lies in."""

        kind, id_ = node
        if kind == 'code':
            return next((c.catid or c.supercid for c in self.codes if c.cid == id_), None)
        return next((topic.supercatid for topic in self.topics if topic.catid == id_), None)

    def refresh(self) -> None:
        store = self.window_.store
        self.codes = sorted(store.codes(), key=lambda c: c.name.casefold())
        self.topics = store.topics()
        known = {('code', c.cid) for c in self.codes} | {('category', x.catid) for x in self.topics}
        self.picked = {node: None for node in self.picked if node in known}
        wanted = self.search.text().strip().casefold()
        positions = [area.verticalScrollBar().value() for area in self.areas]
        clear(self.loose.flow)
        for card in self.grouped.cards:
            card.hide()
            card.deleteLater()
        below: dict[int | None, list[Code]] = {}
        for code in self.codes:
            below.setdefault(code.supercid, []).append(code)

        def chips(codes: list[Code], widest: int, depth: int = 0) -> list[CodeChip]:
            result = []
            for code in codes:
                if wanted in code.name.casefold():
                    result.append(CodeChip(self, code, widest, depth))
                result += chips(below.get(code.cid, []), widest, depth + 1)
            return result

        def card(topic: Topic, level: int = 0) -> TopicCard | None:
            result = TopicCard(self, topic, level > 0)
            inside = [card(x, level + 1) for x in self.topics if x.supercatid == topic.catid]
            parts = chips([c for c in below.get(None, []) if c.catid == topic.catid],
                          CARD_WIDTH - 2 * t.SPACE_M * (level + 1)) + [x for x in inside if x]
            if wanted and not parts and wanted not in topic.name.casefold():
                result.deleteLater()
                return None
            for part in parts:
                result.body.addWidget(part)
            if not parts:
                result.body.addWidget(w.label(tr("Drag codes here"), 'hint'))
            return result

        for chip in chips([c for c in below.get(None, []) if c.catid is None], CHIP_WIDTH):
            chip._depth = 0  # beside each other there is nothing to indent
            self.loose.flow.addWidget(chip)
        self.grouped.cards = [x for x in (card(topic) for topic in self.topics if topic.supercatid is None) if x]
        for x in self.grouped.cards:
            x.setParent(self.grouped)
            x.ensurePolished()
        self.areas[1].setVisible(bool(self.grouped.cards))
        self.areas[0].setVisible(bool(self.loose.flow.count() or not self.grouped.cards))
        self._arrange()
        self.hint.setText(tr("No codes yet. Open something from your library and code it first.") if not self.codes
                          else tr("Drag a code onto another one to put both into a topic."))
        self._show_picked()
        QtCore.QTimer.singleShot(0, self._arrange)
        QtCore.QTimer.singleShot(0, lambda: [area.verticalScrollBar().setValue(position)
                                             for area, position in zip(self.areas, positions, strict=True)])

    def _arrange(self) -> None:
        self.loose.arrange()
        self.grouped.arrange()

    def _show_picked(self) -> None:
        codes = [node for node in self.picked if node[0] == 'code']
        self.together.setVisible(len(codes) > 1)
        self.together.setText(tr("Topic from %d codes") % len(codes))
        node = next(iter(self.picked)) if len(self.picked) == 1 else None
        if node == self.details.node:
            self.details.refresh()
        else:
            self.details.show_node(node)
        for part in self.loose.findChildren(QtWidgets.QWidget) + self.grouped.findChildren(QtWidgets.QWidget):
            part.update()

    def pick(self, node: tuple[str, int] | None, more: bool = False) -> None:
        if node is None:
            self.picked = {}
        elif not more:
            self.picked = {node: None}
        elif node in self.picked:
            del self.picked[node]
        else:
            self.picked[node] = None
        self._show_picked()

    def save_open_edits(self) -> None:
        self.details.save_open_edits()

    # ---- grouping ----------------------------------------------------------------------------

    def drop_on_code(self, target: Code, cids: list[int]) -> None:
        """Codes were dropped on another one. In a topic they join it, otherwise a topic is made."""

        root = target
        while root.supercid is not None:
            root = next(c for c in self.codes if c.cid == root.supercid)
        if root.catid is not None:
            self.window_.store.move_codes(cids, root.catid)
            self.window_.changed(['code_name'])
        else:
            self.make_topic([root.cid, *(cid for cid in cids if cid != root.cid)])

    def drop_on_topic(self, catid: int | None, nodes: list[tuple[str, int]]) -> None:
        store = self.window_.store
        store.move_codes([id_ for kind, id_ in nodes if kind == 'code'], catid)
        moved = [store.move_topic(id_, catid) for kind, id_ in nodes if kind == 'category']
        if not all(moved):
            self.window_.toast.say(tr("A topic cannot lie in itself."))
        self.window_.changed(['code_name', 'code_cat'])

    def group_picked(self) -> None:
        self.make_topic([id_ for kind, id_ in self.picked if kind == 'code'])

    def make_topic(self, cids: list[int]) -> int | None:
        name = LineDialog.ask(self.window_, tr("Name of the new topic"), tr("What do they have in common?") if cids
                              else tr("Topic"), tr("Create"), base_size=self.window_.base_size)
        if not name:
            return None
        catid = self.window_.store.create_topic(name, cids)
        self.picked = {('category', catid): None}
        self.window_.changed(['code_name', 'code_cat'])
        return catid
