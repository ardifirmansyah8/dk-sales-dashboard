"""Load the invoice-line CSV and clean it.

Every fix is a rule, not a patch for a specific row, so the same code works on
next month's export. Each rule records what it changed in a `Fix`, which the
dashboard and README show, so nothing is changed silently.
"""
from __future__ import annotations

import csv
import datetime as dt
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

COLUMNS = (
    "date", "invoice_no", "region", "branch", "outlet_id", "outlet_name",
    "outlet_type", "salesman", "brand", "sku", "qty_carton",
    "price_per_carton_idr", "gross_sales_idr", "discount_idr", "net_sales_idr",
)
NUMBERS = ("qty_carton", "price_per_carton_idr", "gross_sales_idr",
           "discount_idr", "net_sales_idr")
TEXT = tuple(c for c in COLUMNS if c not in NUMBERS)

# Columns where "JAWA BARAT" and "Jawa Barat" mean the same thing.
# The most common spelling wins.
CATEGORIES = ("region", "branch", "outlet_type", "brand", "sku", "salesman")

# Short forms used in Indonesian sales reports.
REGION_ALIASES = {
    "jabar": "Jawa Barat",
    "jateng": "Jawa Tengah",
    "jatim": "Jawa Timur",
    "jabotabek": "Jabodetabek",
}

UNASSIGNED = "Unassigned"


@dataclass
class Line:
    """One product line on an invoice, after cleaning."""
    row: int            # row number in the CSV file (the header is row 1)
    date: dt.date
    invoice_no: str
    region: str
    branch: str
    outlet_id: str
    outlet_name: str
    outlet_type: str
    salesman: str
    brand: str
    sku: str
    qty: int
    price: int
    gross: int
    discount: int
    net: int

    @property
    def month(self) -> str:
        return self.date.strftime("%Y-%m")

    @property
    def is_return(self) -> bool:
        return self.qty < 0 or self.net < 0

    def content(self) -> tuple:
        """Everything except the row number: two lines with equal content are duplicates."""
        return (self.date, self.invoice_no, self.region, self.branch, self.outlet_id,
                self.outlet_name, self.outlet_type, self.salesman, self.brand, self.sku,
                self.qty, self.price, self.gross, self.discount, self.net)


@dataclass
class Outlet:
    outlet_id: str
    name: str
    outlet_type: str
    branch: str
    region: str


@dataclass
class Fix:
    """One cleaning rule and what it did. `kind` is fixed, kept, flagged or checked."""
    key: str
    kind: str
    title: str
    count: int = 0
    details: list = field(default_factory=list)


@dataclass
class Dataset:
    source: str
    raw_rows: int
    lines: list                 # list[Line]
    outlets: dict               # outlet_id -> Outlet
    fixes: list                 # list[Fix]
    possible_duplicates: dict   # outlet_id -> other outlet_ids with the same name in the same branch

    @property
    def regions(self) -> list:
        return sorted({o.region for o in self.outlets.values()})


def _plural(n: int, word: str, plural: str = "") -> str:
    return f"{n:,} {word if n == 1 else (plural or word + 's')}"


def _rp(value: int) -> str:
    return f"{'−' if value < 0 else ''}Rp {abs(value):,}"


def load_csv(path) -> Dataset:
    path = Path(path)
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"{path.name} is empty.")
        reader.fieldnames = [h.strip().lower() for h in reader.fieldnames]
        missing = [c for c in COLUMNS if c not in reader.fieldnames]
        if missing:
            raise ValueError(f"{path.name} is missing these columns: {', '.join(missing)}")
        rows = list(reader)
    return clean(rows, source=path.name)


def clean(rows: list, source: str = "data") -> Dataset:
    rows = [{c: (r.get(c) or "") for c in COLUMNS} for r in rows]
    fixes = []

    fixes += _collapse_spaces(rows)
    fixes += _unify_spellings(rows)
    lines, rejected = _parse(rows)
    if rejected:
        fixes.append(Fix("rejected", "fixed", f"Skipped {_plural(len(rejected), 'unreadable row')}",
                         len(rejected), rejected))
    fixes += _unify_outlet_names(lines)
    lines, dup_fix = _drop_duplicates(lines)
    if dup_fix:
        fixes.append(dup_fix)
    fixes += _fill_salesman(lines)
    fixes += _check_arithmetic(lines)
    fixes += _note_returns(lines)

    outlets = _outlet_master(lines)
    shared_fixes, possible_duplicates = _shared_names(outlets)
    fixes += shared_fixes

    return Dataset(source, len(rows), lines, outlets, fixes, possible_duplicates)


