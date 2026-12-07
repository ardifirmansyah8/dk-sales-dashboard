"""Run with:  python3 -m unittest -v"""
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app      # noqa: E402
import clean    # noqa: E402
import report   # noqa: E402
import summary  # noqa: E402

SAMPLE = ROOT / "data" / "sales.csv"


def row(**changes):
    """One valid CSV row as a dict; pass column=value to change it."""
    base = dict(date="2026-09-01", invoice_no="INV1", region="Jawa Barat", branch="Bandung",
                outlet_id="OUT1", outlet_name="Toko A", outlet_type="Warung", salesman="Andi",
                brand="Sukro", sku="Sukro Original 100g", qty_carton="2",
                price_per_carton_idr="100000", gross_sales_idr="200000", discount_idr="0",
                net_sales_idr="200000")
    base.update({k: str(v) for k, v in changes.items()})
    return base


def fix(ds, key):
    return next((f for f in ds.fixes if f.key == key), None)


class SampleData(unittest.TestCase):
    """Numbers checked by hand against the Sep–Oct 2026 sample file."""

    @classmethod
    def setUpClass(cls):
        cls.ds = clean.load_csv(SAMPLE)
        cls.rep = report.build(cls.ds)

    def test_row_counts(self):
        self.assertEqual(self.ds.raw_rows, 1891)
        self.assertEqual(len(self.ds.lines), 1888)

    def test_net_sales(self):
        k = self.rep["kpis"]
        self.assertEqual(k["net"], 1_725_966_000)
        self.assertEqual(k["by_month"], {"2026-09": 847_517_400, "2026-10": 878_448_600})
        self.assertEqual(k["change_pct"], 3.6)
        self.assertEqual(k["invoices"], 823)

    def test_six_regions_after_merging_spellings(self):
        self.assertEqual(self.ds.regions, ["Jabodetabek", "Jawa Barat", "Jawa Tengah",
                                           "Jawa Timur", "Kalimantan", "Sumatera"])
        self.assertEqual(fix(self.ds, "spelling_region").count, 10)

    def test_outlets_and_brands(self):
        self.assertEqual(len(self.ds.outlets), 52)
        self.assertEqual(len(self.rep["by_brand"]["rows"]), 8)

    def test_trailing_spaces_removed(self):
        self.assertEqual(self.ds.outlets["OUT1004"].name, "Grosir Berkah")
        self.assertFalse(any(l.outlet_name != l.outlet_name.strip() for l in self.ds.lines))

    def test_duplicates_removed(self):
        f = fix(self.ds, "duplicates")
        self.assertEqual(f.count, 3)
        self.assertTrue(any("INV500201" in d for d in f.details))

    def test_blank_salesman_filled_from_invoice(self):
        self.assertEqual(fix(self.ds, "salesman_filled").count, 5)
        self.assertIsNone(fix(self.ds, "salesman_unassigned"))
        self.assertEqual({l.salesman for l in self.ds.lines if l.invoice_no == "INV500251"}, {"Joko"})

    def test_return_kept_in_net_sales(self):
        k = self.rep["kpis"]
        self.assertEqual((k["returns_count"], k["returns_net"]), (1, -528_000))

    def test_outlets_grouped_by_id_not_name(self):
        # "Toko Sinar Abadi" is three different outlets.
        ids = sorted(o.outlet_id for o in self.ds.outlets.values() if o.name == "Toko Sinar Abadi")
        self.assertEqual(ids, ["OUT1001", "OUT1003", "OUT1040"])
        self.assertEqual(self.rep["weakest"][0]["outlet_id"], "OUT1003")
        self.assertEqual(self.rep["weakest"][0]["total"], 564_000)

    def test_weakest_five(self):
        self.assertEqual([w["outlet_id"] for w in self.rep["weakest"]],
                         ["OUT1003", "OUT1026", "OUT1035", "OUT1045", "OUT1042"])

    def test_possible_duplicate_outlet_flagged_not_merged(self):
        self.assertEqual(self.ds.possible_duplicates, {"OUT1001": ["OUT1003"], "OUT1003": ["OUT1001"]})
        codes = [f["code"] for f in self.rep["weakest"][0]["flags"]]
        self.assertIn("duplicate", codes)
        self.assertIn("new", codes)

    def test_region_totals_add_up(self):
        rows = self.rep["by_area"]["rows"]
        self.assertEqual(sum(r["total"] for r in rows), self.rep["kpis"]["net"])
        for r in rows:
            self.assertEqual(report.build(self.ds, r["name"])["kpis"]["net"], r["total"])

    def test_region_filter_shows_branches(self):
        rep = report.build(self.ds, "Jawa Barat")
        self.assertEqual(rep["by_area"]["dimension"], "branch")
        self.assertEqual({r["name"] for r in rep["by_area"]["rows"]}, {"Bandung", "Cirebon"})
        self.assertTrue(all(w["region"] == "Jawa Barat" for w in rep["weakest"]))

    def test_outlet_with_no_sales_in_first_month_still_ranked(self):
        weakest = report.build(self.ds, "Kalimantan")["weakest"]
        new = next(w for w in weakest if w["outlet_id"] == "OUT1047")
        self.assertEqual(new["by_month"]["2026-09"], 0)
        self.assertIsNone(new["change_pct"])
        self.assertIn("new", [f["code"] for f in new["flags"]])

    def test_unknown_region(self):
        with self.assertRaises(ValueError):
            report.build(self.ds, "Bali")


