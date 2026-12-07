"""Write the one-paragraph sales summary for Telegram, in English or Bahasa Indonesia.

The paragraph is built from a template, not by an AI model: every number in it
comes straight from report.build(), so it can't invent figures and works offline.
Plain text only (no Markdown), so it pastes cleanly into Telegram.
"""
from __future__ import annotations

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"],
    "id": ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
           "Agustus", "September", "Oktober", "November", "Desember"],
}
SHORT = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "id": ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"],
}
LANGS = ("en", "id")


def write(rep: dict, lang: str = "en") -> str:
    if lang not in LANGS:
        raise ValueError(f"lang must be one of {LANGS}")
    f = _facts(rep)
    return _write_en(f) if lang == "en" else _write_id(f)


# --- facts (language-neutral) ------------------------------------------------

def _facts(rep):
    months = rep["months"]
    k = rep["kpis"]
    areas = rep["by_area"]["rows"]
    brands = rep["by_brand"]["rows"]
    return {
        "months": months,
        "scope": rep["region"],
        "area_dim": rep["by_area"]["dimension"],
        "net": k["net"],
        "invoices": k["invoices"],
        "last": months[-1],
        "prev": months[-2] if len(months) > 1 else None,
        "last_net": k["by_month"][months[-1]],
        "change": k["change_pct"],
        "top_area": areas[0] if areas else None,
        "area_movers": _movers(areas[1:]),   # the largest area's change is already stated
        "top_brand": brands[0] if brands else None,
        "brand_share": brands[0]["total"] / k["net"] * 100 if brands and k["net"] > 0 else None,
        "brand_movers": _movers(brands),
        "weakest": rep["weakest"],
    }


def _movers(rows):
    """[biggest riser, biggest faller] by % change; one row if only one can be compared."""
    rated = [r for r in rows if r["change_pct"] is not None]
    if len(rated) < 2:
        return rated
    return [max(rated, key=lambda r: r["change_pct"]), min(rated, key=lambda r: r["change_pct"])]


def _first_order(w):
    """The first-order date for outlets flagged as possibly new, else None."""
    if any(flag["code"] == "new" for flag in w["flags"]) and w["first_order"]:
        return int(w["first_order"][5:7]), int(w["first_order"][8:10])
    return None


# --- number formats ----------------------------------------------------------

def rp(value: int, lang: str) -> str:
    """Rp 1.73 bn / Rp 1,73 miliar. Spelled out, because "M" means million in
    English but miliar in Indonesian."""
    sign = "−" if value < 0 else ""
    v = abs(value)
    if v >= 1e9:
        num, unit, dec = v / 1e9, {"en": "bn", "id": "miliar"}[lang], 2
    else:
        num, unit, dec = v / 1e6, {"en": "mn", "id": "juta"}[lang], 1
    return f"{sign}Rp {_num(num, dec, lang)} {unit}"


def pct(value: float, lang: str, signed: bool = True) -> str:
    sign = ("+" if value > 0 else "−" if value < 0 else "") if signed else ""
    return f"{sign}{_num(abs(value), 1, lang)}%"


def _num(value: float, dec: int, lang: str) -> str:
    s = f"{value:,.{dec}f}"
    if lang == "id":  # 1,234.5 -> 1.234,5
        s = s.replace(",", "_").replace(".", ",").replace("_", ".")
    return s


def _period(months, lang):
    first, last = months[0], months[-1]
    fy, fm = int(first[:4]), int(first[5:7]) - 1
    ly, lm = int(last[:4]), int(last[5:7]) - 1
    if first == last:
        return f"{MONTHS[lang][lm]} {ly}"
    if fy == ly:
        return f"{SHORT[lang][fm]}–{SHORT[lang][lm]} {ly}"
    return f"{SHORT[lang][fm]} {fy}–{SHORT[lang][lm]} {ly}"


def _month(ym, lang, short=False):
    return (SHORT if short else MONTHS)[lang][int(ym[5:7]) - 1]


# --- English -----------------------------------------------------------------