# --- the rules, in the order they run ----------------------------------------

def _collapse_spaces(rows):
    changed = defaultdict(Counter)
    for r in rows:
        for col in COLUMNS:
            before = r[col]
            after = " ".join(before.split())
            if after != before:
                r[col] = after
                if col in TEXT:
                    changed[col][f"“{before}” → “{after}”"] += 1
    if not changed:
        return []
    total = sum(sum(c.values()) for c in changed.values())
    details = [f"{col}: {text} ({_plural(n, 'row')})" for col, c in changed.items() for text, n in c.items()]
    distinct = sum(len(c) for c in changed.values())
    return [Fix("spaces", "fixed",
                f"Removed extra spaces from {_plural(distinct, 'value')} ({_plural(total, 'row')})", total, details)]


def _unify_spellings(rows):
    fixes = []
    for col in CATEGORIES:
        changes = Counter()
        if col == "region":
            for r in rows:
                alias = REGION_ALIASES.get(r[col].casefold())
                if alias and r[col] != alias:
                    changes[(r[col], alias)] += 1
                    r[col] = alias

        spellings = defaultdict(Counter)
        for r in rows:
            if r[col]:
                spellings[r[col].casefold()][r[col]] += 1
        best = {key: _most_common_spelling(c) for key, c in spellings.items()}
        for r in rows:
            value = r[col]
            if value and best[value.casefold()] != value:
                changes[(value, best[value.casefold()])] += 1
                r[col] = best[value.casefold()]

        if changes:
            n = sum(changes.values())
            details = [f"{a} → {b} ({_plural(k, 'row')})" for (a, b), k in changes.most_common()]
            label = col.replace("_", " ")
            fixes.append(Fix(f"spelling_{col}", "fixed",
                             f"Merged {_plural(n, label + ' value')} spelled differently", n, details))
    return fixes


def _most_common_spelling(counter: Counter) -> str:
    # Most rows wins; on a tie prefer mixed case ("Jawa Barat") over ALL CAPS.
    return max(counter.items(), key=lambda kv: (kv[1], kv[0] != kv[0].upper(), kv[0]))[0]


def _parse(rows):
    lines, rejected = [], []
    for i, r in enumerate(rows):
        row_no = i + 2
        try:
            if not r["invoice_no"] or not r["outlet_id"]:
                raise ValueError("no invoice number or outlet ID")
            date = _parse_date(r["date"])
            nums = [_parse_amount(r[c], c) for c in NUMBERS]
        except ValueError as e:
            rejected.append(f"Row {row_no}: {e}")
            continue
        lines.append(Line(row_no, date, r["invoice_no"], r["region"], r["branch"],
                          r["outlet_id"], r["outlet_name"], r["outlet_type"], r["salesman"],
                          r["brand"], r["sku"], *nums))
    return lines, rejected


def _parse_date(text):
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"date “{text}” is not YYYY-MM-DD") from None


def _parse_amount(text, col):
    try:
        return round(float(text))
    except ValueError:
        raise ValueError(f"{col} “{text}” is not a number") from None


def _unify_outlet_names(lines):
    names = defaultdict(Counter)
    for l in lines:
        names[l.outlet_id][l.outlet_name] += 1
    details, n = [], 0
    for oid, c in names.items():
        if len(c) > 1:
            best = c.most_common(1)[0][0]
            others = [name for name in c if name != best]
            details.append(f"{oid}: {', '.join(others)} → {best}")
            for l in lines:
                if l.outlet_id == oid and l.outlet_name != best:
                    l.outlet_name = best
                    n += 1
    if not details:
        return []
    return [Fix("outlet_names", "fixed", f"Gave {_plural(len(details), 'outlet')} one name each", n, details)]


def _drop_duplicates(lines):
    first_seen, kept, details = {}, [], []
    removed_value = 0
    for l in lines:
        key = l.content()
        if key in first_seen:
            details.append(f"{l.invoice_no} · {l.sku}: row {l.row} repeats row {first_seen[key].row}")
            removed_value += l.net
        else:
            first_seen[key] = l
            kept.append(l)
    if not details:
        return kept, None
    fix = Fix("duplicates", "fixed",
              f"Removed {_plural(len(details), 'duplicate line')} worth {_rp(removed_value)}",
              len(details), details)
    return kept, fix