class Summary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = report.build(clean.load_csv(SAMPLE))
        cls.text = {lang: summary.write(cls.rep, lang) for lang in summary.LANGS}

    def test_one_plain_paragraph(self):
        for lang, text in self.text.items():
            self.assertNotIn("\n", text, lang)
            self.assertNotRegex(text, r"[*_`]", lang)   # no Markdown
            self.assertLess(len(text), 1000, lang)

    def test_numbers_come_from_the_report(self):
        self.assertIn("Rp 1.73 bn from 823 invoices", self.text["en"])
        self.assertIn("up 3.6% on September", self.text["en"])
        self.assertIn("Rp 1,73 miliar dari 823 invoice", self.text["id"])
        self.assertIn("naik 3,6% dari September", self.text["id"])

    def test_units_spelled_out(self):
        # "M" would mean million in English but miliar in Indonesian.
        for text in self.text.values():
            self.assertNotRegex(text, r"\d\s?M\b")

    def test_mentions_possible_duplicate_like_the_dashboard(self):
        self.assertIn("OUT1003 (Jakarta Barat, Rp 0.6 mn, first order 28 Sep, possible duplicate of OUT1001)",
                      self.text["en"])
        self.assertIn("mungkin duplikat OUT1001", self.text["id"])

    def test_names_every_weakest_outlet(self):
        for text in self.text.values():
            for w in self.rep["weakest"]:
                self.assertIn(w["outlet_id"], text)

    def test_formats(self):
        self.assertEqual(summary.rp(1_725_966_000, "en"), "Rp 1.73 bn")
        self.assertEqual(summary.rp(878_448_600, "id"), "Rp 878,4 juta")
        self.assertEqual(summary.rp(-528_000, "en"), "−Rp 0.5 mn")
        self.assertEqual(summary.pct(-13.94, "id"), "−13,9%")


class CleaningRules(unittest.TestCase):
    """Small hand-made exports, one rule each, so the rules work on other files too."""

    def test_region_aliases_and_capitals(self):
        ds = clean.clean([row(region="Jawa Barat"), row(region="Jawa Barat", invoice_no="INV2"),
                          row(region="JAWA BARAT", invoice_no="INV3"), row(region="jabar", invoice_no="INV4")])
        self.assertEqual({l.region for l in ds.lines}, {"Jawa Barat"})
        self.assertEqual(fix(ds, "spelling_region").count, 2)

    def test_extra_spaces(self):
        ds = clean.clean([row(outlet_name="  Toko   A "), row(invoice_no="INV2")])
        self.assertEqual({l.outlet_name for l in ds.lines}, {"Toko A"})

    def test_duplicate_found_after_spaces_removed(self):
        ds = clean.clean([row(), row(outlet_name="Toko A ")])
        self.assertEqual(len(ds.lines), 1)

    def test_blank_salesman_with_no_match_is_unassigned(self):
        ds = clean.clean([row(salesman="")])
        self.assertEqual(ds.lines[0].salesman, clean.UNASSIGNED)
        self.assertIsNotNone(fix(ds, "salesman_unassigned"))

    def test_unreadable_rows_skipped_and_reported(self):
        ds = clean.clean([row(), row(invoice_no="INV2", date="31/10/2026"),
                          row(invoice_no="INV3", qty_carton="abc")])
        self.assertEqual(len(ds.lines), 1)
        self.assertEqual(fix(ds, "rejected").count, 2)

    def test_amounts_that_dont_add_up_are_flagged(self):
        ds = clean.clean([row(net_sales_idr="150000")])
        self.assertEqual(fix(ds, "arithmetic").kind, "flagged")
        self.assertEqual(ds.lines[0].net, 150_000)

    def test_no_orders_in_last_month_flagged(self):
        ds = clean.clean([row(), row(invoice_no="INV2", outlet_id="OUT2", date="2026-10-05")])
        weakest = report.build(ds)["weakest"]
        out1 = next(w for w in weakest if w["outlet_id"] == "OUT1")
        self.assertIn("no_orders", [f["code"] for f in out1["flags"]])

    def test_missing_column_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "export.csv"
            path.write_text("date,invoice_no\n2026-09-01,INV1\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing these columns"):
                clean.load_csv(path)


class Server(unittest.TestCase):
    def test_api(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(clean.load_csv(SAMPLE)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with urllib.request.urlopen(f"{base}/api/report?region=Kalimantan") as r:
                data = json.load(r)
            self.assertEqual(data["region"], "Kalimantan")
            self.assertEqual(set(data["summary"]), {"en", "id"})
            with self.assertRaises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(f"{base}/api/report?region=Bali")
            self.assertEqual(err.exception.code, 400)
            err.exception.close()
            with urllib.request.urlopen(f"{base}/") as r:
                self.assertIn(b"Sales dashboard", r.read())
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
