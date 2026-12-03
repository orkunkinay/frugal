"""Replay bounded responsive width menus against explicit delivery requirements."""

from decimal import localcontext
from itertools import combinations

from .data import identifier, number, versioned

MAX_WIDTHS = 8
MAX_COHORTS = 256
MAX_WIDTH = 16384
MAX_IMAGE_BYTES = 10**9
MAX_REQUESTS = 10**12
GB = 10**9


def viable_menus(widths, sizes, groups, cap):
    """Yield each known feasible menu and its aggregate transform and delivery work."""
    eligible = []
    for asset, requests, minimum, maximum, limit in groups:
        variants = sizes.get(asset, {})
        choices = [(width, variants[width] * requests) for width in widths
                   if minimum <= width <= maximum and width in variants and variants[width] <= limit]
        if not choices:
            return
        eligible.append((asset, choices))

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
            if len(choices) == len(eligible) and (cap is None or transfer <= cap):
                yield dict(menu=list(menu), transfer_bytes=transfer, variants=len(realized), choices=choices)


def bounded_int(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} must be a whole number from {low} to {high}")
    return value


def normalize(document):
    required = {"version", "widths", "assets", "cohorts"}
    if not required <= document.keys() <= required | {"max_transfer_bytes", "rates"}:
        raise ValueError("image replay requires width options, measured asset sizes and matched demand cohorts")
    raw_widths = document["widths"]
    if not isinstance(raw_widths, list) or not 1 <= len(raw_widths) <= MAX_WIDTHS:
        raise ValueError("supply 1–8 candidate widths")
    widths = sorted({bounded_int(width, 1, MAX_WIDTH, "image width") for width in raw_widths})
    labels = {str(width) for width in widths}
    raw_assets = document["assets"]
    if not isinstance(raw_assets, dict) or not 1 <= len(raw_assets) <= MAX_COHORTS:
        raise ValueError("supply 1–256 private asset aliases and their known sizes")
    sizes = {}
    for asset, entries in raw_assets.items():
        asset = identifier(asset)
        if not isinstance(entries, dict) or not entries.keys() <= labels:
            raise ValueError("asset measurements must use the named width options")
        sizes[asset] = {int(width): bounded_int(size, 1, MAX_IMAGE_BYTES, "encoded bytes")
                        for width, size in entries.items() if size is not None}

    raw_cohorts = document["cohorts"]
    if not isinstance(raw_cohorts, list) or not 1 <= len(raw_cohorts) <= MAX_COHORTS:
        raise ValueError("supply 1–256 matched demand cohorts")
    groups = []
    for cohort in raw_cohorts:
        if (not isinstance(cohort, dict)
                or set(cohort) != {"asset", "requests", "min_width", "max_width", "max_response_bytes"}):
            raise ValueError("each cohort requires an asset and its request, width and byte limits")
        asset = identifier(cohort["asset"])
        if asset not in sizes:
            raise ValueError("cohort must reference a known asset alias")
        minimum = bounded_int(cohort["min_width"], 1, MAX_WIDTH, "minimum width")
        maximum = bounded_int(cohort["max_width"], minimum, MAX_WIDTH, "maximum width")
        count = bounded_int(cohort["requests"], 1, MAX_REQUESTS, "requests")
        limit = bounded_int(cohort["max_response_bytes"], 1, MAX_IMAGE_BYTES, "maximum response bytes")
        groups.append((asset, count, minimum, maximum, limit))
    cap = None
    if "max_transfer_bytes" in document:
        cap = bounded_int(document["max_transfer_bytes"], 0, MAX_COHORTS * MAX_REQUESTS * MAX_IMAGE_BYTES,
                          "maximum delivery bytes")
    return widths, sizes, groups, cap


def price_frontier(frontier, rates):
    if not isinstance(rates, dict) or rates.keys() != {"transform_usd", "transfer_usd_per_gb"}:
        raise ValueError("supply both image rates to compare charges")
    transform = number(rates["transform_usd"])
    transfer = number(rates["transfer_usd_per_gb"])
    with localcontext() as context:
        context.prec = 128
        options = []
        for row in frontier:
            price = transform * row["variants"] + transfer * row["transfer_bytes"] / GB
            options.append((price, row["transfer_bytes"], row["variants"], row["widths"], row))
        if not options:
            return None
        money, _, _, _, row = min(options)
        return dict(row, modeled_usd=money.normalize())


def replay_image_widths(document):
    versioned(document)
    widths, sizes, groups, cap = normalize(document)
    menus = []
    for row in viable_menus(widths, sizes, groups, cap):
        menus.append(dict(widths=row["menu"], variants=row["variants"], transfer_bytes=row["transfer_bytes"]))
    full = next((row for row in menus if row["widths"] == widths), None)
    menus.sort(key=lambda row: (row["variants"], row["transfer_bytes"], len(row["widths"]), row["widths"]))
    frontier = []
    for row in menus:
        if not frontier or row["transfer_bytes"] < frontier[-1]["transfer_bytes"]:
            frontier.append(row)
    selected = price_frontier(frontier, document["rates"]) if "rates" in document else None
    return dict(version=1, kind="simulation", status="feasible" if menus else "no-known-feasible-menu",
                cases=len(groups), total_requests=sum(group[1] for group in groups),
                full_menu=full, frontier=frontier, feasible_menus=len(menus), selected=selected)