def _fill_salesman(lines):
    named = defaultdict(set)
    for l in lines:
        if l.salesman:
            named[l.invoice_no].add(l.salesman)
    filled, unassigned = [], []
    for l in lines:
        if l.salesman:
            continue
        candidates = named.get(l.invoice_no, set())
        if len(candidates) == 1:
            l.salesman = next(iter(candidates))
            filled.append(f"{l.invoice_no} (row {l.row}) → {l.salesman}")
        else:
            l.salesman = UNASSIGNED
            unassigned.append(f"{l.invoice_no} (row {l.row})")
    fixes = []
    if filled:
        fixes.append(Fix("salesman_filled", "fixed",
                         f"Filled {_plural(len(filled), 'blank salesman field')} from the same invoice",
                         len(filled), filled))
    if unassigned:
        fixes.append(Fix("salesman_unassigned", "flagged",
                         f"{_plural(len(unassigned), 'line')} with no salesman, shown as “{UNASSIGNED}”",
                         len(unassigned), unassigned))
    return fixes


def _check_arithmetic(lines):
    bad = []
    for l in lines:
        if abs(l.qty * l.price - l.gross) > 1 or abs(l.gross - l.discount - l.net) > 1:
            bad.append(f"Row {l.row} ({l.invoice_no}): {l.qty} × {l.price:,} = {l.gross:,}, "
                       f"− {l.discount:,} = {l.net:,}")
    if bad:
        return [Fix("arithmetic", "flagged",
                    f"{_plural(len(bad), 'line')} where the amounts don’t add up; net sales used as exported", len(bad), bad)]
    return [Fix("arithmetic", "checked",
                f"Gross = qty × price and net = gross − discount on all {len(lines):,} lines")]


def _note_returns(lines):
    returns = [l for l in lines if l.is_return]
    if not returns:
        return []
    value = sum(l.net for l in returns)
    details = [f"{l.invoice_no}: {l.outlet_name} ({l.outlet_id}), {l.sku}, "
               f"{l.qty} cartons, {_rp(l.net)}" for l in returns]
    return [Fix("returns", "kept",
                f"Kept {_plural(len(returns), 'return line')} ({_rp(value)}) in net sales",
                len(returns), details)]


def _outlet_master(lines):
    fields = defaultdict(lambda: defaultdict(Counter))
    for l in lines:
        f = fields[l.outlet_id]
        f["name"][l.outlet_name] += 1
        f["type"][l.outlet_type] += 1
        f["branch"][l.branch] += 1
        f["region"][l.region] += 1
    return {oid: Outlet(oid, *(f[k].most_common(1)[0][0] for k in ("name", "type", "branch", "region")))
            for oid, f in sorted(fields.items())}


def _shared_names(outlets):
    by_name = defaultdict(list)
    for o in outlets.values():
        by_name[o.name.casefold()].append(o)
    shared = {k: v for k, v in by_name.items() if len(v) > 1}

    fixes, possible = [], {}
    if shared:
        ids = sum(len(v) for v in shared.values())
        details = [f"{v[0].name}: " + ", ".join(f"{o.outlet_id} ({o.branch})" for o in v)
                   for v in shared.values()]
        fixes.append(Fix("shared_names", "checked",
                         f"{_plural(len(shared), 'outlet name')} used by {ids} different outlets; "
                         f"sales are grouped by outlet ID, not name", ids, details))

    same_branch = []
    for group in shared.values():
        by_branch = defaultdict(list)
        for o in group:
            by_branch[o.branch].append(o.outlet_id)
        for branch, ids in by_branch.items():
            if len(ids) > 1:
                same_branch.append(f"{group[0].name} in {branch}: {' and '.join(ids)}")
                for oid in ids:
                    possible[oid] = [x for x in ids if x != oid]
    if same_branch:
        fixes.append(Fix("possible_duplicate_outlets", "flagged",
                         f"{_plural(len(same_branch), 'possible duplicate outlet record')} "
                         f"(same name, same branch); not merged, check with the branch",
                         len(same_branch), same_branch))
    return fixes, possible
