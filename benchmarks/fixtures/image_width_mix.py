"""Retain the exact-rational comparison used by the original width experiment."""

from engine.image_widths import MAX_WIDTHS, viable_menus


def choose_widths(widths, sizes, groups, cap, per_transform, per_byte):
    if not 1 <= len(widths) <= MAX_WIDTHS:
        raise ValueError("compare between one and eight responsive widths")
    candidates = []
    for row in viable_menus(sorted(set(widths)), sizes, groups, cap):
        row["charge"] = per_transform * row["variants"] + per_byte * row["transfer_bytes"]
        candidates.append(row)
    return min(candidates, key=lambda row: (row["charge"], row["transfer_bytes"], row["variants"],
                                            len(row["menu"]), row["menu"]), default=None)
