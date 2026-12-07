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

"""Network of the relations as a tab of its own (REL-22, REL-23, UI-06).

Codes, categories and passages are boxes, every relation is a small circle with its number of
evidence, and labelled lines lead from it to its members. With a start, or a start and an end,
the picture shows only the surroundings or the ways between both."""

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from ..design import tokens as t
from ..design import widgets as w
from ..design.colors import readable
from ..design.icons import icon
from ..fork_i18n import tr
from .model import ItemInfo, RelationSummary
from .network import MAX_STEPS, Network, Node, places
from .ui_common import (
    ITEM_ICONS,
    Item,
    SearchPopup,
    fill_box,
    filter_box,
    item_entries,
    item_kind,
    status_box,
    status_choices,
    status_filter,
)
from .ui_profile import Profile

MAX_RELATIONS = 150  # more in one picture cannot be read
MAX_WAYS = 200
CIRCLE = 26
TEXT_WIDTH = 170
FADED = 0.28


def font(view: QtWidgets.QWidget, step: str) -> QtGui.QFont:
    result = QtGui.QFont(view.font())
    result.setPointSize(t.point_size(step, view.base_size))
    result.setWeight(QtGui.QFont.Weight(t.TEXT_STEPS[step][1]))
    return result


class NodeItem(QtWidgets.QGraphicsItem):
    """What boxes and circles have in common: they can be moved and take their lines with them."""

    def __init__(self, view: "Canvas", node: Node):
        super().__init__()
        self.view, self.node = view, node
        self.lines: list[LineItem] = []
        self.setFlag(self.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(self.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setZValue(2)

    def itemChange(self, change, value):
        if change == self.GraphicsItemChange.ItemPositionHasChanged:
            for line in self.lines:
                line.follow()
            self.view.node_moved(self)
        return super().itemChange(change, value)

    def outline(self) -> QtGui.QPainterPath:
        raise NotImplementedError


class BoxItem(NodeItem):
    """A code, category or passage."""

    def __init__(self, view: "Canvas", node: Node, info: ItemInfo):
        super().__init__(view, node)
        self.info, self.font = info, font(view, 'text')
        metrics = QtGui.QFontMetricsF(self.font)
        self.text = w.fold(info.name, metrics, TEXT_WIDTH)
        lines = self.text.split("\n")
        height = len(lines) * metrics.height() + 10
        width = max(metrics.horizontalAdvance(line) for line in lines) + t.ICON_SIZE + t.SPACE_S + 2 * t.SPACE_M
        self.rect = QtCore.QRectF(-width / 2, -height / 2, width, height)
        self.setToolTip(f"{item_kind(info.item_type)}: {info.name}" + (f"\n{info.place}" if info.place else ""))

    def boundingRect(self) -> QtCore.QRectF:
        return self.rect.adjusted(-2, -2, 2, 2)

    def outline(self) -> QtGui.QPainterPath:
        path = QtGui.QPainterPath()
        path.addRoundedRect(self.rect, t.RADIUS_S, t.RADIUS_S)
        return path

    def paint(self, painter, option, widget=None):
        theme, chosen = self.view.theme, self.node in (self.view.chosen, self.view.target)
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.accent if chosen else theme.border), 2 if chosen else 1))
        painter.setBrush(QtGui.QColor(theme.selected if chosen else theme.surface_alt))
        painter.drawPath(self.outline())
        left = QtCore.QRectF(self.rect.left() + t.SPACE_M, -t.ICON_SIZE / 2, t.ICON_SIZE, t.ICON_SIZE)
        if self.info.item_type == 'code':
            w.draw_dot(painter, left.adjusted(2, 2, -2, -2), self.info.color, theme, False)
        else:
            icon(ITEM_ICONS[self.info.item_type], theme).paint(painter, left.toRect())
        painter.setPen(QtGui.QColor(theme.text))
        painter.setFont(self.font)
        painter.drawText(self.rect.adjusted(t.SPACE_M + t.ICON_SIZE + t.SPACE_S, 0, 0, 0),
                         Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text)


