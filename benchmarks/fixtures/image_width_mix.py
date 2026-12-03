"""Prototype a bounded responsive image portfolio from matched byte measurements."""

from itertools import combinations


def choose_widths(widths, sizes, groups, cap, per_transform, per_byte):
    if not 1 <= len(widths) <= 8:
        raise ValueError("compare between one and eight responsive widths")
    widths = sorted(set(widths))
    eligible = []
    for asset, requests, minimum, maximum, limit in groups:
        variants = sizes.get(asset, {})
        choices = [(width, variants[width] * requests) for width in widths
                   if minimum <= width <= maximum and width in variants and variants[width] <= limit]
        if not choices:
            return None
        eligible.append((asset, choices))

    winner = score = None
    for count in range(1, len(widths) + 1):
        for menu in combinations(widths, count):
            available = set(menu)
            transfer = 0
            realized = set()
            choices = []
            for asset, options in eligible:
                selected = next((option for option in options if option[0] in available), None)
                if selected is None:
                    break
                width, bytes_for_group = selected
                realized.add((asset, width))
                choices.append(width)
                transfer += bytes_for_group
            if len(choices) != len(eligible) or (cap is not None and transfer > cap):
                continue
            variants = len(realized)
            cost = per_transform * variants + per_byte * transfer
            rank = (cost, transfer, variants, count, menu)
            if score is None or rank < score:
                score = rank
                winner = dict(menu=list(menu), charge=cost, transfer_bytes=transfer, variants=variants, choices=choices)
    return winner