def _write_en(f):
    L = "en"
    scope = f["scope"] or "all regions"
    s = [f"Sales update, {_period(f['months'], L)}, {scope}: net sales {rp(f['net'], L)} "
         f"from {f['invoices']:,} invoices."]

    if f["change"] is not None:
        word = "up" if f["change"] >= 0 else "down"
        s.append(f"{_month(f['last'], L)} came in at {rp(f['last_net'], L)}, "
                 f"{word} {pct(f['change'], L, signed=False)} on {_month(f['prev'], L)}.")

    vs = f" vs {_month(f['prev'], L, short=True)}" if f["prev"] else ""
    if f["top_area"]:
        a = f["top_area"]
        detail = rp(a["total"], L) + (f", {pct(a['change_pct'], L)}{vs}" if a["change_pct"] is not None else "")
        clause = f"{a['name']} is the largest {f['area_dim']} ({detail})"
        s.append(clause + _movers_en(f["area_movers"]) + ".")

    if f["top_brand"]:
        b = f["top_brand"]
        clause = f"{b['name']} leads brands with {pct(f['brand_share'], L, signed=False)} of sales"
        s.append(clause + _movers_en(f["brand_movers"]) + ".")

    if f["weakest"]:
        items = ", ".join(_outlet(w, L, "first order", "possible duplicate of") for w in f["weakest"])
        s.append(f"Weakest {len(f['weakest'])} outlets by net sales: {items}; worth a visit this week.")
    return " ".join(s)


def _movers_en(movers):
    if len(movers) == 1:
        m = movers[0]
        return f"; {m['name']} {'grew' if m['change_pct'] >= 0 else 'fell'} {pct(m['change_pct'], 'en', signed=False)}"
    if not movers:
        return ""
    rise, fall = movers
    rw = "grew most" if rise["change_pct"] >= 0 else "fell least"
    fw = "fell most" if fall["change_pct"] < 0 else "grew least"
    return (f"; {rise['name']} {rw} ({pct(rise['change_pct'], 'en')}) "
            f"and {fall['name']} {fw} ({pct(fall['change_pct'], 'en')})")


def _outlet(w, lang, first_order_label, duplicate_label):
    """Toko Mulia OUT1026 (Solo, Rp 0.8 mn), plus the same notes the dashboard shows:
    the first-order date if it may be new, and a possible duplicate record."""
    detail = f"{w['branch']}, {rp(w['total'], lang)}"
    first = _first_order(w)
    if first:
        month, day = first
        detail += f", {first_order_label} {day} {SHORT[lang][month - 1]}"
    for flag in w["flags"]:
        if flag["code"] == "duplicate":
            detail += f", {duplicate_label} {flag['other']}"
    return f"{w['name']} {w['outlet_id']} ({detail})"


# --- Bahasa Indonesia --------------------------------------------------------

def _write_id(f):
    L = "id"
    scope = f"region {f['scope']}" if f["scope"] else "semua region"
    s = [f"Update penjualan {_period(f['months'], L)}, {scope}: penjualan bersih {rp(f['net'], L)} "
         f"dari {_num(f['invoices'], 0, L)} invoice."]

    if f["change"] is not None:
        word = "naik" if f["change"] >= 0 else "turun"
        s.append(f"{_month(f['last'], L)} {rp(f['last_net'], L)}, "
                 f"{word} {pct(f['change'], L, signed=False)} dari {_month(f['prev'], L)}.")

    vs = f" vs {_month(f['prev'], L, short=True)}" if f["prev"] else ""
    if f["top_area"]:
        a = f["top_area"]
        dim = "Region" if f["area_dim"] == "region" else "Cabang"
        detail = rp(a["total"], L) + (f", {pct(a['change_pct'], L)}{vs}" if a["change_pct"] is not None else "")
        s.append(f"{dim} terbesar {a['name']} ({detail})" + _movers_id(f["area_movers"]) + ".")

    if f["top_brand"]:
        b = f["top_brand"]
        clause = f"{b['name']} memimpin dengan {pct(f['brand_share'], L, signed=False)} penjualan"
        s.append(clause + _movers_id(f["brand_movers"]) + ".")

    if f["weakest"]:
        items = ", ".join(_outlet(w, L, "order pertama", "mungkin duplikat") for w in f["weakest"])
        s.append(f"{len(f['weakest'])} outlet terlemah berdasarkan penjualan bersih: {items}; "
                 f"perlu dikunjungi minggu ini.")
    return " ".join(s)


def _movers_id(movers):
    if len(movers) == 1:
        m = movers[0]
        return f"; {m['name']} {'naik' if m['change_pct'] >= 0 else 'turun'} {pct(m['change_pct'], 'id', signed=False)}"
    if not movers:
        return ""
    rise, fall = movers
    rw = "tumbuh paling tinggi" if rise["change_pct"] >= 0 else "turun paling sedikit"
    fw = "turun paling dalam" if fall["change_pct"] < 0 else "tumbuh paling rendah"
    return (f"; {rise['name']} {rw} ({pct(rise['change_pct'], 'id')}) "
            f"dan {fall['name']} {fw} ({pct(fall['change_pct'], 'id')})")