class CircleItem(NodeItem):
    """A relation: circle in the colour of its type with the number of evidence, and the name of the type."""

    def __init__(self, view: "Canvas", node: Node, relation: RelationSummary, label: str, color: str | None):
        super().__init__(view, node)
        self.relation, self.color = relation, color
        self.font, self.small = font(view, 'hint'), font(view, 'hint')
        self.small.setWeight(QtGui.QFont.Weight.DemiBold)
        metrics = QtGui.QFontMetricsF(self.font)
        self.text = metrics.elidedText(relation.type_name, Qt.TextElideMode.ElideRight, TEXT_WIDTH)
        width = max(CIRCLE, metrics.horizontalAdvance(self.text))
        self.circle = QtCore.QRectF(-CIRCLE / 2, -CIRCLE / 2, CIRCLE, CIRCLE)
        self.name = QtCore.QRectF(-width / 2, CIRCLE / 2 + 1, width, metrics.height())
        # The place of the node is the middle of the circle, so its box is as high above as below.
        half = CIRCLE / 2 + 1 + metrics.height()
        self.rect = QtCore.QRectF(-width / 2, -half, width, 2 * half)
        facts = [relation.type_name, dict(status_choices())[relation.status],
                 tr("Evidence: %d") % relation.evidence]
        if relation.incomplete:
            facts.append(tr("Incomplete"))
        self.setToolTip(label + "\n" + " · ".join(facts))

    def boundingRect(self) -> QtCore.QRectF:
        return self.circle.united(self.name).adjusted(-3, -3, 3, 3)

    def shape(self) -> QtGui.QPainterPath:
        path = QtGui.QPainterPath()
        path.addEllipse(self.circle)
        path.addRect(self.name)
        return path

    def outline(self) -> QtGui.QPainterPath:
        path = QtGui.QPainterPath()
        path.addEllipse(self.circle)
        return path

    def paint(self, painter, option, widget=None):
        theme, chosen = self.view.theme, self.node == self.view.chosen
        rejected = self.relation.status == 'rejected'
        color = QtGui.QColor(theme.text_disabled if rejected else readable(self.color, theme))
        painter.setPen(QtGui.QPen(color, 3 if chosen else t.MARK_WIDTH))
        painter.setBrush(QtGui.QColor(theme.selected if chosen else theme.surface))
        painter.drawEllipse(self.circle.adjusted(1.5, 1.5, -1.5, -1.5))
        painter.setPen(QtGui.QColor(theme.text_muted if rejected else theme.text))
        painter.setFont(self.small)
        painter.drawText(self.circle, Qt.AlignmentFlag.AlignCenter, str(self.relation.evidence))
        painter.setFont(self.font)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(theme.window))
        painter.drawRect(self.name)
        painter.setPen(QtGui.QColor(theme.text_muted if rejected
                                    else readable(self.color, theme, 4.5, theme.window)))
        painter.drawText(self.name, Qt.AlignmentFlag.AlignCenter, self.text)


class LineItem(QtWidgets.QGraphicsItem):
    """Line from a relation to a member, with the role. An arrow shows where a direction leads."""

    def __init__(self, view: "Canvas", circle: CircleItem, member: NodeItem, roles: list[str], arrow: bool):
        super().__init__()
        self.view, self.circle, self.member, self.arrow = view, circle, member, arrow
        self.font = font(view, 'hint')
        self.metrics = QtGui.QFontMetricsF(self.font)
        self.text = self.metrics.elidedText(", ".join(roles), Qt.TextElideMode.ElideRight, TEXT_WIDTH)
        self.setZValue(1)
        circle.lines.append(self)
        member.lines.append(self)
        self.follow()

    @staticmethod
    def _border(item: NodeItem, other: QtCore.QPointF) -> QtCore.QPointF:
        """Where the line between two middles leaves a node."""

        inside, outside = item.pos(), other
        path = item.outline().translated(item.pos())
        for _ in range(12):
            middle = (inside + outside) / 2
            if path.contains(middle):
                inside = middle
            else:
                outside = middle
        return outside

    def follow(self) -> None:
        self.prepareGeometryChange()
        start = self._border(self.circle, self.member.pos())
        end = self._border(self.member, self.circle.pos())
        self.line = QtCore.QLineF(start, end)
        width, height = self.metrics.horizontalAdvance(self.text) + 6, self.metrics.height()
        self.label = QtCore.QRectF(0, 0, width, height)
        name = getattr(self.circle, 'name', QtCore.QRectF()).translated(self.circle.pos())
        for share in (0.5, 0.56, 0.62, 0.68, 0.74):  # beside the name of the type
            self.label.moveCenter(self.line.pointAt(share))
            if not self.label.intersects(name):
                break
        self.update()

    def boundingRect(self) -> QtCore.QRectF:
        return QtCore.QRectF(self.line.p1(), self.line.p2()).normalized().adjusted(-8, -8, 8, 8).united(self.label)

    def paint(self, painter, option, widget=None):
        theme = self.view.theme
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.border_strong), 1.2))
        painter.drawLine(self.line)
        if self.arrow and self.line.length() > 12:
            painter.save()
            painter.translate(self.line.p2())
            painter.rotate(-self.line.angle())
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(theme.border_strong))
            painter.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(0, 0), QtCore.QPointF(-9, -4), QtCore.QPointF(-9, 4)]))
            painter.restore()
        if self.text and self.line.length() > self.label.height() + 14:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(theme.window))
            painter.drawRect(self.label)
            painter.setPen(QtGui.QColor(theme.text_muted))
            painter.setFont(self.font)
            painter.drawText(self.label, Qt.AlignmentFlag.AlignCenter, self.text)


