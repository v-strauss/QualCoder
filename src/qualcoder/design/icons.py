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

"""Line icons (DES-04): qtawesome with Material Design Icons, by meaning instead of by name.

Always the outline version of an icon; one meaning has one icon in the whole program.
"""

import qtawesome as qta
from PyQt6 import QtGui

from .tokens import Theme

ICONS = {
    'add': 'mdi6.plus', 'remove': 'mdi6.close', 'delete': 'mdi6.trash-can-outline', 'edit': 'mdi6.pencil-outline',
    'search': 'mdi6.magnify', 'filter': 'mdi6.filter-outline', 'more': 'mdi6.dots-horizontal',
    'export': 'mdi6.tray-arrow-up', 'settings': 'mdi6.cog-outline', 'undo': 'mdi6.undo',
    'code': 'mdi6.label-outline', 'category': 'mdi6.folder-outline', 'segment': 'mdi6.format-quote-close',
    'passage': 'mdi6.text-box-search-outline', 'relation': 'mdi6.transit-connection-variant',
    'type': 'mdi6.shape-outline', 'group': 'mdi6.folder-multiple-outline', 'tray': 'mdi6.tray-plus',
    'evidence': 'mdi6.bookmark-outline', 'memo': 'mdi6.note-text-outline', 'profile': 'mdi6.card-account-details-outline',
    'text': 'mdi6.file-document-outline', 'pdf': 'mdi6.file-outline', 'image': 'mdi6.image-outline',
    'audio': 'mdi6.waveform', 'video': 'mdi6.video-outline',
    'info': 'mdi6.information-outline', 'warning': 'mdi6.alert-outline', 'danger': 'mdi6.alert-circle-outline',
    'success': 'mdi6.check-circle-outline', 'direction': 'mdi6.arrow-right',
    'network': 'mdi6.graph-outline', 'zoom_in': 'mdi6.magnify-plus-outline', 'zoom_out': 'mdi6.magnify-minus-outline',
    'zoom_fit': 'mdi6.fit-to-page-outline',
    'library': 'mdi6.inbox-outline', 'topics': 'mdi6.view-dashboard-outline', 'link': 'mdi6.link-variant',
    'note': 'mdi6.note-plus-outline', 'drop': 'mdi6.tray-arrow-down', 'full': 'mdi6.view-split-vertical',
    'swap': 'mdi6.swap-horizontal',
    'light': 'mdi6.white-balance-sunny', 'dark': 'mdi6.weather-night', 'system': 'mdi6.theme-light-dark',
}


def icon(name: str, theme: Theme, color: str | None = None) -> QtGui.QIcon:
    """Icon in the text colour of the theme, or in the given colour."""

    return qta.icon(ICONS[name], color=color or theme.text_muted, color_active=color or theme.text,
                    color_disabled=theme.text_disabled)
