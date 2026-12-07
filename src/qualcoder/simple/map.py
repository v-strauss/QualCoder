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

"""Connect codes and topics on a free surface (SIM-07, SIM-08).

Dropping one onto another asks how they are connected and makes a relation of level 2. The
place of everything is stored, so the map stays as it was left."""

import math

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal

from ..design import tokens as t
from ..design import widgets as w
from ..design.colors import readable
from ..fork_i18n import tr
from ..relations import templates
from ..relations.model import Link, RelationsError, RelType
from ..relations.network import Network, places
from ..relations.ui_common import Entry
from ..relations.ui_network import BoxItem, Canvas, LineItem, NodeItem, font
from .board import NODES_MIME, dragged_nodes, start_drag
from .details import Details, node_menu
from .parts import ChoicePopup, NoteDialog

Node = tuple[str, int]
NOTE_WIDTH = 190
LIST_WIDTH = 220
ROOM_X, ROOM_Y = 70, 46  # free space around a node that is put on the map
FIRST_CODES = 12


class Pill(NodeItem):
    """A relation: the name of its type between its members."""

    def __init__(self, view: "MapCanvas", node: Node, text: str, color: str | None, tip: str):
        super().__init__(view, node)
        self.color, self.font, self.fixed = color, font(view, 'hint'), False
        metrics = QtGui.QFontMetricsF(self.font)
        self.text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, 170)
        width, height = metrics.horizontalAdvance(self.text) + 18, metrics.height() + 6
        self.rect = QtCore.QRectF(-width / 2, -height / 2, width, height)
        self.setToolTip(tip)

    def boundingRect(self) -> QtCore.QRectF:
        return self.rect.adjusted(-2, -2, 2, 2)

    def outline(self) -> QtGui.QPainterPath:
        path = QtGui.QPainterPath()
        path.addRoundedRect(self.rect, self.rect.height() / 2, self.rect.height() / 2)
        return path

    def paint(self, painter, option, widget=None):
        theme, chosen = self.view.theme, self.node in (self.view.chosen, self.view.target)
        painter.setPen(QtGui.QPen(QtGui.QColor(readable(self.color, theme)), 2.5 if chosen else 1.2))
        painter.setBrush(QtGui.QColor(theme.selected if chosen else theme.window))
        painter.drawPath(self.outline())
        painter.setFont(self.font)
        painter.setPen(QtGui.QColor(readable(self.color, theme, 4.5, theme.selected if chosen else theme.window)))
        painter.drawText(self.rect, Qt.AlignmentFlag.AlignCenter, self.text)


class NoteItem(NodeItem):
    """A free note on the map."""

    def __init__(self, view: "MapCanvas", node: Node, text: str):
        super().__init__(view, node)
        self.text, self.font = text, font(view, 'text')
        flags = int(Qt.TextFlag.TextWordWrap)
        size = QtGui.QFontMetricsF(self.font).boundingRect(
            QtCore.QRectF(0, 0, NOTE_WIDTH - 2 * t.SPACE_M, 2000), flags, text)
        width, height = max(80, size.width() + 2 * t.SPACE_M + 2), size.height() + 2 * t.SPACE_S
        self.rect = QtCore.QRectF(-width / 2, -height / 2, width, height)
        self.setZValue(1.5)

    def boundingRect(self) -> QtCore.QRectF:
        return self.rect.adjusted(-2, -2, 2, 2)

    def outline(self) -> QtGui.QPainterPath:
        path = QtGui.QPainterPath()
        path.addRoundedRect(self.rect, t.RADIUS_S, t.RADIUS_S)
        return path

    def paint(self, painter, option, widget=None):
        theme = self.view.theme
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.accent), 2) if self.node == self.view.chosen
                       else Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(theme.warning_soft))
        painter.drawPath(self.outline())
        painter.setPen(QtGui.QColor(theme.text))
        painter.setFont(self.font)
        painter.drawText(self.rect.adjusted(t.SPACE_M, t.SPACE_S, -t.SPACE_M + 2, 0), int(Qt.TextFlag.TextWordWrap),
                         self.text)