class Canvas(QtWidgets.QGraphicsView):
    """The picture. Drag the background to move it, pinch or Ctrl and the wheel to zoom."""

    picked = pyqtSignal(object)  # node or None
    opened = pyqtSignal(object)
    menu_wanted = pyqtSignal(object, QtCore.QPoint)

    def __init__(self, pane: w.Pane):
        super().__init__()
        self.pane = pane
        self.items_by_node: dict[Node, NodeItem] = {}
        self.chosen: Node | None = None
        self.target: Node | None = None  # node that something is being dragged onto
        self._pressed: QtCore.QPoint | None = None
        self._clicked: Node | None = None
        self._fitted = True  # until somebody zooms, the picture always fills the view
        self.setScene(QtWidgets.QGraphicsScene(self))
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.setDragMode(self.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(self.ViewportAnchor.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAccessibleName(tr("Network"))
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)

    @property
    def theme(self):
        return self.pane.theme

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QtGui.QColor(self.theme.window))

    @property
    def base_size(self) -> int:
        return self.pane.base_size

    def node_moved(self, item: NodeItem) -> None:
        """For views that have more to do when a node moves."""

    # ---- content ---------------------------------------------------------------------------

    def show_network(self, network: Network, infos: dict[Node, ItemInfo], relations: dict[int, RelationSummary],
                     labels: dict[int, str], colors: dict[int, str | None]) -> None:
        old = {node: item.pos() for node, item in self.items_by_node.items()}
        self.scene().clear()
        self.items_by_node = {}
        for node in network.nodes:
            if node[0] == 'relation':
                relation = relations[node[1]]
                item = CircleItem(self, node, relation, labels[node[1]], colors[relation.rtid])
            else:
                item = BoxItem(self, node, infos[node])
            self.items_by_node[node] = item
            self.scene().addItem(item)
        same = old.keys() == self.items_by_node.keys()
        if same:  # nothing came or went: everything stays where it was, also what was moved by hand
            for node, position in old.items():
                self.items_by_node[node].setPos(position)
        else:
            sizes = {node: (item.rect.width(), item.rect.height()) for node, item in self.items_by_node.items()}
            for node, (x, y) in places(network, sizes).items():
                self.items_by_node[node].setPos(x, y)
        roles: dict[tuple[Node, Node], list] = {}
        for link in network.links:
            roles.setdefault((('relation', link.relid), (link.item_type, link.item_id)), []).append(link)
        for relation, member in network.lines():
            links = roles[relation, member]
            arrow = relation[1] in network.directed and any(link.order for link in links)
            self.scene().addItem(LineItem(self, self.items_by_node[relation], self.items_by_node[member],
                                           [link.role for link in links], arrow))
        if self.chosen not in self.items_by_node:
            self.chosen = None
        # Room around the picture, so that also a node at the edge can be moved to the middle.
        self.scene().setSceneRect(self.scene().itemsBoundingRect().adjusted(-400, -400, 400, 400))
        if not same:
            self.fit()

    def mark(self, nodes: set[Node] | None) -> None:
        """Show everything but these nodes faded; None shows everything."""

        for node, item in self.items_by_node.items():
            item.setOpacity(1 if nodes is None or node in nodes else FADED)
            for line in item.lines:
                both = nodes is None or (line.circle.node in nodes and line.member.node in nodes)
                line.setOpacity(1 if both else FADED)
        self.viewport().update()

    # ---- zoom ------------------------------------------------------------------------------

    def fit(self) -> None:
        bounds = QtCore.QRectF()
        for item in self.items_by_node.values():
            bounds |= item.sceneBoundingRect()
        bounds.adjust(-t.SPACE_XL, -t.SPACE_XL, t.SPACE_XL, t.SPACE_XL)
        self.fitInView(bounds, Qt.AspectRatioMode.KeepAspectRatio)
        if self.transform().m11() > 1:
            self.resetTransform()
            self.centerOn(bounds.center())
        self._fitted = True

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fitted and self.items_by_node:
            self.fit()

    def zoom(self, factor: float) -> None:
        self._fitted = False
        if 0.1 < self.transform().m11() * factor < 4:
            self.scale(factor, factor)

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
        if event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom(1.25)
        elif event.key() == Qt.Key.Key_Minus:
            self.zoom(0.8)
        elif event.key() == Qt.Key.Key_0:
            self.fit()
        elif event.key() == Qt.Key.Key_Escape:
            self.picked.emit(None)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.chosen:
            self.opened.emit(self.chosen)
        else:
            super().keyPressEvent(event)

    # ---- mouse -----------------------------------------------------------------------------

    def node_at(self, position: QtCore.QPoint) -> Node | None:
        return next((item.node for item in self.items(position) if isinstance(item, NodeItem)), None)

    def mousePressEvent(self, event):
        self._pressed = event.position().toPoint() if event.button() == Qt.MouseButton.LeftButton else None
        self._clicked = self.node_at(event.position().toPoint())
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        position = event.position().toPoint()
        if self._pressed is not None and (position - self._pressed).manhattanLength() \
                < QtWidgets.QApplication.startDragDistance():
            self.picked.emit(self.node_at(position))
        self._pressed = None

    def mouseDoubleClickEvent(self, event):
        # The first click may have opened the details and moved the picture under the mouse.
        if self._clicked is not None and event.button() == Qt.MouseButton.LeftButton:
            self.opened.emit(self._clicked)

    def contextMenuEvent(self, event):
        node = self.node_at(event.pos())
        if node is not None:
            self.menu_wanted.emit(node, event.globalPos())


