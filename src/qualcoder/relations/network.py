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

"""Relations as a network: connections, paths and the places of the nodes (REL-22, REL-23).

Codes, categories and passages are nodes, and every relation is a node of its own between its
members. One step is one relation. Nothing here knows Qt or SQL."""

from collections import defaultdict, deque

from .model import Link

Node = tuple[str, int]  # item_type and item_id; a relation is ('relation', relid)
MAX_STEPS = 5


class Network:
    def __init__(self, links: list[Link], directed: set[int]):
        """Args:
            links: members of the relations that belong to the network
            directed: relations whose type has a direction, from its first role to the later ones
        """

        self.links, self.directed = links, directed
        self.relids = {link.relid for link in links}
        self._orders: dict[tuple[Node, Node], list[int]] = defaultdict(list)  # (relation, member) -> places of the roles
        self._near: dict[Node, list[Node]] = defaultdict(list)
        for link in links:
            relation, member = ('relation', link.relid), (link.item_type, link.item_id)
            if member[0] == 'relation' and member[1] not in self.relids:
                continue  # the filter hides this relation
            if not self._orders[relation, member]:
                self._near[relation].append(member)
                self._near[member].append(relation)
            self._orders[relation, member].append(link.order)

    @property
    def nodes(self) -> list[Node]:
        return list(self._near)

    def near(self, node: Node) -> list[Node]:
        return self._near.get(node, [])

    def lines(self) -> list[tuple[Node, Node]]:
        """Pairs of relation and member."""

        return [pair for pair, orders in self._orders.items() if orders]

    def part(self, relids: set[int]) -> "Network":
        """The network of these relations, with all their members."""

        return Network([link for link in self.links if link.relid in relids], self.directed)

    # ---- queries ---------------------------------------------------------------------------

    def _distances(self, starts: set[Node]) -> dict[Node, int]:
        """Number of relations between the starts and every node, the node itself included."""

        found = {node: 0 for node in starts if node in self._near}
        queue = deque(found)
        while queue:
            node = queue.popleft()
            for other in self._near[node]:
                distance = found[node] + (other[0] == 'relation')
                if other not in found or distance < found[other]:
                    found[other] = distance
                    if other[0] == 'relation':
                        queue.append(other)
                    else:
                        queue.appendleft(other)
        return found

    def around(self, starts: set[Node], steps: int) -> set[int]:
        """Relations that can be reached from the starts in at most this many steps."""

        return {id_ for (kind, id_), distance in self._distances(starts).items()
                if kind == 'relation' and distance <= steps}

    def _passes(self, before: Node, relation: Node, after: Node) -> bool:
        """Does the way from one member to another follow the direction of the relation?"""

        came, goes = self._orders.get((relation, before)), self._orders.get((relation, after))
        if relation[1] not in self.directed or not came or not goes:
            return True  # no direction, or one of them is a relation about this relation
        return min(came) < max(goes)

    def paths(self, starts: set[Node], ends: set[Node], steps: int, follow: bool = False,
              limit: int = 200) -> list[tuple[Node, ...]]:
        """Ways from a start to an end in at most this many steps, the shortest first (REL-23).
        With steps=1 these are the relations that connect both sides directly.
        Args:
            follow: only ways along the direction of the relations
            limit: stop after this many ways
        """

        rest = self._distances(ends)  # relations still needed from a node, itself included when it is one
        found: dict[frozenset, tuple[Node, ...]] = {}
        inner = starts | ends

        def walk(way: list[Node], left: int):
            """Continue a way that has to use exactly left more relations."""

            node = way[-1]
            for other in self._near[node]:
                if len(found) >= limit:
                    return
                if other in way or (follow and node[0] == 'relation' and len(way) > 1
                                    and not self._passes(way[-2], node, other)):
                    continue
                cost = other[0] == 'relation'
                if cost:
                    if left and rest.get(other, left + 1) <= left:
                        walk([*way, other], left - 1)
                elif other in ends and not left:
                    key = (*way, other)
                    # A way and its reverse are the same unless the direction counts.
                    found.setdefault(key if follow else min(key, key[::-1]), key)
                elif other not in inner and left and rest.get(other, left + 1) <= left:
                    walk([*way, other], left)

        for length in range(1, steps + 1):
            for start in sorted(starts & self._near.keys()):
                walk([start], length)
        return list(found.values())


# ---- picture -------------------------------------------------------------------------------

def places(network: Network, sizes: dict[Node, tuple[float, float]], gap: float = 28,
           length: float = 135) -> dict[Node, tuple[float, float]]:
    """Centre of every node. Parts that are not connected stand next to each other, and no
    node covers another. The same network always gets the same picture.
    Args:
        sizes: width and height of the nodes
        gap: room between two nodes
        length: wanted length of a line
    """

    import networkx as nx  # only when a network is shown (APP-06)
    import numpy as np

    graph = nx.Graph()
    graph.add_nodes_from(sorted(network.nodes))
    graph.add_edges_from(sorted(network.lines()))
    blocks = []
    for part in sorted(nx.connected_components(graph), key=lambda p: (-len(p), min(p))):
        nodes = sorted(part)
        drawn = graph.subgraph(nodes)
        if len(nodes) <= 60:
            raw = nx.kamada_kawai_layout(drawn, pos=nx.circular_layout(nodes))
        else:
            raw = nx.spring_layout(drawn, k=2 / len(nodes) ** 0.5, iterations=120, seed=1)
        at = np.array([raw[n] for n in nodes], dtype=float)
        box = np.array([sizes[n] for n in nodes], dtype=float)
        index = {n: i for i, n in enumerate(nodes)}
        pairs = np.array([(index[a], index[b]) for a, b in drawn.edges()])
        spans = np.linalg.norm(at[pairs[:, 0]] - at[pairs[:, 1]], axis=1)
        at *= length / max(float(np.median(spans)), 1e-6)
        at[:, 0] *= 1.35  # names are wide
        at = _spread(at, box + gap)
        low = (at - box / 2).min(axis=0)
        blocks.append((nodes, at - low, (at + box / 2).max(axis=0) - low))
    result: dict[Node, tuple[float, float]] = {}
    width = max([b[2][0] for b in blocks] + [1.6 * sum(b[2][0] * b[2][1] for b in blocks) ** 0.5]) if blocks else 0
    x = y = row = 0.0
    for nodes, at, (w, h) in blocks:
        if x and x + w > width:
            x, y, row = 0.0, y + row + 2 * gap, 0.0
        result.update({n: (float(p[0] + x), float(p[1] + y)) for n, p in zip(nodes, at, strict=True)})
        x, row = x + w + 2 * gap, max(row, h)
    return result


def _spread(at, box, rounds: int = 400):
    """Move overlapping boxes apart, each time along the shorter way."""

    import numpy as np

    need = (box[:, None] + box[None]) / 2
    order = np.arange(len(at))
    sign = np.sign(order[:, None] - order[None])  # for nodes at the same place
    for _ in range(rounds):
        delta = at[:, None] - at[None]
        over = need - np.abs(delta)
        hit = (over > 0.5).all(axis=2)
        np.fill_diagonal(hit, False)
        if not hit.any():
            break
        sideways = over[..., 0] <= over[..., 1]
        for axis, use in ((0, sideways), (1, ~sideways)):
            way = np.where(delta[..., axis] == 0, sign, np.sign(delta[..., axis]))
            at[:, axis] += np.where(hit & use, way * over[..., axis] * 0.35, 0).sum(axis=1)
    return at
