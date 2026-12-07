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

"""Relation types to start with (REL-04). Only suggestions: once added to a project they are
ordinary types. Their names are in the language the program runs in at that moment."""

from ..design.tokens import RELATION_COLORS
from ..fork_i18n import tr
from .model import RelationsModel


def starter_set() -> list[dict]:
    """Arguments for RelationsModel.create_type."""

    causal, structure, contrast = tr("Causal"), tr("Structure"), tr("Contrast and connection")
    both = [{'name': tr("Participants"), 'min_count': 2}]
    types = [
        dict(name=tr("causes"), inverse_name=tr("is caused by"), roles=[tr("Cause"), tr("Effect")], groupname=causal,
             memo=tr("The causes bring about the effects.")),
        dict(name=tr("is a condition for"), inverse_name=tr("depends on"), roles=[tr("Condition"), tr("Dependent")],
             groupname=causal, memo=tr("Without the condition the dependent does not occur.")),
        dict(name=tr("strengthens"), inverse_name=tr("is strengthened by"), roles=[tr("Influence"), tr("Influenced")],
             groupname=causal, memo=tr("The influence makes something stronger that exists anyway.")),
        dict(name=tr("weakens"), inverse_name=tr("is weakened by"), roles=[tr("Influence"), tr("Influenced")],
             groupname=causal, memo=tr("The influence makes something weaker that exists anyway.")),
        dict(name=tr("is part of"), inverse_name=tr("contains"), roles=[tr("Part"), tr("Whole")],
             groupname=structure, memo=tr("The parts together make up the whole.")),
        dict(name=tr("is an example of"), inverse_name=tr("has the example"), roles=[tr("Example"), tr("General")],
             groupname=structure, memo=tr("The example shows what is meant in general.")),
        dict(name=tr("contradicts"), directed=False, roles=both, groupname=contrast,
             memo=tr("The participants cannot all be true at the same time.")),
        dict(name=tr("is connected with"), directed=False, roles=both, groupname=contrast,
             memo=tr("There is a connection, its kind is still open.")),
    ]
    return [dict(t, color=RELATION_COLORS[i % len(RELATION_COLORS)]) for i, t in enumerate(types)]


def paradigm_model() -> list[dict]:
    """Coding paradigm of Strauss and Corbin as one type: a relation holds the whole model
    around one phenomenon. Only the phenomenon is required, the rest fills during analysis."""

    optional = [tr("Condition"), tr("Context"), tr("Intervening condition"), tr("Strategy"), tr("Consequence")]
    return [dict(name=tr("Paradigm model"), groupname=tr("Grounded Theory"), color=RELATION_COLORS[4],
                 roles=[{'name': tr("Phenomenon"), 'max_count': 1}] + [{'name': n, 'min_count': 0} for n in optional],
                 memo=tr("Coding paradigm by Strauss and Corbin: conditions, context, intervening conditions, "
                         "strategies and consequences around one phenomenon."))]


def add_types(model: RelationsModel, types: list[dict]) -> list[int]:
    """Create the types in one step, except those whose name exists already."""

    with model.write():
        return [model.create_type(**t) for t in types if model.find_type(t['name']) is None]
