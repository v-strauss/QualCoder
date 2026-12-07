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

"""Design tokens (DES-01): the only place with fixed colours, sizes, spacings and radii.

style.py makes the stylesheet and the palette from them. Views take colours from the Theme
they are shown with, never from literals. tests/fork/test_design.py checks the contrasts.

The look follows the principles of calm task managers such as Things: white canvas, light grey
sidebar, large titles, space instead of frames, one blue accent. Frames and fills only where
they say something.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    name: str
    dark: bool
    # Surfaces: canvas, sidebar, floating card, fill of fields and quiet buttons
    window: str
    sidebar: str
    surface: str
    surface_alt: str
    hover: str
    selected: str
    # Lines. border only separates; border_strong is for check boxes (3:1 on surfaces)
    border: str
    border_strong: str
    # Text
    text: str
    text_muted: str
    text_disabled: str
    # The one accent
    accent: str
    accent_hover: str
    on_accent: str
    # States: foreground and soft background
    danger: str
    danger_soft: str
    warning: str
    warning_soft: str
    success: str
    success_soft: str


LIGHT = Theme(
    name="light", dark=False,
    window="#ffffff", sidebar="#f5f6f8", surface="#ffffff", surface_alt="#f1f3f5", hover="#e9ebef", selected="#d4e5fd",
    border="#e4e6ea", border_strong="#868c96",
    text="#22252a", text_muted="#5b616b", text_disabled="#989ea7",
    accent="#1560cc", accent_hover="#0f4fab", on_accent="#ffffff",
    danger="#b8291f", danger_soft="#fdebe9", warning="#855200", warning_soft="#fef3dc",
    success="#256b39", success_soft="#e5f4e8",
)

DARK = Theme(
    name="dark", dark=True,
    window="#232529", sidebar="#1c1e21", surface="#2d3035", surface_alt="#34383e", hover="#383c43", selected="#2a4570",
    border="#3a3e45", border_strong="#8a919c",
    text="#e9ebee", text_muted="#b0b6c0", text_disabled="#747b86",
    accent="#86b8ff", accent_hover="#a6cbff", on_accent="#0b1a30",
    danger="#ffa097", danger_soft="#4a2624", warning="#f2c06d", warning_soft="#443619",
    success="#8bd49d", success_soft="#233e2b",
)

THEMES = {t.name: t for t in (LIGHT, DARK)}

# Spacing in logical pixels; Qt scales them on high resolution screens (DES-07).
SPACE_XS, SPACE_S, SPACE_M, SPACE_L, SPACE_XL = 4, 8, 12, 20, 32

# Radii: small for fields, buttons and rows, large for cards.
RADIUS_S, RADIUS_L = 7, 12
SHADOW_SIZE = 18  # room for the soft shadow around a card

ICON_SIZE = 16
CONTROL_HEIGHT = 28
MARK_WIDTH = 2  # dashed evidence line

# Text steps as a factor of the font size from the settings, with their weight.
TEXT_STEPS = {
    'title': (1.7, 700),
    'heading': (1.1, 600),
    'text': (1.0, 400),
    'hint': (0.9, 400),
}
DEFAULT_POINT_SIZE = 13

# Preferred font; without it the font of the operating system is used (DES-03).
FONT_FAMILY = "Inter"

# Text on areas filled with the colour of a code. Black or white always reaches 4.5:1.
INK_DARK, INK_LIGHT = "#000000", "#ffffff"

# Suggested colours for relation types. colors.readable() adapts them to the background.
RELATION_COLORS = ("#c2571a", "#2f6fb5", "#8a4fa3", "#2e8559", "#b8336a", "#8c6d1f", "#4c5fc4", "#5f6b6d")


# Colours for new codes in the simple look (SIM-04), soft enough to lie behind a text.
CODE_COLORS = ("#f2b84b", "#7fb2e5", "#8fca8a", "#e58f8f", "#b79be0", "#6cc5bd", "#e8a06a", "#e38bbd", "#a9b665",
               "#8fa3c8")


def point_size(step: str, base: int = DEFAULT_POINT_SIZE) -> int:
    """Font size of a text step for the font size chosen in the settings."""

    return max(8, round(TEXT_STEPS[step][0] * base))
