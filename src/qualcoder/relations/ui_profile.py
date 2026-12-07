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

"""Code profile (REL-21, UI-05): all relations of a code or category with role and evidence."""

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from .ui_common import Item, item_kind, quote, status_choices

SHOWN_EVIDENCE = 3  # per relation, the rest comes with a click


class Profile(w.Pane):
    """Shows an item with its relations, or relations with their members and evidence."""

    def __init__(self, views):
        super().__init__(base_size=views.base_size)
        self.views = views
        self.item: Item | None = None
        self.relids: list[int] = []
        self._all_evidence: set[int] = set()  # relations shown with all their evidence
        self.setLayout(w.vbox())
        self.setMinimumWidth(260)
        self.refresh()

    def show_item(self, item: Item | None) -> None:
        self.item, self.relids, self._all_evidence = item, [], set()
        self.refresh()

    def show_relations(self, relids: list[int]) -> None:
        """Evidence of one relation or of all relations on a way through the network (REL-22)."""

        self.item, self.relids, self._all_evidence = None, list(relids), set()
        self.refresh()

    def refresh(self) -> None:
        model = self.views.model
        info = model.item_info(*self.item) if model and self.item else None
        self.relids = [relid for relid in self.relids if model and model.item_exists('relation', relid)]
        if self.relids:
            content = w.scroll(w.holder(self._relations()))
        elif info is None:
            self.item = None
            content = w.EmptyState('profile', tr("Code profile"), tr("Right-click a code or category in the code tree "
                                                                     "to see its relations here."))
        else:
            content = w.scroll(w.holder(self._content(info)))
        old = self.layout().takeAt(0)
        position = 0
        if old is not None:
            if hasattr(old.widget(), 'verticalScrollBar'):
                position = old.widget().verticalScrollBar().value()
            old.widget().hide()
            old.widget().deleteLater()
        self.layout().addWidget(content)
        if position and hasattr(content, 'verticalScrollBar'):
            content.widget().adjustSize()
            content.verticalScrollBar().setValue(position)

    def _relations(self):
        """Members by role, then the evidence."""

        model = self.views.model
        layout = w.vbox(spacing=t.SPACE_XL - 4, margin=t.SPACE_L)
        for relid in self.relids:
            relation = model.get_relation(relid)
            rel_type = model.get_type(relation.rtid)
            block = self._relation(relid, [])
            members = w.vbox(spacing=t.SPACE_S)
            for role in rel_type.roles:
                names = [model.item_info(m.item_type, m.item_id).name for m in relation.members
                         if m.roleid == role.roleid]
                if names:
                    members.addLayout(w.vbox(w.label(role.name, 'hint'), w.label(", ".join(names), wrap=True),
                                             spacing=2))
            block.insertLayout(1, members)
            if not relation.evidence:
                block.addWidget(w.label(tr("No evidence yet."), 'hint', wrap=True))
            layout.addLayout(w.vbox(w.section(rel_type.name), block, spacing=t.SPACE_M))
        layout.addStretch(1)
        return layout

    def _content(self, info):
        model = self.views.model
        if info.item_type == 'passage':
            passage = quote(model, model.get_passage(info.item_id), None)
            passage.clicked.connect(lambda: self.views.go_to(info.item_id))
            return self._with_relations(w.vbox(passage, spacing=t.SPACE_XL - 4, margin=t.SPACE_L))
        segments, sources = model.coding_counts(*self.item)
        mark = w.ColorDot(info.color) if info.item_type == 'code' else w.IconLabel('category', size=20)
        name = w.label(info.name, 'title', wrap=True)
        head = w.hbox(mark, name)
        head.setStretch(1, 1)
        counts = tr("%(segments)d segments in %(sources)d sources") % {'segments': segments, 'sources': sources}
        layout = w.vbox(w.vbox(head, w.label(counts, 'hint'), spacing=t.SPACE_XS), spacing=t.SPACE_XL - 4,
                        margin=t.SPACE_L)
        return self._with_relations(layout)

    def _with_relations(self, layout):
        found = self.views.model.relations_for_item(*self.item)
        if not found:
            new = w.Button(tr("New relation"), 'secondary', 'add')
            new.clicked.connect(lambda: self.views.open_relation(None, items=[self.item]))
            layout.addWidget(w.label(tr("Not part of any relation yet."), 'hint', wrap=True))
            layout.addLayout(w.hbox(new, None))
        groups: dict[str, dict[int, list]] = {}
        for entry in found:
            heading = self._heading(entry)
            groups.setdefault(heading, {}).setdefault(entry.relid, []).append(entry)
        for heading, relations in groups.items():
            part = w.vbox(w.section(heading), spacing=t.SPACE_M)
            for relid, entries in relations.items():
                part.addLayout(self._relation(relid, entries))
            layout.addLayout(part)
        layout.addStretch(1)
        return layout

    def _heading(self, entry) -> str:
        """Name of the type as seen from the item: a directed type with two roles reads the
        other way round from its second role (REL-02)."""

        rel_type = self.views.model.find_type(entry.type_name)
        if rel_type.inverse_name and len(rel_type.roles) == 2 and rel_type.roles[1].name == entry.role_name:
            return rel_type.inverse_name
        return rel_type.name

    def _relation(self, relid: int, entries: list):
        model = self.views.model
        relation = model.get_relation(relid)
        color = model.get_type(relation.rtid).color
        title = w.LinkLabel(model.relation_label(relid))
        title.setToolTip(tr("Open relation"))
        title.clicked.connect(lambda: self.views.open_relation(relid))
        roles = list(dict.fromkeys(e.role_name for e in entries))
        via = [e for e in entries if (e.via, e.via_id) != self.item]
        facts = [", ".join(roles), dict(status_choices())[relation.status]]
        if not roles:
            facts.pop(0)
        if via and len(via) == len(entries):
            facts.insert(1, item_kind(via[0].via))
        if relation.incomplete:
            facts.append(tr("Incomplete"))
        result = w.vbox(w.vbox(title, w.label(" · ".join(facts), 'hint', wrap=True), spacing=2), spacing=t.SPACE_M)
        shown = relation.evidence if relid in self._all_evidence else relation.evidence[:SHOWN_EVIDENCE]
        for evidence in shown:
            block = quote(model, evidence.passage, color)
            block.clicked.connect(lambda psid=evidence.psid: self.views.go_to(psid))
            result.addWidget(block)
            if evidence.comment:
                comment = w.label(evidence.comment, 'hint', wrap=True)
                comment.setContentsMargins(t.SPACE_M, 0, 0, 0)
                result.addWidget(comment)
        if len(shown) < len(relation.evidence):
            more = w.Button(tr("Show all %d pieces of evidence") % len(relation.evidence), 'quiet')
            more.clicked.connect(lambda: self._show_all(relid))
            result.addLayout(w.hbox(more, None))
        return result

    def _show_all(self, relid: int) -> None:
        self._all_evidence.add(relid)
        self.refresh()
