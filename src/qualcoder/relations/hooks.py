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

"""Functions called from upstream code through one-line FORK-HOOKs (see section 4 of
docs/architecture-notes.md). They run inside the transaction of the upstream function and
never commit: if the upstream function rolls back, so does the hook's work.
Errors are raised, so that upstream rolls the whole operation back rather than losing
relation data silently.
"""

import logging
from pathlib import Path

from . import exchange, schema
from .model import RelationsModel

logger = logging.getLogger(__name__)


def _model(cur_or_conn) -> RelationsModel | None:
    conn = getattr(cur_or_conn, 'connection', cur_or_conn)
    if not schema.tables_exist(conn):
        return None
    return RelationsModel(conn, autocommit=False)


def before_code_merge(cur_or_conn, old_cid: int, new_cid: int) -> None:
    """FORK-HOOK(DAT-03), called before the codings of old_cid move to new_cid.
    Memberships of the code move to the target code. Text codings of old_cid that upstream
    will delete as duplicates (same file, position and owner as a coding of new_cid, see
    unique(cid, fid, pos0, pos1, owner) on code_text) hand their memberships to that coding.
    code_image and code_av have no unique constraint, so merging never deletes there."""

    model = _model(cur_or_conn)
    if model is None or old_cid == new_cid or new_cid is None:
        return
    duplicates = model.conn.execute("""SELECT o.ctid, n.ctid FROM code_text o JOIN code_text n
        ON n.cid = ? AND n.fid = o.fid AND n.pos0 = o.pos0 AND n.pos1 = o.pos1 AND n.owner = o.owner
        WHERE o.cid = ?""", [new_cid, old_cid]).fetchall()
    for old_ctid, new_ctid in duplicates:
        model.repoint_members('ctid', old_ctid, new_ctid)
    model.repoint_members('code', old_cid, new_cid)


def before_category_merge(cur_or_conn, old_catid: int, new_catid: int | None) -> None:
    """FORK-HOOK(DAT-03), called before a merged category is deleted. Without a target
    (merge into the top level, or a category that is only deleted) the delete trigger
    removes the memberships."""

    model = _model(cur_or_conn)
    if model is None or new_catid is None or old_catid == new_catid:
        return
    if not model.item_exists('category', new_catid):
        return
    model.repoint_members('category', old_catid, new_catid)


def merge_projects(merger) -> None:
    """FORK-HOOK(DAT-08), called by MergeProjects after its own tables are copied.
    Level 2 of the merged project is carried over through the JSON exchange, which
    identifies codes, files and codings by name and position. Runs in the merge's
    transaction on merger.conn_d."""

    try:
        if not schema.tables_exist(merger.conn_s):
            return
    except Exception:
        return
    if not schema.tables_exist(merger.conn_d):
        return
    data = exchange.export_data(merger.conn_s, with_ids=True)
    if not data['relations'] and not data['types']:
        return
    owner = merger.app.settings.get('codername', '')
    report = exchange.import_data(merger.conn_d, data, owner, autocommit=False,
                                  merge_source=Path(merger.path_s).name)
    merger.summary_msg += exchange.report_text(report) + "\n"


# ---- level 2 in the views (M2) ---------------------------------------------------------------
# The views are reached through app.relation_views. Without a main window (tests, tools) there
# are none, and QualCoder behaves as before.

def text_menu(dialog, menu, position) -> None:
    """FORK-HOOK(UI-03), called before "Code text" shows its context menu."""

    _context_menu(dialog, menu, position)


def pdf_menu(dialog, menu, position) -> None:
    """FORK-HOOK(UI-03), called before "Code PDF" shows its context menu."""

    _context_menu(dialog, menu, position)


def _context_menu(dialog, menu, position) -> None:
    evidence = getattr(dialog, 'relation_evidence', None)
    if evidence is not None:
        evidence.views.extend_context_menu(evidence, menu, position)


def pdf_marks(dialog) -> None:
    """FORK-HOOK(UI-03), called after "Code PDF" has built its marks."""

    evidence = getattr(dialog, 'relation_evidence', None)
    if evidence is not None:
        evidence.draw()


def pdf_tooltip(dialog, page_idx, point, global_pos) -> bool:
    """FORK-HOOK(UI-03): True when a tooltip with relations is shown."""

    evidence = getattr(dialog, 'relation_evidence', None)
    return evidence is not None and evidence.tooltip(page_idx, point, global_pos)


def confirm_delete(app, cids=(), catids=()) -> bool:
    """FORK-HOOK(KON-02), called after the user confirmed deleting codes or categories and before
    it happens: asks what becomes of their relations. False stops the deletion."""

    views = getattr(app, 'relation_views', None)
    return views is None or views.confirm_delete(cids, catids)


def confirm_organiser_delete(app, model: list[dict]) -> bool:
    """FORK-HOOK(KON-02), the same question before the code organiser applies its changes.
    A category merged into the top level has no target, so it is a deletion too."""

    deleted = [item for item in model if item.get('delete') is True]
    return confirm_delete(app, [i['cid'] for i in deleted if i.get('cid') is not None],
                          [i['catid'] for i in deleted if i.get('cid') is None and i.get('merged_into_catid') is None])
