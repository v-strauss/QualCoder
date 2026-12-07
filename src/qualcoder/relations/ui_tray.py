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

"""Relation in progress (UI-04): collects codes, categories, segments and passages from any
source. The collection stays while sources are switched, until the project is closed."""

from ..design import tokens as t
from ..design import widgets as w
from ..fork_i18n import tr
from .ui_common import DropTarget, Item, ItemChip, SearchPopup, item_entries


class Tray(DropTarget, w.Pane):
    def __init__(self, views):
        super().__init__(base_size=views.base_size)
        self.views = views
        self.items: list[Item] = []
        self.setAcceptDrops(True)
        self._chips = w.vbox(spacing=0)
        self._hint = w.label(tr("Collect codes, categories and passages from any source: with a right-click or by "
                                "dragging them here."), 'hint', wrap=True)
        add = w.IconButton('add', tr("Add …"))
        add.clicked.connect(lambda: self._search(add))
        self._clear_button = w.Button(tr("Clear"), 'quiet')
        self._clear_button.clicked.connect(self.clear)
        self._connect = w.Button(tr("Connect …"), 'primary')
        self._connect.clicked.connect(self.connect_items)
        card = w.Card(self._hint, self._chips,
                      w.hbox(add, None, self._clear_button, self._connect), spacing=t.SPACE_S, margin=t.SPACE_M)
        content = w.vbox(card, None)
        self.setLayout(w.vbox(w.scroll(w.holder(content))))
        self.refresh()

    def _search(self, button) -> None:
        popup = SearchPopup(self, tr("Search codes, categories and segments"),
                            lambda text: item_entries(self.views.model, text), base_size=self.views.base_size)
        popup.picked.connect(lambda item: self.take_items([item]))
        popup.open_below(button)

    def take_items(self, items: list[Item]) -> None:
        self.items += [i for i in dict.fromkeys(items) if i not in self.items]
        self.refresh()

    def refresh(self) -> None:
        """Build the chips anew; deleted items disappear."""

        while self._chips.count():
            chip = self._chips.takeAt(0).widget()
            chip.hide()
            chip.deleteLater()
        infos = [self.views.model.item_info(*i) for i in self.items] if self.views.model else []
        self.items = [(i.item_type, i.item_id) for i in infos if i is not None]
        for info in infos:
            if info is not None:
                chip = ItemChip(info)
                chip.removed.connect(lambda i=(info.item_type, info.item_id): self.remove([i]))
                self._chips.addWidget(chip)
        self._hint.setVisible(not self.items)
        self._clear_button.setVisible(bool(self.items))
        self._connect.setEnabled(bool(self.items))

    def remove(self, items: list[Item]) -> None:
        """Take items out; a passage that nothing else uses is not kept."""

        self.items = [i for i in self.items if i not in items]
        for item_type, item_id in items:
            if item_type == 'passage' and self.views.model:
                self.views.model.discard_passage(item_id)
        self.refresh()

    def clear(self) -> None:
        self.remove(list(self.items))

    def connect_items(self) -> None:
        """Open a card with all items; what is in the saved relation leaves the tray."""

        card = self.views.open_relation(None, items=list(self.items))
        card.saved.connect(self._saved)

    def _saved(self, relid: int) -> None:
        self.remove([(m.item_type, m.item_id) for m in self.views.model.members(relid)])