class NetworkView(w.Pane):
    """The tab: filters, the picture, and what is known about the chosen part of it."""

    def __init__(self, views):
        super().__init__(base_size=views.base_size)
        self.views = views
        self.start: Item | None = None
        self.end: Item | None = None
        self.network: Network | None = None  # what the picture shows
        self.ways: list[tuple[Node, ...]] = []
        self.count = w.label("", 'hint')
        self.type, self.status = filter_box(tr("Type"), self.fill), status_box(self.fill)
        self.from_button, self.to_button = w.Button("", 'secondary'), w.Button("", 'secondary')
        self.from_button.clicked.connect(lambda: self._choose(self.from_button, self.set_start))
        self.to_button.clicked.connect(lambda: self._choose(self.to_button, self.set_end))
        self.steps = filter_box(tr("Longest way; every relation is one step"), self.fill)
        self.steps.addItem(tr("1 step"), 1)
        for number in range(2, MAX_STEPS + 1):
            self.steps.addItem(tr("up to %d steps") % number, number)
        self.follow = w.CheckBox(tr("Along the direction"))
        self.follow.setToolTip(tr("Only ways from the first role of a relation to a later one, e.g. from cause to effect"))
        self.follow.toggled.connect(lambda: self.fill())
        self.reset = w.Button(tr("Clear filters"), 'quiet')
        self.reset.clicked.connect(self.clear_filters)
        zoom = []
        self.canvas = Canvas(self)
        for name, text, function in (('zoom_out', tr("Smaller"), lambda: self.canvas.zoom(0.8)),
                                     ('zoom_in', tr("Larger"), lambda: self.canvas.zoom(1.25)),
                                     ('zoom_fit', tr("Show everything"), self.canvas.fit)):
            button = w.IconButton(name, text)
            button.clicked.connect(lambda _=False, f=function: f())
            zoom.append(button)
        self.canvas.picked.connect(self.pick)
        self.canvas.opened.connect(self.open_node)
        self.canvas.menu_wanted.connect(lambda node, position: self.menu_for(node).exec(position))
        self.message = QtWidgets.QWidget()
        self.message.setLayout(w.vbox())
        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self.canvas)
        self.stack.addWidget(self.message)
        self.list = w.Tree()
        self.list.setRootIsDecorated(False)
        self.list.setAccessibleName(tr("Connections"))
        self.list.currentItemChanged.connect(lambda row: self._show_way(row))
        self.list.itemClicked.connect(lambda row: self._show_way(row))
        self.details = Profile(views)
        self.side = QtWidgets.QSplitter(Qt.Orientation.Vertical)
        self.side.addWidget(self.list)
        self.side.addWidget(self.details)
        self.side.setSizes([200, 400])
        self.split = QtWidgets.QSplitter()
        self.split.addWidget(self.stack)
        self.split.addWidget(self.side)
        self.split.setStretchFactor(0, 1)
        self.split.setSizes([900, 340])
        self.setLayout(w.vbox(
            w.hbox(w.vbox(w.label(tr("Network"), 'title'), self.count, spacing=t.SPACE_XS), None, *zoom),
            w.hbox(self.type, self.status, self.from_button, self.to_button, self.steps, self.follow, self.reset, None),
            self.split, spacing=t.SPACE_L, margin=t.SPACE_L))

    def restyle(self) -> None:
        super().restyle()
        if hasattr(self, 'canvas'):
            self.canvas.scene().update()

    def set_base_size(self, base_size: int) -> None:
        super().set_base_size(base_size)
        self.details.set_base_size(base_size)
        self.canvas.items_by_node = {}  # the boxes get another size, so they need new places
        self.fill()

    # ---- content ---------------------------------------------------------------------------

    def clear(self) -> None:
        """The project is closed."""

        self.start = self.end = self.network = None
        self.ways = []
        self.canvas.items_by_node = {}
        self.canvas.scene().clear()
        self.list.clear()
        self.details.show_item(None)
        for box in (self.type, self.status, self.steps):
            box.setCurrentIndex(0)

    def refresh(self) -> None:
        model = self.views.model
        if model is None:
            return
        fill_box(self.type, tr("Every type"), [(r.rtid, r.name) for r in model.list_types()])
        self.start = self.start if self.start and model.item_exists(*self.start) else None
        self.end = self.end if self.start and self.end and model.item_exists(*self.end) else None
        self.fill()

    def fill(self) -> None:
        """Show what the filters leave."""

        model = self.views.model
        if model is None:
            return
        found = {r.relid: r for r in model.list_relations(rtid=self.type.currentData(), **status_filter(self.status))}
        types = {rel_type.rtid: rel_type for rel_type in model.list_types()}
        network = Network([link for link in model.links() if link.relid in found],
                          {r.relid for r in found.values() if types[r.rtid].directed})
        self._fill_ends()
        self.ways = []
        if self.start:
            starts = set(model.items_below(*self.start))
            if self.end:
                ends = set(model.items_below(*self.end))
                self.ways = network.paths(starts, ends, self.steps.currentData(), self.follow.isChecked(), MAX_WAYS)
                network = network.part({id_ for way in self.ways for kind, id_ in way if kind == 'relation'})
            else:
                network = network.part(network.around(starts, self.steps.currentData()))
        self.network = network
        shown = len(network.relids)
        self.reset.setVisible(bool(self.start or self.type.currentData() or self.status.currentData()))
        self._fill_count(shown)
        if not shown or shown > MAX_RELATIONS:
            self.canvas.items_by_node = {}
            self.canvas.scene().clear()
            self._fill_message(shown, bool(model.links()))
            self.stack.setCurrentWidget(self.message)
        else:
            self.stack.setCurrentWidget(self.canvas)
            infos = {node: model.item_info(*node) for node in network.nodes if node[0] != 'relation'}
            self.canvas.show_network(network, infos, found, {id_: model.relation_label(id_) for id_ in network.relids},
                                     {rtid: rel_type.color or t.RELATION_COLORS[0] for rtid, rel_type in types.items()})
        self._fill_ways()
        self.pick(self.canvas.chosen)

    def _fill_ends(self) -> None:
        model = self.views.model
        for button, item, every in ((self.from_button, self.start, tr("From: everywhere")),
                                    (self.to_button, self.end, tr("To: everywhere"))):
            name = model.item_info(*item).name if item else ""
            text = (tr("From: %s") if button is self.from_button else tr("To: %s")) % name if item else every
            button.setText(button.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 220))
            button.setToolTip(text)
        self.to_button.setEnabled(self.start is not None)
        self.steps.setVisible(self.start is not None)
        self.follow.setVisible(self.end is not None)

    def _fill_count(self, shown: int) -> None:
        if self.end:
            number = len(self.ways)
            text = tr("The first %d connections") % number if number >= MAX_WAYS else tr("Connections: %d") % number
        else:
            text = tr("%d relations") % shown
        self.count.setText(text)

    def _fill_message(self, shown: int, any_relations: bool) -> None:
        if shown:
            parts = (tr("Too many relations for one picture"),
                     tr("%(shown)d relations fit the filters, at most %(most)d can be shown. Choose a type, or a code "
                        "or category to start from.") % {'shown': shown, 'most': MAX_RELATIONS})
        elif not any_relations:
            parts = (tr("No relations yet"), tr("The network shows how your relations connect codes and categories."))
        elif self.end:
            parts = (tr("No connection found"), tr("Allow more steps, or choose another start or end."))
        else:
            parts = (tr("No relation fits the filters"), tr("Change or clear the filters."))
        old = self.message.layout().takeAt(0)
        if old is not None:
            old.widget().hide()
            old.widget().deleteLater()
        self.message.layout().addWidget(w.EmptyState('network', *parts))

    def _fill_ways(self) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for number, way in enumerate(self.ways):
            row = w.fill_row(QtWidgets.QTreeWidgetItem(self.list, [self.way_text(way)]))
            row.setData(0, Qt.ItemDataRole.UserRole, number)
            row.setToolTip(0, self.way_text(way))
        self.list.blockSignals(False)
        self.list.setVisible(bool(self.ways))

    def way_text(self, way: tuple[Node, ...]) -> str:
        """Intransparency – causes – Withdrawal"""

        model = self.views.model
        return " – ".join(model.get_type(model.get_relation(id_).rtid).name if kind == 'relation'
                          else model.item_info(kind, id_).name for kind, id_ in way)

    # ---- filters ---------------------------------------------------------------------------

    def set_start(self, item: Item) -> None:
        self.start = item
        if item == self.end and item[0] == 'code':  # a category can be connected with itself, a code cannot
            self.end = None
        self.fill()

    def start_from(self, item: Item) -> None:
        """Show the surroundings of a code or category."""

        self.start, self.end = item, None
        self.fill()

    def set_end(self, item: Item) -> None:
        self.end = None if item == self.start and item[0] == 'code' else item
        self.fill()

    def clear_filters(self) -> None:
        self.start = self.end = None
        for box in (self.type, self.status, self.steps):
            box.setCurrentIndex(0)
        self.fill()

    def _choose(self, button: w.Button, setter) -> None:
        popup = SearchPopup(self, tr("Search codes and categories"), lambda text: [
            entry for entry in item_entries(self.views.model, text) if entry.key[0] in ('code', 'category')],
            base_size=self.views.base_size)
        popup.picked.connect(setter)
        popup.open_below(button)

    # ---- details ---------------------------------------------------------------------------

    def pick(self, node: Node | None) -> None:
        """Highlight a node with its surroundings and show its evidence (REL-22)."""

        self.canvas.chosen = node
        if node is None:
            self.canvas.mark(None)
            self.details.show_item(None)
        else:
            near = {node, *self.network.near(node)}
            if node[0] != 'relation':  # the other members of its relations belong to it, too
                near |= {other for relation in self.network.near(node) for other in self.network.near(relation)}
            self.canvas.mark(near)
            if node[0] == 'relation':
                self.details.show_relations([node[1]])
            else:
                self.details.show_item(node)
        self._show_side(node is not None)

    def _show_way(self, row: QtWidgets.QTreeWidgetItem | None) -> None:
        if row is None:
            return
        way = self.ways[row.data(0, Qt.ItemDataRole.UserRole)]
        self.canvas.chosen = None
        self.canvas.mark(set(way))
        self.details.show_relations([id_ for kind, id_ in way if kind == 'relation'])
        self._show_side(True)

    def _show_side(self, details: bool) -> None:
        self.details.setVisible(details)
        self.side.setVisible(details or bool(self.ways))

    def open_node(self, node: Node) -> None:
        if node[0] == 'relation':
            self.views.open_relation(node[1])
        elif node[0] == 'passage':
            self.views.go_to(node[1])
        else:
            self.start_from(node)

    def menu_for(self, node: Node) -> QtWidgets.QMenu:
        menu = QtWidgets.QMenu(self)
        if node[0] == 'relation':
            menu.addAction(tr("Open")).triggered.connect(lambda: self.views.open_relation(node[1]))
        elif node[0] == 'passage':
            menu.addAction(tr("Show in the source")).triggered.connect(lambda: self.views.go_to(node[1]))
        else:
            menu.addAction(tr("Start from here")).triggered.connect(lambda: self.start_from(node))
            to = menu.addAction(tr("Show connections to here"))
            to.triggered.connect(lambda: self.set_end(node))
            to.setEnabled(self.start not in (None, node))
            menu.addAction(tr("New relation with this member …")).triggered.connect(
                lambda: self.views.open_relation(None, items=[node]))
        return menu
