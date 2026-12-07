"""Turn cleaned lines into the numbers the dashboard and the summary show.

`build()` returns plain dicts and lists so the result can be sent as JSON.
All money is net sales in rupiah, including returns.
"""
from __future__ import annotations

import datetime as dt
import statistics
from collections import defaultdict

WEAKEST_COUNT = 5
NEW_OUTLET_DAYS = 14     # first order this many days after the data starts -> "may be new"
BIG_DROP_PCT = -30       # last month vs the month before

MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]


def build(ds, region: str | None = None) -> dict:
    if region is not None and region not in ds.regions:
        raise ValueError(f"Unknown region: {region}")

    lines = [l for l in ds.lines if region is None or l.region == region]
    # Months and dates come from the whole file, so a filter never hides a month.
    months = sorted({l.month for l in ds.lines})
    start = min(l.date for l in ds.lines)
    end = max(l.date for l in ds.lines)

    area_dim = "region" if region is None else "branch"
    return {
        "source": ds.source,
        "rows_raw": ds.raw_rows,
        "rows_clean": len(ds.lines),
        "region": region,
        "regions": [r["name"] for r in _breakdown(ds.lines, lambda l: l.region, months)],
        "months": months,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "kpis": _kpis(lines, months),
        "by_area": {"dimension": area_dim,
                    "rows": _breakdown(lines, lambda l: getattr(l, area_dim), months)},
        "by_brand": {"dimension": "brand",
                     "rows": _breakdown(lines, lambda l: l.brand, months)},
        "weakest": _weakest(ds, lines, region, months, start),
        "weakest_rule": (
            f"Lowest net sales from {_day(start)} to {_day(end)} {end.year}, returns included. "
            "Every outlet in the file counts, even one with no orders in a month. "
            "“vs type median” compares the outlet with the national median for its outlet type."),
        "quality": [vars(f) for f in ds.fixes],
    }


def change_pct(by_month: dict, months: list):
    """Last month vs the month before, in %. None when there's nothing to compare."""
    if len(months) < 2:
        return None
    prev, last = by_month.get(months[-2], 0), by_month.get(months[-1], 0)
    if prev <= 0:
        return None
    return round((last - prev) / prev * 100, 1)


def _kpis(lines, months):
    sales = [l for l in lines if not l.is_return]
    returns = [l for l in lines if l.is_return]
    by_month = dict.fromkeys(months, 0)
    for l in lines:
        by_month[l.month] += l.net
    return {
        "net": sum(by_month.values()),
        "by_month": by_month,
        "change_pct": change_pct(by_month, months),
        "invoices": len({l.invoice_no for l in sales}),
        "outlets_active": len({l.outlet_id for l in sales}),
        "cartons": sum(l.qty for l in lines),
        "returns_count": len(returns),
        "returns_net": sum(l.net for l in returns),
    }


def _breakdown(lines, key, months):
    acc = defaultdict(lambda: dict.fromkeys(months, 0))
    for l in lines:
        acc[key(l)][l.month] += l.net
    rows = [{"name": name, "total": sum(by_month.values()), "by_month": by_month,
             "change_pct": change_pct(by_month, months)}
            for name, by_month in acc.items()]
    rows.sort(key=lambda r: (-r["total"], r["name"]))
    return rows


def _weakest(ds, lines, region, months, start):
    # Peer benchmark: national median net sales for each outlet type.
    national = defaultdict(int)
    for l in ds.lines:
        national[l.outlet_id] += l.net
    by_type = defaultdict(list)
    for oid, o in ds.outlets.items():
        by_type[o.outlet_type].append(national[oid])
    medians = {t: statistics.median(v) for t, v in by_type.items()}

    stats = {oid: {"by_month": dict.fromkeys(months, 0), "invoices": set(),
                   "first": None, "last": None, "returns": 0}
             for oid, o in ds.outlets.items() if region is None or o.region == region}
    for l in lines:
        s = stats.get(l.outlet_id)
        if s is None:   # a line whose region disagrees with its outlet's usual region
            continue
        s["by_month"][l.month] += l.net
        if l.is_return:
            s["returns"] += l.net
            continue
        s["invoices"].add(l.invoice_no)
        s["first"] = min(s["first"] or l.date, l.date)
        s["last"] = max(s["last"] or l.date, l.date)

    ranked = sorted(stats.items(), key=lambda kv: (sum(kv[1]["by_month"].values()), kv[0]))
    out = []
    for rank, (oid, s) in enumerate(ranked[:WEAKEST_COUNT], start=1):
        o = ds.outlets[oid]
        total = sum(s["by_month"].values())
        median = medians[o.outlet_type]
        out.append({
            "rank": rank,
            "outlet_id": oid,
            "name": o.name,
            "type": o.outlet_type,
            "branch": o.branch,
            "region": o.region,
            "total": total,
            "by_month": s["by_month"],
            "change_pct": change_pct(s["by_month"], months),
            "invoices": len(s["invoices"]),
            "first_order": s["first"].isoformat() if s["first"] else None,
            "last_order": s["last"].isoformat() if s["last"] else None,
            "vs_type_median_pct": round(total / median * 100) if median > 0 else None,
            "flags": _flags(ds, oid, s, months, start),
        })
    return out


def _flags(ds, oid, s, months, start):
    flags = []
    by_month = s["by_month"]
    if s["first"] and (s["first"] - start).days >= NEW_OUTLET_DAYS:
        flags.append({"code": "new", "text": f"First order on {_day(s['first'])}; may be a new outlet"})
    if len(months) >= 2 and by_month[months[-1]] <= 0 < sum(by_month.values()):
        flags.append({"code": "no_orders",
                      "text": f"No orders in {_month_name(months[-1])}"})
    pct = change_pct(by_month, months)
    if pct is not None and pct <= BIG_DROP_PCT:
        flags.append({"code": "drop", "text": f"Down {abs(pct):.0f}% in {_month_name(months[-1])} "
                                              f"vs {_month_name(months[-2])}"})
    for other in ds.possible_duplicates.get(oid, []):
        o = ds.outlets[oid]
        flags.append({"code": "duplicate", "other": other,
                      "text": f"Same name as {other} in {o.branch}; check for a duplicate record"})
    if s["returns"] < 0:
        flags.append({"code": "returns", "text": f"Includes returns of Rp {abs(s['returns']):,}"})
    return flags


def _day(d: dt.date) -> str:
    return f"{d.day} {MONTHS_EN[d.month - 1][:3]}"


def _month_name(ym: str) -> str:
    return MONTHS_EN[int(ym[5:7]) - 1]