class BelongsLine(LineItem):
    """Dotted line from a topic to what lies in it."""

    def __init__(self, view: "MapCanvas", topic: NodeItem, inside: NodeItem):
        super().__init__(view, topic, inside, [], False)
        self.setZValue(0.5)

    def paint(self, painter, option, widget=None):
        pen = QtGui.QPen(QtGui.QColor(self.view.theme.border_strong), 1.4, Qt.PenStyle.DotLine)
        painter.setPen(pen)
        painter.drawLine(self.line)


class MapCanvas(Canvas):
    dropped = pyqtSignal(object, object)  # node, node it was dropped on
    placed = pyqtSignal(object)  # nodes that were moved, with their places
    brought = pyqtSignal(object, QtCore.QPointF)  # nodes from the list and where they go
    asked = pyqtSignal(QtCore.QPointF, QtCore.QPoint)  # double click on the surface

    def __init__(self, pane: w.Pane):
        super().__init__(pane)
        self.setAcceptDrops(True)
        self.setAccessibleName(tr("Map"))
        self._held: NodeItem | None = None
        self._from = QtCore.QPointF()
        self._settling = False

    # ---- content ---------------------------------------------------------------------------

    def draw(self, items: list[NodeItem], at: dict[Node, tuple[float, float]], members: dict[Node, list],
             belongs: list[tuple[Node, Node]]) -> None:
        """Args:
            at: places; relations without one stand between their members
            members: for each relation (node of the member, names of its roles, arrow)
            belongs: topic and what lies in it
        """

        self._held = None
        self.scene().clear()
        self.items_by_node = {item.node: item for item in items}
        for item in items:
            if item.node in at:
                item.setPos(*at[item.node])
                if isinstance(item, Pill):
                    item.fixed = True
            self.scene().addItem(item)
        for relation, found in members.items():
            for node, roles, arrow in found:
                self.scene().addItem(LineItem(self, self.items_by_node[relation], self.items_by_node[node], roles, arrow))
        for topic, inside in belongs:
            self.scene().addItem(BelongsLine(self, self.items_by_node[topic], self.items_by_node[inside]))
        self._settle([item for item in items if isinstance(item, Pill)])
        if self.chosen not in self.items_by_node:
            self.chosen = None
        self.scene().setSceneRect(self.scene().itemsBoundingRect().adjusted(-1500, -1500, 1500, 1500))

    def _settle(self, pills: list[Pill]) -> None:
        """Put relations between their members; several between the same ones beside each other."""

        self._settling = True
        try:
            for pill in pills:
                ends = [line.member for line in pill.lines]
                if pill.fixed or not ends:
                    continue
                middle = sum((end.pos() for end in ends), QtCore.QPointF()) / len(ends)
                same = sorted((line.circle for line in ends[0].lines if isinstance(line.circle, Pill)
                               and not line.circle.fixed
                               and {x.member.node for x in line.circle.lines} == {end.node for end in ends}),
                              key=lambda other: other.node)
                if len(same) > 1 and len(ends) > 1:
                    way = QtCore.QLineF(ends[0].pos(), ends[-1].pos()).normalVector().unitVector()
                    # Far enough apart either above or beside each other, whichever is shorter.
                    apart = min(34 / max(abs(way.dy()), 1e-6),
                                (max(x.rect.width() for x in same) + 10) / max(abs(way.dx()), 1e-6))
                    step = (same.index(pill) - (len(same) - 1) / 2) * apart
                    # The same direction for all of them, whichever member comes first.
                    sign = 1 if ends[0].node < ends[-1].node else -1
                    middle += QtCore.QPointF(way.dx(), way.dy()) * step * sign
                pill.setPos(middle)
        finally:
            self._settling = False

    def node_moved(self, item: NodeItem) -> None:
        if not self._settling:
            self._settle([line.circle for line in item.lines if isinstance(line.circle, Pill) and line.circle is not item])

    def free_place(self, near: QtCore.QPointF, size: QtCore.QSizeF) -> QtCore.QPointF:
        """The nearest place with room around it, so that the name of a relation fits between two nodes."""

        for step in range(2000):
            angle, reach = step * 2.4, 14 * math.sqrt(step)
            place = near + QtCore.QPointF(math.cos(angle) * reach * 1.6, math.sin(angle) * reach)
            rect = QtCore.QRectF(0, 0, size.width() + 2 * ROOM_X, size.height() + 2 * ROOM_Y)
            rect.moveCenter(place)
            if not any(isinstance(i, NodeItem) and i.sceneBoundingRect().intersects(rect)
                       for i in self.scene().items(rect)):
                return place
        return near

    # ---- dragging ----------------------------------------------------------------------------

    def _under(self, position: QtCore.QPoint, without: Node | None) -> Node | None:
        """Node that the mouse is over, besides the one in hand. Nothing connects with a note, and
        the node in hand moves its own relations along, so these do not count either."""

        held = self.items_by_node.get(without)
        own = {line.circle.node for line in held.lines} if held is not None else set()
        return next((item.node for item in self.items(position) if isinstance(item, (BoxItem, Pill))
                     and item.node != without and not (isinstance(item, Pill) and item.node in own)), None)

    def _aim(self, node: Node | None) -> None:
        if node != self.target:
            self.target = node
            self.viewport().update()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        node = self._clicked
        self._held = self.items_by_node.get(node) if event.button() == Qt.MouseButton.LeftButton and node else None
        if self._held is not None:
            self._from = self._held.pos()

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        if self._held is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if isinstance(self._held, Pill) and self._held.pos() != self._from:
                self._held.fixed = True
            can = isinstance(self._held, BoxItem) and self._held.pos() != self._from
            self._aim(self._under(event.position().toPoint(), self._held.node) if can else None)

    def mouseReleaseEvent(self, event):
        held, target, self._held = self._held, self.target, None
        moved = held is not None and (held.pos() - self._from).manhattanLength() > 2
        node = held.node if held is not None else None
        place = held.pos() if moved else None
        super().mouseReleaseEvent(event)
        self._aim(None)
        if not moved:
            return
        if target is not None:
            held.setPos(self._from)
            self.dropped.emit(node, target)
        else:
            self.placed.emit({node: (place.x(), place.y())})

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.node_at(event.position().toPoint()) is None:
            self.asked.emit(self.mapToScene(event.position().toPoint()), event.globalPosition().toPoint())
        else:
            super().mouseDoubleClickEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(NODES_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        nodes = dragged_nodes(event)
        under = self._under(event.position().toPoint(), None)
        self._aim(under if len(nodes) == 1 and under not in nodes else None)
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._aim(None)

    def dropEvent(self, event):
        nodes, target = dragged_nodes(event), self.target
        place = self.mapToScene(event.position().toPoint())
        self._aim(None)
        event.acceptProposedAction()
        QtCore.QTimer.singleShot(0, lambda: self._take(nodes, target, place))

    def _take(self, nodes: list[Node], target: Node | None, place: QtCore.QPointF) -> None:
        if target is not None:
            place = place + QtCore.QPointF(0, 90)
        self.brought.emit(nodes, place)
        if target is not None:
            self.dropped.emit(nodes[0], target)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.chosen is not None:
            self.pane.window().page_map.remove(self.chosen)
        else:
            super().keyPressEvent(event)


class ItemList(w.Tree):
    """Codes and topics that are not on the map yet, to drag there."""

    wanted = pyqtSignal(object)  # node, after a double click or Return

    def __init__(self):
        super().__init__()
        self.setRootIsDecorated(False)
        self.setSelectionMode(self.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAccessibleName(tr("Codes and topics"))
        self.itemActivated.connect(lambda row: self.wanted.emit(row.data(0, Qt.ItemDataRole.UserRole)))

    def startDrag(self, actions):
        nodes = [row.data(0, Qt.ItemDataRole.UserRole) for row in self.selectedItems()]
        if nodes:
            start_drag(self, nodes, self.viewport().grab(self.visualItemRect(self.currentItem())))


class MapPage(QtWidgets.QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self._fresh = True  # nothing shown yet, so the picture has to be fitted
        self.canvas = MapCanvas(window.pane)
        self.canvas.picked.connect(self.pick)
        self.canvas.opened.connect(self.open)
        self.canvas.menu_wanted.connect(self._menu)
        self.canvas.dropped.connect(self.connect_nodes)
        self.canvas.placed.connect(window.store_places)
        self.canvas.brought.connect(self.bring)
        self.canvas.asked.connect(self._ask_what)
        self.search = w.SearchField(tr("Search codes"))
        self.search.textChanged.connect(lambda: self._fill_list())
        self.list = ItemList()
        self.list.wanted.connect(lambda node: self.bring([node], self._middle()))
        self.side = w.holder(w.vbox(self.search, self.list, spacing=t.SPACE_S))
        self.side.setFixedWidth(LIST_WIDTH)
        self.details = Details(window)
        self.details.closed.connect(lambda: self.pick(None))
        self.hint = w.label("", 'hint', wrap=True)
        self.start = w.Button(tr("Start with my most used codes"), 'primary')
        self.start.clicked.connect(self.bring_first)
        note = w.Button(tr("Note"), 'secondary', 'note')
        note.setToolTip(tr("Write a note on the map"))
        note.clicked.connect(lambda: self.write_note(None, self._middle()))
        self.tidy_button = w.Button(tr("Tidy up"), 'quiet')
        self.tidy_button.clicked.connect(self.tidy)
        fit = w.IconButton('zoom_fit', tr("Show everything"))
        fit.clicked.connect(self.canvas.fit)
        head = w.hbox(w.label(tr("Map"), 'title'), None, self.start, self.tidy_button, note, fit)
        body = w.hbox(self.side, self.canvas, spacing=t.SPACE_M)
        body.setStretch(1, 1)
        middle = w.vbox(head, self.hint, body, spacing=t.SPACE_M)
        middle.setContentsMargins(t.SPACE_XL, t.SPACE_L, t.SPACE_S, t.SPACE_M)
        middle.setStretch(2, 1)
        self.setLayout(w.hbox(w.holder(middle), self.details, spacing=0))

    def _middle(self) -> QtCore.QPointF:
        return self.canvas.mapToScene(self.canvas.viewport().rect().center())

    # ---- content ---------------------------------------------------------------------------

    def refresh(self) -> None:
        store, model = self.window_.store, self.window_.model
        self.codes = {c.cid: c for c in store.codes()}
        self.topics = {x.catid: x for x in store.topics()}
        stored = store.places()
        links = [link for link in model.links() if link.item_type in ('code', 'category')]
        self.types = {rel_type.rtid: rel_type for rel_type in model.list_types()}
        relations = {r.relid: r for r in model.list_relations()}
        nodes = {node for node in stored if node[0] in ('code', 'category')} \
            | {(link.item_type, link.item_id) for link in links}
        boxes = [BoxItem(self.canvas, node, info) for node in sorted(nodes) if (info := model.item_info(*node))]
        shown = {box.node for box in boxes}
        members: dict[Node, dict[Node, list]] = {}
        for link in links:
            if link.relid in relations and (link.item_type, link.item_id) in shown:
                members.setdefault(('relation', link.relid), {}).setdefault(
                    (link.item_type, link.item_id), []).append(link)
        pills, lines = [], {}
        for relation, found in members.items():
            rel_type = self.types[relations[relation[1]].rtid]
            pills.append(Pill(self.canvas, relation, rel_type.name, rel_type.color, model.relation_label(relation[1])))
            many = len(rel_type.roles) > 2
            lines[relation] = [(node, [x.role for x in roles] if many else [],
                                rel_type.directed and any(x.order for x in roles)) for node, roles in found.items()]
        notes = [NoteItem(self.canvas, ('note', id_), text) for id_, text in store.map_notes().items()]
        belongs = [(('category', c.catid), ('code', c.cid)) for c in self.codes.values()] \
            + [(('category', x.supercatid), ('category', x.catid)) for x in self.topics.values()]
        self.belongs = [(topic, inside) for topic, inside in belongs if topic in shown and inside in shown]
        items = boxes + pills + notes
        at = self._missing_places(boxes, links, stored)
        self.canvas.draw(items, at, lines, self.belongs)
        if self._fresh and items:
            self._fresh = False
            QtCore.QTimer.singleShot(0, self.canvas.fit)
        self.start.setVisible(not boxes and bool(self.codes))
        self.tidy_button.setVisible(len(boxes) > 2)
        if not self.codes:
            self.hint.setText(tr("No codes yet. Open something from your library and code it first."))
        elif not boxes:
            self.hint.setText(tr("Drag codes or topics from the list onto the map."))
        else:
            self.hint.setText(tr("Drag one onto another to connect them. Double-click the map to add something."))
        self._fill_list()
        self.details.refresh()

    def _missing_places(self, boxes: list[BoxItem], links, stored) -> dict[Node, tuple[float, float]]:
        """Places of all nodes; relations made elsewhere bring nodes that have none yet."""

        new = [box for box in boxes if box.node not in stored]
        if not new:
            return stored
        wanted = {box.node for box in new}
        relids = {link.relid for link in links if (link.item_type, link.item_id) in wanted}
        network = Network([link for link in links if link.relid in relids], set())
        sizes = {box.node: (box.rect.width(), box.rect.height()) for box in boxes}
        laid = places(network, {node: sizes.get(node, (90, 24)) for node in network.nodes})
        old = [place for node, place in stored.items()]
        below = max((y for _, y in old), default=0) + (120 if old else 0)
        left = min((x for x, _ in old), default=0)
        found = {node: (x + left, y + below) for node, (x, y) in laid.items() if node in wanted}
        self.window_.store.set_places(found)
        return {**stored, **found}

    def _fill_list(self) -> None:
        self.list.clear()
        wanted, on_map = self.search.text().strip().casefold(), set(self.canvas.items_by_node)
        rows = [(('category', x.catid), x.name, None) for x in self.topics.values()] \
            + [(('code', c.cid), c.name, c.color) for c in sorted(self.codes.values(), key=lambda c: c.name.casefold())]
        for node, name, color in rows:
            if node not in on_map and wanted in name.casefold():
                row = w.fill_row(QtWidgets.QTreeWidgetItem(self.list, [name]), None, color,
                                 None if color else 'category', code=True)
                row.setData(0, Qt.ItemDataRole.UserRole, node)
        self.side.setVisible(any(node not in on_map for node, _, _ in rows))

    def save_open_edits(self) -> None:
        self.details.save_open_edits()

    # ---- what lies on the map --------------------------------------------------------------------

    def bring(self, nodes: list[Node], near: QtCore.QPointF) -> None:
        """Put codes and topics on the map, as near to a place as there is room."""

        found, model = {}, self.window_.model
        for node in nodes:
            info = model.item_info(*node)
            if info is None or node in self.canvas.items_by_node:
                continue
            box = BoxItem(self.canvas, node, info)
            place = self.canvas.free_place(near, box.rect.size())
            box.setPos(place)
            self.canvas.scene().addItem(box)  # so that the next one finds another place
            self.canvas.items_by_node[node] = box
            found[node] = (place.x(), place.y())
        self.window_.store.set_places(found)
        self.refresh()

    def bring_first(self) -> None:
        codes = sorted(self.codes.values(), key=lambda c: -c.codings)[:FIRST_CODES]
        self._fresh = True
        self.bring([('code', c.cid) for c in codes], QtCore.QPointF(0, 0))

    def remove(self, node: Node) -> None:
        """Del on the map: a connection or note goes, a code or topic only leaves the map."""

        kind, id_ = node
        if kind == 'note':
            text = self.window_.store.map_notes()[id_]
            place = self.window_.store.places()[node]
            self.window_.store.save_note(id_, "")
            self.refresh()
            self.window_.toast.say(tr("Note removed"), tr("Undo"),
                                   lambda: (self.window_.store.save_note(None, text, place), self.refresh()))
        elif kind == 'relation':
            self.window_.delete_node(node)
        elif self.window_.model.relations_for_item(kind, id_):
            self.window_.toast.say(tr("It is connected. Remove its connections first."))
        else:
            self.window_.take_from_map(node)

    def tidy(self) -> None:
        """Lay out everything anew; unconnected nodes and notes stand below."""

        store = self.window_.store
        before = store.places()
        boxes = {node: item for node, item in self.canvas.items_by_node.items() if isinstance(item, (BoxItem, Pill))}
        links = [link for link in self.window_.model.links() if (link.item_type, link.item_id) in boxes]
        for topic, inside in self.belongs:  # counts like a relation, so that codes stay near their topic
            links += [Link(-topic[1], "", 0, *topic), Link(-topic[1], "", 1, *inside)]
        network = Network(links, set())
        sizes = {node: (item.rect.width(), item.rect.height()) for node, item in boxes.items()}
        laid = places(network, {node: sizes.get(node, (8, 8)) for node in network.nodes})
        found = {node: place for node, place in laid.items() if node[0] != 'relation'}
        right = max((x for x, _ in found.values()), default=700)
        y = max((y for _, y in found.values()), default=0) + (110 if found else 0)
        x, row = 0.0, 0.0
        for node, item in self.canvas.items_by_node.items():
            if node in found or isinstance(item, Pill):
                continue
            if x and x + item.rect.width() > max(700, right):
                x, y, row = 0.0, y + row + 24, 0.0
            found[node] = (x + item.rect.width() / 2, y + item.rect.height() / 2)
            x, row = x + item.rect.width() + 24, max(row, item.rect.height())
        pills = {node: place for node, place in before.items() if node[0] == 'relation'}
        for node in pills:
            store.take_from_map(node)
        store.set_places(found)
        self._fresh = True
        self.refresh()

        def undo():
            store.set_places(before)
            self._fresh = True
            self.refresh()

        self.window_.toast.say(tr("Tidied up"), tr("Undo"), undo)

    # ---- connecting ----------------------------------------------------------------------------

    def connect_nodes(self, node: Node, target: Node) -> ChoicePopup | None:
        """Something was dropped on another node: ask how both belong together."""

        if node[0] not in ('code', 'category') or node == target:
            return None
        if target[0] == 'relation':
            self._join(node, target[1])
            return None
        model = self.window_.model
        if not model.list_types():
            templates.add_types(model, templates.starter_set())
            self.window_.changed(['relation'])
        first, second = model.item_label(*node), model.item_label(*target)
        fitting = [rel_type for rel_type in model.list_types() if len(rel_type.roles) <= 2]

        def find(text: str) -> list[Entry]:
            wanted = text.casefold()
            entries = []
            if target[0] == 'category' and wanted in second.casefold():
                entries.append(Entry('into', tr("Put into the topic “%s”") % second, icon_name='category'))
            elif node[0] == 'category' and target[0] == 'code' and wanted in first.casefold():
                entries.append(Entry('from', tr("Put into the topic “%s”") % first, icon_name='category'))
            return entries + [Entry(x.rtid, x.name, x.color or t.RELATION_COLORS[0]) for x in fitting
                              if wanted in x.name.casefold()]

        popup = ChoicePopup(self.window_, f"{first}  …  {second}", find, tr("New connection"), self.window_.base_size)
        popup.resize(360, 330)
        popup.picked.connect(lambda key: self._connect(node, target, key))
        popup.create.connect(lambda name: self._connect(node, target, self._new_type(name)))
        item = self.canvas.items_by_node.get(target)
        place = self.canvas.mapFromScene(item.pos() + QtCore.QPointF(0, item.rect.height() / 2 + 8)) if item \
            else self.canvas.viewport().rect().center()
        popup.open_at(self.canvas.viewport().mapToGlobal(place))
        return popup

    def _new_type(self, name: str) -> int:
        model = self.window_.model
        existing = model.find_type(name)
        if existing is not None:
            return existing.rtid
        used = [x.color for x in model.list_types()]
        return model.create_type(name, color=min(t.RELATION_COLORS, key=used.count))

    def _connect(self, node: Node, target: Node, key) -> None:
        store, model = self.window_.store, self.window_.model
        if key in ('into', 'from'):
            inside, topic = (node, target) if key == 'into' else (target, node)
            if inside[0] == 'code':
                store.move_codes([inside[1]], topic[1])
            elif not store.move_topic(inside[1], topic[1]):
                self.window_.toast.say(tr("A topic cannot lie in itself."))
            self.window_.changed(['code_name', 'code_cat'])
            return
        rel_type: RelType = model.get_type(key)
        roles = [rel_type.roles[0].roleid, rel_type.roles[-1].roleid]
        relid = model.create_relation(key, members=[(roles[0], *node), (roles[1], *target)])
        self.canvas.chosen = ('relation', relid)
        self.window_.changed(['relation'])
        self.pick(('relation', relid))

    def _join(self, node: Node, relid: int) -> None:
        """Make a code or topic another member of a relation."""

        model = self.window_.model
        roles = model.get_type(model.get_relation(relid).rtid).roles

        def join(roleid: int) -> None:
            try:
                model.add_member(relid, roleid, *node)
            except RelationsError as err:
                self.window_.toast.say(str(err))
                return
            self.window_.changed(['relation'])

        if len(roles) == 1:
            join(roles[0].roleid)
            return
        menu = QtWidgets.QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addSection(tr("Add “%s” as") % model.item_label(*node))
        for role in roles:
            menu.addAction(role.name).triggered.connect(lambda _=False, roleid=role.roleid: join(roleid))
        menu.popup(QtGui.QCursor.pos())

    # ---- notes and new things --------------------------------------------------------------------

    def write_note(self, noteid: int | None, place: QtCore.QPointF | None = None) -> None:
        old = self.window_.store.map_notes().get(noteid, "")
        text = NoteDialog.ask(self.window_, tr("Note"), "", old, self.window_.base_size)
        if text is None or (noteid is None and not text):
            return
        if noteid is None:
            size = NoteItem(self.canvas, ('note', 0), text).rect.size()
            free = self.canvas.free_place(place, size)
            self.window_.store.save_note(None, text, (free.x(), free.y()))
        else:
            self.window_.store.save_note(noteid, text)
        self.refresh()

    def _ask_what(self, place: QtCore.QPointF, position: QtCore.QPoint) -> ChoicePopup:
        on_map = set(self.canvas.items_by_node)

        def find(text: str) -> list[Entry]:
            wanted = text.casefold()
            found = [Entry('note', tr("Write a note …"), icon_name='note')] if not text else []
            found += [Entry(('category', x.catid), x.name, icon_name='category') for x in self.topics.values()
                      if wanted in x.name.casefold() and ('category', x.catid) not in on_map]
            return found + [Entry(('code', c.cid), c.name, c.color, code=True) for c in self.codes.values()
                            if wanted in c.name.casefold() and ('code', c.cid) not in on_map]

        def take(key) -> None:
            if key == 'note':
                self.write_note(None, place)
            else:
                self.bring([key], place)

        def create(name: str) -> None:
            node = ('code', self.window_.store.create_code(name))
            self.window_.changed(['code_name'])
            self.bring([node], place)

        popup = ChoicePopup(self.window_, tr("Code, topic or note"), find, tr("New code"), self.window_.base_size)
        popup.picked.connect(take)
        popup.create.connect(create)
        popup.open_at(position)
        return popup

    # ---- mouse -----------------------------------------------------------------------------

    def pick(self, node: Node | None) -> None:
        self.canvas.chosen = node
        self.canvas.viewport().update()
        self.details.show_node(node)

    def open(self, node: Node) -> None:
        if node[0] == 'note':
            self.write_note(node[1])
        else:
            self.pick(node)

    def _menu(self, node: Node, position: QtCore.QPoint) -> None:
        self.pick(node)
        if node[0] == 'note':
            menu = QtWidgets.QMenu(self)
            menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            menu.addAction(tr("Edit …")).triggered.connect(lambda: self.write_note(node[1]))
            menu.addAction(tr("Remove")).triggered.connect(lambda: self.remove(node))
        else:
            menu = node_menu(self.window_, node, self)
        menu.popup(position)
