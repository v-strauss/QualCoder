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

"""Colour calculations (DES-02, DES-10): contrast after WCAG and readable user colours."""

from PyQt6.QtGui import QColor

from .tokens import INK_DARK, INK_LIGHT, Theme


def luminance(color: str | QColor) -> float:
    channels = [v / 255 for v in QColor(color).getRgb()[:3]]
    r, g, b = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(first: str | QColor, second: str | QColor) -> float:
    """Contrast ratio after WCAG, 1 to 21."""

    a, b = luminance(first), luminance(second)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def blend(first: str, second: str, share: float) -> str:
    """Mix two colours; share is the part of the first one."""

    a, b = QColor(first).getRgb()[:3], QColor(second).getRgb()[:3]
    return QColor(*(round(x * share + y * (1 - share)) for x, y in zip(a, b, strict=True))).name()


def ink_on(background: str) -> str:
    """Text colour for a filled area in any colour, e.g. a code marking."""

    return max((INK_DARK, INK_LIGHT), key=lambda ink: contrast(ink, background))


def readable(color: str | None, theme: Theme, minimum: float = 3.0, on: str | None = None) -> str:
    """The colour itself, or the nearest lighter or darker tone with enough contrast.

    Codes and relation types can have any colour. Lines, dots and icons need 3:1 against the
    background, text needs 4.5:1.
    """

    qcolor = QColor(color) if color else QColor(theme.text_muted)
    if not qcolor.isValid():
        qcolor = QColor(theme.text_muted)
    background = on or theme.surface
    target = "#ffffff" if theme.dark else "#000000"
    for step in range(21):
        candidate = blend(target, qcolor.name(), step / 20)
        if contrast(candidate, background) >= minimum:
            return candidate
    return theme.text
