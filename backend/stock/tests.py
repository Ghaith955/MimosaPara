"""Tests de Mimosa Para.   python manage.py test stock"""
import io
import shutil
import tempfile
import zipfile
from unittest import mock
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from .models import (
    AuditLog, Category, Client, CompanySettings, Invoice, Loan, Lot, PartnerParapharmacy, PriceHistory, Product, Receipt,
    StockMovement, Supplier, SupplierInvoice, UserProfile,
)

PASSWORD = "Test-password-123"


def make_product(**kw):
    cat = Category.objects.get_or_create(name="Soins visage")[0]
    defaults = dict(name="Crème", brand="Marque", barcode=f"3{Product.objects.count():012d}", category=cat,
                    purchase_price=Decimal("10"), sale_price=Decimal("15"), min_stock=5, max_stock=40)
    defaults.update(kw)
    return Product.objects.create(**defaults)


def add_lot(product, number, qty, days):
    return Lot.objects.create(product=product, lot_number=number, quantity=qty,
                              expiry_date=timezone.localdate() + timedelta(days=days))


class LoggedIn(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_superuser("pharmacien", "", PASSWORD)  # rôle admin
        self.api = APIClient()
        self.api.force_authenticate(self.user)

    def move(self, **data):
        return self.api.post("/api/movements/", data, format="json")


class AuthTests(TestCase):
    def setUp(self):
        cache.clear()
        get_user_model().objects.create_user("pharmacien", password=PASSWORD)
        self.c = APIClient(enforce_csrf_checks=True)

    def login(self, password):
        self.c.get("/api/auth/me/")
        token = self.c.cookies["csrftoken"].value
        return self.c.post("/api/auth/login/", {"username": "pharmacien", "password": password},
                           format="json", HTTP_X_CSRFTOKEN=token)

    def test_api_closed_without_login(self):
        self.assertEqual(self.c.get("/api/auth/me/").status_code, 401)
        for url in ["/api/dashboard/", "/api/products/", "/api/movements/", "/api/lots/", "/api/suppliers/"]:
            self.assertEqual(self.c.get(url).status_code, 403, url)

    def test_wrong_password_rejected(self):
        r = self.login("mauvais")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.c.get("/api/dashboard/").status_code, 403)

    def test_login_then_logout(self):
        self.assertEqual(self.login(PASSWORD).status_code, 200)
        self.assertEqual(self.c.get("/api/dashboard/").status_code, 200)
        token = self.c.cookies["csrftoken"].value
        self.assertEqual(self.c.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=token).status_code, 204)
        self.assertEqual(self.c.get("/api/dashboard/").status_code, 403)

    def test_writes_need_csrf_token(self):
        self.login(PASSWORD)
        r = self.c.post("/api/suppliers/", {"name": "X"}, format="json")  # sans en-tête CSRF
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Supplier.objects.exists())

    def test_login_attempts_are_limited(self):
        codes = [self.login("mauvais").status_code for _ in range(11)]
        self.assertEqual(codes[-1], 429)


def sell(api, product, qty, **extra):
    return api.post("/api/invoices/", {"lines": [{"product": product.id, "quantity": qty, **extra}]}, format="json")


class SaleStockTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.p = make_product()
        self.late = add_lot(self.p, "LATE", 10, 400)
        self.soon = add_lot(self.p, "SOON", 4, 20)

    def test_sale_is_fefo_with_one_movement_per_lot(self):
        r = sell(self.api, self.p, 6)
        self.assertEqual(r.status_code, 201, r.data)
        self.soon.refresh_from_db()
        self.late.refresh_from_db()
        self.assertEqual((self.soon.quantity, self.late.quantity), (0, 8))
        moves = StockMovement.objects.order_by("id")
        self.assertEqual(list(moves.values_list("type", "lot__lot_number", "quantity")),
                         [("SALE", "SOON", 4), ("SALE", "LATE", 2)])
        self.assertTrue(all(m.invoice_id == r.data["id"] and m.user == self.user for m in moves))

    def test_cannot_sell_more_than_stock(self):
        r = sell(self.api, self.p, 15)
        self.assertEqual(r.status_code, 400)
        self.assertIn("Stock insuffisant", str(r.data["lines"]))
        self.assertEqual(self.p.quantity, 14)
        self.assertFalse(StockMovement.objects.exists())

    def test_sale_skips_expired_lots(self):
        old = add_lot(self.p, "OLD", 5, -3)
        self.assertEqual(sell(self.api, self.p, 6).status_code, 201)
        old.refresh_from_db()
        self.assertEqual(old.quantity, 5)
        # 8 unités vendables restent (les 5 périmées ne comptent pas)
        self.assertEqual(sell(self.api, self.p, 9).status_code, 400)


class AdjustmentTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.p = make_product()
        self.late = add_lot(self.p, "LATE", 10, 400)
        self.soon = add_lot(self.p, "SOON", 4, 20)

    def adjust(self, **data):
        return self.api.post("/api/movements/", {"product": self.p.id, **data}, format="json")

    def test_reason_required(self):
        self.assertIn("reason", self.adjust(quantity=-1).data)
        r = self.adjust(quantity=-1, reason="other")
        self.assertEqual(r.status_code, 400)
        self.assertIn("note", r.data)
        self.assertEqual(self.adjust(quantity=0, reason="inventory").status_code, 400)

    def test_removal_is_fefo_and_includes_expired_lots(self):
        old = add_lot(self.p, "OLD", 5, -3)
        r = self.adjust(quantity=-7, reason="expired")
        self.assertEqual(r.status_code, 201, r.data)
        old.refresh_from_db()
        self.soon.refresh_from_db()
        self.assertEqual((old.quantity, self.soon.quantity), (0, 2))
        self.assertEqual([m["quantity"] for m in r.data], [-5, -2])
        self.assertTrue(all(m.type == "ADJUSTMENT" and m.reason == "expired" for m in StockMovement.objects.all()))

    def test_stock_never_goes_negative(self):
        r = self.adjust(quantity=-20, reason="inventory")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Stock insuffisant", str(r.data))
        self.assertEqual(self.p.quantity, 14)
        self.assertEqual(self.adjust(quantity=-5, reason="damaged", lot=self.soon.id).status_code, 400)

    def test_chosen_lot_in_and_out(self):
        self.adjust(quantity=-3, reason="damaged", lot=self.late.id)
        self.adjust(quantity=5, reason="inventory", lot=self.soon.id)
        self.late.refresh_from_db()
        self.soon.refresh_from_db()
        self.assertEqual((self.late.quantity, self.soon.quantity), (7, 9))

    def test_lot_must_belong_to_product(self):
        other = make_product(name="Autre")
        r = self.api.post("/api/movements/", {"product": other.id, "quantity": -1, "reason": "damaged", "lot": self.late.id}, format="json")
        self.assertEqual(r.status_code, 400)
        self.late.refresh_from_db()
        self.assertEqual(self.late.quantity, 10)

    def test_bad_query_params_give_400(self):
        for url in ("/api/lots/?within=abc", "/api/movements/?limit=-1", "/api/movements/?limit=x",
                    "/api/movements/?type=VOL", "/api/movements/?date_from=hier", "/api/movements/?product=abc"):
            self.assertEqual(self.api.get(url).status_code, 400, url)


class ReceiptTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.supplier = Supplier.objects.create(name="Atlas Dermo")
        self.p = make_product(name="Crème A")
        self.q = make_product(name="Gel B")
        self.exp = (timezone.localdate() + timedelta(days=500)).isoformat()

    def receipt(self, lines, api=None, **extra):
        return (api or self.api).post("/api/receipts/", {"supplier": self.supplier.id, "lines": lines, **extra}, format="json")

    def test_draft_then_validation_brings_stock_in(self):
        r = self.receipt([{"product": self.p.id, "quantity": 12, "lot_number": "A1", "expiry_date": self.exp},
                          {"product": self.q.id, "quantity": 5, "expiry_date": self.exp}])
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["status"], "DRAFT")
        self.assertEqual(r.data["number"], f"BR{timezone.localdate().year}-0001")
        self.assertEqual(self.p.quantity, 0)  # un brouillon ne touche pas au stock
        v = self.api.post(f"/api/receipts/{r.data['id']}/validate/")
        self.assertEqual(v.status_code, 200, v.data)
        self.assertEqual(v.data["status"], "VALIDATED")
        self.assertEqual(Lot.objects.get(product=self.p).lot_number, "A1")
        self.assertEqual(Lot.objects.get(product=self.q).lot_number, f"SL-{self.exp.replace('-', '')}")
        self.assertEqual((self.p.quantity, self.q.quantity), (12, 5))
        moves = StockMovement.objects.filter(receipt_id=r.data["id"])
        self.assertEqual(set(moves.values_list("type", flat=True)), {"SUPPLIER_DELIVERY"})
        self.assertTrue(all(m.user == self.user for m in moves))

    def test_receipt_without_supplier_brings_stock_in(self):
        r = self.api.post("/api/receipts/", {"lines": [{"product": self.p.id, "quantity": 7, "expiry_date": self.exp}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIsNone(r.data["supplier"])
        self.assertIsNone(r.data["supplier_name"])
        self.assertEqual(self.api.post(f"/api/receipts/{r.data['id']}/validate/").status_code, 200)
        self.assertEqual(self.p.lots.get().quantity, 7)
        self.assertIn("Sans fournisseur", StockMovement.objects.get(receipt_id=r.data["id"]).note)
        r = self.api.patch(f"/api/receipts/{r.data['id']}/", {"supplier": None}, format="json")
        self.assertEqual(r.status_code, 400)  # bon validé : verrouillé

    def test_validated_receipt_is_locked(self):
        r = self.receipt([{"product": self.p.id, "quantity": 2, "expiry_date": self.exp}])
        url = f"/api/receipts/{r.data['id']}/"
        self.api.post(url + "validate/")
        self.assertEqual(self.api.post(url + "validate/").status_code, 400)
        self.assertEqual(self.api.patch(url, {"note": "x"}, format="json").status_code, 400)
        self.assertEqual(self.api.delete(url).status_code, 400)
        self.assertEqual(self.p.quantity, 2)

    def test_conflicting_lot_cancels_the_whole_receipt(self):
        add_lot(self.q, "B1", 1, 100)  # même numéro, autre date
        r = self.receipt([{"product": self.p.id, "quantity": 3, "expiry_date": self.exp},
                          {"product": self.q.id, "quantity": 4, "lot_number": "B1", "expiry_date": self.exp}])
        v = self.api.post(f"/api/receipts/{r.data['id']}/validate/")
        self.assertEqual(v.status_code, 400)
        self.assertIn("Ligne 2", str(v.data["lines"]))
        self.assertEqual((self.p.quantity, self.q.quantity), (0, 1))
        self.assertEqual(Receipt.objects.get(pk=r.data["id"]).status, "DRAFT")

    def test_line_validation(self):
        past = (timezone.localdate() - timedelta(days=1)).isoformat()
        self.assertEqual(self.receipt([{"product": self.p.id, "quantity": 0, "expiry_date": self.exp}]).status_code, 400)
        self.assertEqual(self.receipt([{"product": self.p.id, "quantity": 1}]).status_code, 400)
        self.assertEqual(self.receipt([{"product": self.p.id, "quantity": 1, "expiry_date": past}]).status_code, 400)
        self.assertEqual(self.receipt([]).status_code, 400)
        r = self.api.post("/api/receipts/", {"lines": [{"product": self.p.id, "quantity": 1, "expiry_date": self.exp}]}, format="json")
        self.assertIn("supplier", r.data)

    def test_draft_can_be_edited_and_deleted(self):
        r = self.receipt([{"product": self.p.id, "quantity": 2, "expiry_date": self.exp}])
        url = f"/api/receipts/{r.data['id']}/"
        e = self.api.patch(url, {"lines": [{"product": self.q.id, "quantity": 7, "expiry_date": self.exp}]}, format="json")
        self.assertEqual(e.status_code, 200, e.data)
        self.assertEqual([(l["product"], l["quantity"]) for l in e.data["lines"]], [(self.q.id, 7)])
        self.assertEqual(self.api.delete(url).status_code, 204)

    def test_vendeuse_receives_deliveries(self):
        v = APIClient()
        v.force_authenticate(get_user_model().objects.create_user("rim", password=PASSWORD))
        r = self.receipt([{"product": self.p.id, "quantity": 3, "expiry_date": self.exp}], api=v)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(v.post(f"/api/receipts/{r.data['id']}/validate/").status_code, 200)
        self.assertEqual(self.p.quantity, 3)


class LoanTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.partner = PartnerParapharmacy.objects.create(name="Para El Amen")
        self.p = make_product(name="Sérum")
        self.soon = add_lot(self.p, "SOON", 4, 20)
        self.late = add_lot(self.p, "LATE", 10, 400)

    def lend(self, qty, direction="OUT", api=None, **line):
        return (api or self.api).post("/api/loans/", {"direction": direction, "partner": self.partner.id,
                                                      "lines": [{"product": self.p.id, "quantity": qty, **line}]}, format="json")

    def give_back(self, loan, qty):
        return self.api.post(f"/api/loans/{loan['id']}/returns/",
                             {"lines": [{"line": loan["lines"][0]["id"], "quantity": qty}]}, format="json")

    def lots(self):
        self.soon.refresh_from_db()
        self.late.refresh_from_db()
        return self.soon.quantity, self.late.quantity

    def test_loan_out_partial_then_full_return(self):
        loan = self.lend(10).data
        self.assertEqual((loan["status"], loan["number"][:2]), ("OPEN", "PR"))
        self.assertEqual(self.lots(), (0, 4))  # FEFO : 4 du lot SOON, 6 du lot LATE
        self.assertEqual(list(StockMovement.objects.filter(type="LOAN_OUT").order_by("id").values_list("partner", "quantity")),
                         [(self.partner.id, 4), (self.partner.id, 6)])
        r = self.give_back(loan, 6)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["status"], r.data["lines"][0]["pending"]), ("PARTIALLY_RETURNED", 4))
        self.assertEqual(self.lots(), (4, 6))  # les boîtes reviennent dans leurs lots d'origine
        over = self.give_back(loan, 5)
        self.assertEqual(over.status_code, 400)
        self.assertIn("il en reste 4", str(over.data))
        done = self.give_back(loan, 4)
        self.assertEqual(done.data["status"], "CLOSED")
        self.assertEqual(self.lots(), (4, 10))
        self.assertEqual(self.give_back(loan, 1).status_code, 400)

    def test_loan_out_cannot_exceed_stock(self):
        r = self.lend(20)
        self.assertEqual(r.status_code, 400)
        self.assertIn("Stock insuffisant", str(r.data))
        self.assertFalse(Loan.objects.exists())
        self.assertEqual(self.lots(), (4, 10))

    def test_borrow_then_give_back_from_the_borrowed_lot(self):
        exp = (timezone.localdate() + timedelta(days=200)).isoformat()
        loan = self.lend(8, direction="IN", lot_number="EMP1", expiry_date=exp).data
        self.assertEqual(loan["number"][:2], "EM")
        borrowed = Lot.objects.get(product=self.p, lot_number="EMP1")
        self.assertEqual(borrowed.quantity, 8)
        self.assertEqual(StockMovement.objects.get(type="LOAN_IN").quantity, 8)
        r = self.give_back(loan, 3)
        self.assertEqual(r.data["status"], "PARTIALLY_RETURNED")
        borrowed.refresh_from_db()
        self.assertEqual(borrowed.quantity, 5)
        self.assertEqual(StockMovement.objects.get(type="LOAN_RETURN_SENT").lot, borrowed)

    def test_borrow_requires_expiry_and_unique_products(self):
        self.assertEqual(self.lend(2, direction="IN").status_code, 400)
        r = self.api.post("/api/loans/", {"direction": "OUT", "partner": self.partner.id, "lines": [
            {"product": self.p.id, "quantity": 1}, {"product": self.p.id, "quantity": 2}]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_balances_and_overdue_alert(self):
        old = self.api.post("/api/loans/", {"direction": "OUT", "partner": self.partner.id,
                                            "date": (timezone.localdate() - timedelta(days=20)).isoformat(),
                                            "lines": [{"product": self.p.id, "quantity": 10}]}, format="json").data
        self.give_back(old, 6)
        exp = (timezone.localdate() + timedelta(days=200)).isoformat()
        self.lend(3, direction="IN", expiry_date=exp)
        b = self.api.get("/api/partners/balances/").data
        row = b["partners"][0]
        self.assertEqual(b["alert_days"], 15)
        self.assertEqual([(x["name"], x["quantity"]) for x in row["they_owe"]], [("Sérum", 4)])
        self.assertEqual([(x["name"], x["quantity"]) for x in row["we_owe"]], [("Sérum", 3)])
        self.assertEqual(row["overdue"], 1)
        self.assertEqual(sorted(l["overdue"] for l in row["open_loans"]), [False, True])
        settings_obj = CompanySettings.load()
        settings_obj.loan_alert_days = 30
        settings_obj.save()
        self.assertEqual(self.api.get("/api/partners/balances/").data["partners"][0]["overdue"], 0)

    def test_vendeuse_lends_and_records_returns(self):
        v = APIClient()
        v.force_authenticate(get_user_model().objects.create_user("rim", password=PASSWORD))
        loan = self.lend(2, api=v)
        self.assertEqual(loan.status_code, 201, loan.data)
        r = v.post(f"/api/loans/{loan.data['id']}/returns/", {"lines": [{"line": loan.data["lines"][0]["id"], "quantity": 2}]}, format="json")
        self.assertEqual(r.data["status"], "CLOSED")
        self.assertEqual(v.post("/api/partners/", {"name": "Para Nour"}, format="json").status_code, 201)
        self.assertEqual(v.delete(f"/api/partners/{self.partner.id}/").status_code, 403)


class MovementRegistryTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.partner = PartnerParapharmacy.objects.create(name="Para El Amen")
        self.p = make_product(name="Crème")
        add_lot(self.p, "L1", 20, 300)
        sell(self.api, self.p, 2)
        self.api.post("/api/loans/", {"direction": "OUT", "partner": self.partner.id,
                                      "lines": [{"product": self.p.id, "quantity": 3}]}, format="json")

    def test_filters(self):
        get = lambda q: self.api.get(f"/api/movements/?{q}").data
        self.assertEqual([m["type"] for m in get("type=SALE")], ["SALE"])
        self.assertEqual(get("type=SALE")[0]["quantity"], -2)
        self.assertEqual(get("type=SALE")[0]["document"]["kind"], "invoice")
        self.assertEqual([m["type"] for m in get(f"partner={self.partner.id}")], ["LOAN_OUT"])
        self.assertEqual(len(get(f"user={self.user.id}")), 2)
        today = timezone.localdate()
        self.assertEqual(len(get(f"date_from={today.isoformat()}&date_to={today.isoformat()}")), 2)
        self.assertEqual(len(get(f"date_to={(today - timedelta(days=1)).isoformat()}")), 0)
        facets = self.api.get("/api/movements/facets/").data
        self.assertEqual(facets["partners"], [{"id": self.partner.id, "name": "Para El Amen"}])

    def test_csv_export(self):
        v = APIClient()
        v.force_authenticate(get_user_model().objects.create_user("rim", password=PASSWORD))
        r = v.get("/api/movements/export/?type=SALE,LOAN_OUT")
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r["Content-Disposition"])
        text = r.content.decode("utf-8")
        self.assertTrue(text.startswith("\ufeffDate;Type;Produit"))
        rows = text.strip().splitlines()
        self.assertEqual(len(rows), 3)
        self.assertIn(";Vente;Crème;", rows[2] + rows[1])
        self.assertIn(";-2;", text)
        self.assertIn("Para El Amen", text)

    def test_only_admin_adjusts(self):
        v = APIClient()
        v.force_authenticate(get_user_model().objects.create_user("rim", password=PASSWORD))
        r = v.post("/api/movements/", {"product": self.p.id, "quantity": -1, "reason": "damaged"}, format="json")
        self.assertEqual(r.status_code, 403)


class ProductTests(LoggedIn):
    def test_status_and_filters(self):
        out = make_product(name="Vide")
        low = make_product(name="Bas")
        ok = make_product(name="Plein")
        add_lot(low, "L", 3, 300)
        add_lot(ok, "O", 30, 300)
        ids = lambda s: {p["id"] for p in self.api.get(f"/api/products/?status={s}").data}
        self.assertEqual(ids("out"), {out.id})
        self.assertEqual(ids("low"), {low.id})
        self.assertEqual(ids("ok"), {ok.id})
        self.assertEqual(len(self.api.get("/api/products/?q=plein").data), 1)

    def test_min_cannot_exceed_max(self):
        cat = Category.objects.create(name="C")
        r = self.api.post("/api/products/", {"name": "X", "barcode": "1", "category": cat.id,
                                             "min_stock": 50, "max_stock": 10}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_delete_archives_when_history_exists(self):
        p = make_product()
        add_lot(p, "A", 5, 300)
        sell(self.api, p, 1)
        self.assertEqual(self.api.delete(f"/api/products/{p.id}/").data, {"archived": True})
        p.refresh_from_db()
        self.assertFalse(p.is_active)

    def test_delete_removes_product_without_history(self):
        p = make_product()
        self.assertEqual(self.api.delete(f"/api/products/{p.id}/").status_code, 204)
        self.assertFalse(Product.objects.filter(id=p.id).exists())


class ImageTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()
        self.p = make_product()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def png(self, size=(1600, 1000)):
        b = io.BytesIO()
        Image.new("RGB", size, (30, 120, 80)).save(b, "PNG")
        return SimpleUploadedFile("photo.png", b.getvalue(), "image/png")

    def test_huge_image_rejected_before_decoding(self):
        with mock.patch("stock.images.MAX_PIXELS", 1000):
            r = self.api.post(f"/api/products/{self.p.id}/image/", {"image": self.png()}, format="multipart")
        self.assertEqual(r.status_code, 400)
        self.assertIn("mégapixels", str(r.data))

    def test_upload_is_resized_to_webp(self):
        r = self.api.post(f"/api/products/{self.p.id}/image/", {"image": self.png()}, format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        self.p.refresh_from_db()
        img = Image.open(self.p.image.path)
        self.assertEqual(img.format, "WEBP")
        self.assertLessEqual(max(img.size), 800)

    def test_fake_image_rejected(self):
        bad = SimpleUploadedFile("x.png", b"<script>alert(1)</script>", "image/png")
        r = self.api.post(f"/api/products/{self.p.id}/image/", {"image": bad}, format="multipart")
        self.assertEqual(r.status_code, 400)

    def test_replace_and_delete_clean_up_files(self):
        self.api.post(f"/api/products/{self.p.id}/image/", {"image": self.png()}, format="multipart")
        self.api.post(f"/api/products/{self.p.id}/image/", {"image": self.png()}, format="multipart")
        self.assertEqual(len(list(Path(self.media).rglob("*.webp"))), 1)
        self.api.delete(f"/api/products/{self.p.id}/image/")
        self.assertEqual(len(list(Path(self.media).rglob("*.webp"))), 0)


class DashboardTests(LoggedIn):
    def test_kpis(self):
        empty = make_product(name="Vide")
        full = make_product(name="Plein")
        add_lot(full, "A", 20, 30)  # expire sous 90 j
        r = self.api.get("/api/dashboard/")
        self.assertEqual(r.status_code, 200)
        k = r.data["kpis"]
        self.assertEqual((k["products"], k["out"], k["expiring_lots"]), (2, 1, 1))
        self.assertEqual(k["stock_value"], 200.0)
        self.assertEqual(len(r.data["monthly"]), 6)
        self.assertTrue(r.data["monthly"][-1]["partial"])
        self.assertIn(empty.id, [a["product_id"] for a in r.data["attention"]])


class BackupTests(LoggedIn):
    def test_backup_and_restore_round_trip(self):
        tmp = Path(tempfile.mkdtemp())
        media = tmp / "media"
        (media / "products").mkdir(parents=True)
        (media / "products" / "a.webp").write_bytes(b"img")
        try:
            with override_settings(MEDIA_ROOT=media):
                p = make_product(name="Sauvé")
                add_lot(p, "A", 7, 200)
                call_command("backup", dir=str(tmp / "bk"), keep=2, stdout=io.StringIO())
                archive = next((tmp / "bk").glob("*.zip"))
                with zipfile.ZipFile(archive) as zf:
                    self.assertIn("media/products/a.webp", zf.namelist())

                Product.objects.all().delete()
                shutil.rmtree(media)
                call_command("restore", str(archive), yes=True, stdout=io.StringIO())

                self.assertEqual(Product.objects.get().name, "Sauvé")
                self.assertEqual(Product.objects.get().quantity, 7)
                self.assertTrue(get_user_model().objects.filter(username="pharmacien").exists())
                self.assertEqual((media / "products" / "a.webp").read_bytes(), b"img")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_restore_requires_confirmation(self):
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command("restore", "nope.zip")


class FrontendTests(TestCase):
    def test_app_page_sends_content_security_policy(self):
        dist = Path(tempfile.mkdtemp())
        (dist / "index.html").write_text("<!doctype html><div id=root></div>")
        try:
            with override_settings(FRONTEND_DIST=dist):
                r = self.client.get("/produits")
            self.assertEqual(r.status_code, 200)
            csp = r["Content-Security-Policy"]
            self.assertIn("script-src 'self'", csp)
            self.assertIn("frame-ancestors 'none'", csp)
            r.close()
        finally:
            shutil.rmtree(dist, ignore_errors=True)


class InvoiceTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.a = make_product(name="Crème A", sale_price=Decimal("20"))
        self.b = make_product(name="Gel B", sale_price=Decimal("12.500"))
        self.a_soon = add_lot(self.a, "A1", 3, 20)
        self.a_late = add_lot(self.a, "A2", 10, 300)
        self.b_lot = add_lot(self.b, "B1", 4, 200)

    def invoice(self, lines, **extra):
        return self.api.post("/api/invoices/", {"lines": lines, **extra}, format="json")

    def test_invoice_sells_each_line_fefo_and_totals_ttc(self):
        client = Client.objects.create(first_name="Amel", last_name="Ben Salah")
        r = self.invoice([{"product": self.a.id, "quantity": 5}, {"product": self.b.id, "quantity": 2, "unit_price": "11"}],
                         client=client.id)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["number"], f"F{timezone.localdate().year}-0001")
        self.assertEqual(Decimal(r.data["total"]), Decimal("122"))  # 5 × 20 (prix du produit) + 2 × 11 (prix saisi)
        for lot, left in ((self.a_soon, 0), (self.a_late, 8), (self.b_lot, 2)):
            lot.refresh_from_db()
            self.assertEqual(lot.quantity, left)
        self.assertEqual(StockMovement.objects.filter(invoice_id=r.data["id"], type="SALE").count(), 3)

    def test_numbers_follow_each_other(self):
        self.invoice([{"product": self.a.id, "quantity": 1}])
        r = self.invoice([{"product": self.a.id, "quantity": 1}])
        self.assertTrue(r.data["number"].endswith("-0002"))

    def test_one_bad_line_cancels_the_whole_invoice(self):
        r = self.invoice([{"product": self.a.id, "quantity": 2}, {"product": self.b.id, "quantity": 9}])
        self.assertEqual(r.status_code, 400)
        self.assertIn("Ligne 2", str(r.data["lines"]))
        self.assertIn("Stock insuffisant", str(r.data["lines"]))
        self.a_soon.refresh_from_db()
        self.assertEqual(self.a_soon.quantity, 3)  # la ligne 1 n'a rien sorti
        self.assertFalse(StockMovement.objects.exists())
        self.assertFalse(Invoice.objects.exists())

    def test_empty_invoice_rejected(self):
        self.assertEqual(self.invoice([]).status_code, 400)

    def test_cancel_puts_stock_back_once_and_leaves_revenue(self):
        r = self.invoice([{"product": self.a.id, "quantity": 5}])
        url = f"/api/invoices/{r.data['id']}/cancel/"
        c = self.api.post(url)
        self.assertEqual(c.status_code, 200, c.data)
        self.assertIsNotNone(c.data["cancelled_at"])
        self.a_soon.refresh_from_db()
        self.a_late.refresh_from_db()
        self.assertEqual((self.a_soon.quantity, self.a_late.quantity), (3, 10))
        self.assertEqual(self.api.post(url).status_code, 400)  # pas deux fois
        self.assertEqual(self.api.get("/api/dashboard/").data["revenue_trend"]["current"], 0)



class FiscalTests(TestCase):
    def test_matricule_fiscal_normalized_and_formatted(self):
        from .fiscal import format_mf, normalize_mf
        self.assertEqual(normalize_mf("0000120/h/p/m/000"), "0000120HPM000")
        self.assertEqual(normalize_mf(" 0000120HPM000 "), "0000120HPM000")
        self.assertEqual(format_mf("0000120HPM000"), "0000120/H/P/M/000")
        self.assertEqual(normalize_mf(""), "")

    def test_matricule_fiscal_rejects_bad_formats(self):
        from rest_framework.exceptions import ValidationError
        from .fiscal import normalize_mf
        for bad in ("000012/H/P/M/000",   # 6 chiffres
                    "0000120/I/P/M/000",  # lettre clé interdite (I)
                    "0000120/O/P/M/000",  # lettre clé interdite (O)
                    "0000120/U/P/M/000",  # lettre clé interdite (U)
                    "0000120/H/X/M/000",  # code TVA inconnu
                    "0000120/H/P/Z/000",  # catégorie inconnue
                    "0000120/H/P/M/00",   # établissement sur 2 chiffres
                    "0000120HPM0001"):    # 14 caractères
            with self.assertRaises(ValidationError, msg=bad):
                normalize_mf(bad)

    def test_tax_breakdown_adds_up_to_ttc(self):
        from .fiscal import tax_breakdown
        rows, total = tax_breakdown([(Decimal("54.900"), 19), (Decimal("32.500"), 19), (Decimal("10.000"), 7)])
        self.assertEqual(total["ttc"], Decimal("97.400"))
        self.assertEqual(total["ht"] + total["tva"], total["ttc"])
        self.assertEqual([r["rate"] for r in rows], [Decimal("7"), Decimal("19")])
        self.assertEqual(rows[1]["ht"], Decimal("73.445"))  # 87,400 / 1,19


class ClientTests(LoggedIn):
    def test_numbers_are_sequential_and_unique(self):
        a = self.api.post("/api/clients/", {"first_name": "Amel", "last_name": "Ben Salah"}, format="json")
        b = self.api.post("/api/clients/", {"first_name": "Sami", "last_name": "Trabelsi"}, format="json")
        self.assertEqual(a.status_code, 201, a.data)
        na, nb = int(a.data["number"][4:]), int(b.data["number"][4:])
        self.assertRegex(a.data["number"], r"^CLT-\d{5}$")
        self.assertEqual(nb, na + 1)
        self.assertEqual(a.data["full_name"], "Amel Ben Salah")

    def test_matricule_fiscal_validated_and_stored_normalized(self):
        r = self.api.post("/api/clients/", {"first_name": "Société", "last_name": "Beauté SARL",
                                            "matricule_fiscal": "1234567a/p/m/000"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["matricule_fiscal"], "1234567/A/P/M/000")
        self.assertEqual(Client.objects.get(pk=r.data["id"]).matricule_fiscal, "1234567APM000")
        bad = self.api.post("/api/clients/", {"first_name": "X", "last_name": "Y", "matricule_fiscal": "123"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("matricule_fiscal", bad.data)

    def test_full_name_required(self):
        r = self.api.post("/api/clients/", {"first_name": "Amel"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("last_name", r.data)


class CompanySettingsTests(LoggedIn):
    def test_admin_edits_settings_with_validated_matricule(self):
        r = self.api.patch("/api/settings/", {"name": "Mimosa Para", "matricule_fiscal": "0000120HPM000"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["matricule_fiscal"], "0000120/H/P/M/000")
        self.assertEqual(CompanySettings.load().matricule_fiscal, "0000120HPM000")
        self.assertEqual(self.api.patch("/api/settings/", {"matricule_fiscal": "0000120/I/P/M/000"}, format="json").status_code, 400)


class SellingMarginTests(LoggedIn):
    """La marge se saisit dans la fiche produit (pas dans les paramètres) et fixe le prix de vente."""

    def setUp(self):
        super().setUp()
        self.cat = Category.objects.create(name="C")

    def create(self, **extra):
        body = {"name": "X", "barcode": f"9{Product.objects.count()}", "category": self.cat.id, **extra}
        return self.api.post("/api/products/", body, format="json")

    def test_margin_sets_the_sale_price_of_a_new_product(self):
        r = self.create(purchase_price="12.000", marge_vente="25.5")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Decimal(r.data["sale_price"]), Decimal("15.060"))  # 12 × 1,255
        self.assertNotIn("marge_vente", r.data)

    def test_margin_is_validated_in_french(self):
        for bad in (-1, 200.5, 201, "abc", None):
            r = self.create(purchase_price="10", marge_vente=bad)
            self.assertEqual(r.status_code, 400, bad)
            self.assertEqual(r.data["marge_vente"], ["La marge de vente doit être un nombre entre 0 et 200 %."], bad)
        self.assertEqual(self.create(purchase_price="10", marge_vente=0).status_code, 201)
        self.assertEqual(self.create(purchase_price="10", marge_vente=200).status_code, 201)

    def test_explicit_sale_price_is_kept(self):
        r = self.create(purchase_price="12", marge_vente="25.5", sale_price="20")
        self.assertEqual(Decimal(r.data["sale_price"]), Decimal("20"))

    def test_no_margin_is_remembered_between_products(self):
        self.create(purchase_price="10", marge_vente="45")
        # produit suivant sans marge ni prix de vente : rien n'est calculé à la place de l'utilisateur
        r = self.create(purchase_price="20")
        self.assertEqual(Decimal(r.data["sale_price"]), Decimal("0"))
        # chaque produit a sa propre marge
        self.assertEqual(Decimal(self.create(purchase_price="20", marge_vente="10").data["sale_price"]), Decimal("22.000"))
        self.assertEqual(Decimal(self.create(purchase_price="20", marge_vente="100").data["sale_price"]), Decimal("40.000"))

    def test_margin_on_an_existing_product_reprices_only_that_product(self):
        a = make_product(name="A", purchase_price=Decimal("10"), sale_price=Decimal("99"))
        b = make_product(name="B", purchase_price=Decimal("10"), sale_price=Decimal("99"))
        r = self.api.patch(f"/api/products/{a.id}/", {"marge_vente": "40"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertEqual((a.sale_price, b.sale_price), (Decimal("14.000"), Decimal("99")))
        h = PriceHistory.objects.get(product=a)
        self.assertEqual((h.field, h.old_price, h.new_price, h.user), (PriceHistory.SALE, Decimal("99"), Decimal("14"), self.user))

    def test_changing_purchase_price_alone_keeps_the_sale_price(self):
        p = make_product(purchase_price=Decimal("10"), sale_price=Decimal("13"))
        r = self.api.patch(f"/api/products/{p.id}/", {"purchase_price": "20"}, format="json")
        self.assertEqual(Decimal(r.data["sale_price"]), Decimal("13"))
        # purchase + margin together : le prix suit le nouveau prix d'achat
        r = self.api.patch(f"/api/products/{p.id}/", {"purchase_price": "20", "marge_vente": "50"}, format="json")
        self.assertEqual(Decimal(r.data["sale_price"]), Decimal("30.000"))

    def test_margin_is_not_a_setting(self):
        self.assertNotIn("marge_vente", self.api.get("/api/settings/").data)
        self.assertEqual(self.api.get("/api/settings/margin/").status_code, 404)


class EntriesExitsReportTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.partner = PartnerParapharmacy.objects.create(name="Para El Amen")
        self.p = make_product(name="Crème")
        add_lot(self.p, "L1", 20, 300)
        self.move(product=self.p.id, quantity=4, reason="inventory")          # entrée (ajustement +)
        self.move(product=self.p.id, quantity=-1, reason="damaged")           # sortie (ajustement −)
        sell(self.api, self.p, 2)                                             # sortie : vente 2 × 15
        self.api.post("/api/loans/", {"direction": "OUT", "partner": self.partner.id,
                                      "lines": [{"product": self.p.id, "quantity": 3}]}, format="json")  # sortie 3 × 10
        self.today = timezone.localdate().isoformat()

    def test_direction_filter_and_field(self):
        get = lambda d: self.api.get(f"/api/movements/?direction={d}").data
        self.assertEqual({m["direction"] for m in get("entree")}, {"entree"})
        self.assertEqual(sorted(m["quantity"] for m in get("entree")), [4])
        self.assertEqual(sorted(m["quantity"] for m in get("sortie")), [-3, -2, -1])
        self.assertEqual(self.api.get("/api/movements/?direction=autre").status_code, 400)

    def test_report_splits_entries_and_exits_with_totals(self):
        r = self.api.get(f"/api/movements/report/?date_from={self.today}&date_to={self.today}")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(len(r.data["entries"]), 1)
        self.assertEqual(len(r.data["exits"]), 3)
        self.assertEqual(r.data["totals"]["entries"]["units"], 4)
        self.assertEqual(r.data["totals"]["exits"]["units"], 6)  # 1 + 2 + 3, quantités en valeur absolue
        sale = next(x for x in r.data["exits"] if x["type_label"] == "Vente")
        self.assertEqual((sale["product"], sale["quantity"], Decimal(sale["unit_price"]), Decimal(sale["amount"])),
                         ("Crème", 2, Decimal("15"), Decimal("30")))
        self.assertEqual(r.data["company"]["name"], "Mimosa Para")
        self.assertFalse(r.data["truncated"])

    def test_report_period_is_checked_and_empty_period_is_empty(self):
        y = (timezone.localdate() - timedelta(days=2)).isoformat()
        empty = self.api.get(f"/api/movements/report/?date_from={y}&date_to={y}").data
        self.assertEqual((empty["entries"], empty["exits"]), ([], []))
        self.assertEqual(self.api.get(f"/api/movements/report/?date_from={self.today}&date_to={y}").status_code, 400)
        self.assertEqual(self.api.get("/api/movements/report/").status_code, 400)


class ReceiptDocumentTests(LoggedIn):
    """Réception d'un BL ou d'une facture : prix du papier, totaux, timbre fiscal, contrôle du net à payer."""

    def setUp(self):
        super().setUp()
        self.supplier = Supplier.objects.create(name="Centrale Nord")
        self.p = make_product(name="Crème A", purchase_price=Decimal("10"), tva_rate=Decimal("19"))
        self.q = make_product(name="Gel B", purchase_price=Decimal("4"), tva_rate=Decimal("7"))
        self.exp = (timezone.localdate() + timedelta(days=500)).isoformat()

    def post(self, **extra):
        body = {"supplier": self.supplier.id, "lines": [
            {"product": self.p.id, "quantity": 10, "expiry_date": self.exp},
            {"product": self.q.id, "quantity": 5, "unit_price": "3.500", "expiry_date": self.exp}], **extra}
        return self.api.post("/api/receipts/", body, format="json")

    def test_bl_prices_default_from_product_and_can_be_changed(self):
        r = self.post(supplier_ref="BL-4471")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["doc_type"], "BL")
        self.assertEqual(r.data["supplier_ref"], "BL-4471")
        lines = r.data["lines"]
        self.assertEqual((Decimal(lines[0]["unit_price"]), Decimal(lines[0]["tva_rate"])), (Decimal("10"), Decimal("19")))
        self.assertEqual(Decimal(lines[1]["unit_price"]), Decimal("3.5"))  # prix du papier, pas celui de la fiche
        t = r.data["totals"]  # HT 100 + 17,5 ; TVA 19 + 1,225
        self.assertEqual((Decimal(t["total_ht"]), Decimal(t["total_tva"])), (Decimal("117.5"), Decimal("20.225")))
        self.assertEqual(Decimal(r.data["timbre"]), 0)  # un BL n'a pas de timbre
        self.assertEqual(Decimal(t["total_ttc"]), Decimal("137.725"))
        self.assertIsNone(t["gap"])

    def test_invoice_adds_the_timbre_from_settings_and_checks_the_paper_total(self):
        CompanySettings.objects.update_or_create(pk=1, defaults={"timbre_fiscal": Decimal("1.000")})
        r = self.post(doc_type="FACTURE", supplier_ref="FA-12", paper_total="138.725",
                      due_date=(timezone.localdate() + timedelta(days=60)).isoformat())
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Decimal(r.data["timbre"]), Decimal("1"))
        self.assertEqual(Decimal(r.data["totals"]["total_ttc"]), Decimal("138.725"))
        self.assertTrue(r.data["totals"]["matches"])
        wrong = self.api.patch(f"/api/receipts/{r.data['id']}/", {"paper_total": "140"}, format="json")
        self.assertEqual(Decimal(wrong.data["totals"]["gap"]), Decimal("1.275"))
        self.assertFalse(wrong.data["totals"]["matches"])
        back = self.api.patch(f"/api/receipts/{r.data['id']}/", {"doc_type": "BL"}, format="json")
        self.assertEqual(Decimal(back.data["timbre"]), 0)  # redevenu BL : plus de timbre

    def test_invoice_needs_a_supplier_and_due_date_after_document_date(self):
        no_sup = self.api.post("/api/receipts/", {"doc_type": "FACTURE", "lines": [
            {"product": self.p.id, "quantity": 1, "expiry_date": self.exp}]}, format="json")
        self.assertEqual(no_sup.status_code, 400)
        self.assertIn("fournisseur", str(no_sup.data))
        bad_due = self.post(due_date=(timezone.localdate() - timedelta(days=3)).isoformat())
        self.assertEqual(bad_due.status_code, 400)
        self.assertIn("échéance", str(bad_due.data))

    def test_validation_uses_the_paper_price_for_the_stock_entry(self):
        r = self.post()
        self.assertEqual(self.api.post(f"/api/receipts/{r.data['id']}/validate/").status_code, 200)
        move = StockMovement.objects.get(receipt_id=r.data["id"], product=self.q)
        self.assertEqual(move.unit_price, Decimal("3.5"))
        self.assertTrue(AuditLog.objects.filter(action="receipt_validated", changes__total_ttc="137.725").exists())

    def test_seller_reads_the_timbre_and_admin_sets_it(self):
        CompanySettings.objects.update_or_create(pk=1, defaults={"timbre_fiscal": Decimal("1.000")})
        seller = get_user_model().objects.create_user("vendeuse", password=PASSWORD)
        c = APIClient()
        c.force_authenticate(seller)
        self.assertEqual(Decimal(c.get("/api/receipts/defaults/").data["timbre_fiscal"]), Decimal("1"))
        self.assertEqual(self.api.patch("/api/settings/", {"timbre_fiscal": "0.600"}, format="json").status_code, 200)
        self.assertEqual(Decimal(c.get("/api/receipts/defaults/").data["timbre_fiscal"]), Decimal("0.6"))
        self.assertEqual(self.api.patch("/api/settings/", {"timbre_fiscal": "-1"}, format="json").status_code, 400)


class SupplierInvoiceTests(LoggedIn):
    """Facture fournisseur (admin) : regroupe des bons validés et compare au total du papier."""

    def setUp(self):
        super().setUp()
        self.supplier = Supplier.objects.create(name="Centrale Nord")
        self.other = Supplier.objects.create(name="Atlas Dermo")
        self.p = make_product(name="Crème A", purchase_price=Decimal("10"))
        self.exp = (timezone.localdate() + timedelta(days=500)).isoformat()

    def validated_receipt(self, qty, supplier=None):
        r = self.api.post("/api/receipts/", {"supplier": (supplier or self.supplier).id,
                                             "lines": [{"product": self.p.id, "quantity": qty, "expiry_date": self.exp}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.api.post(f"/api/receipts/{r.data['id']}/validate/").status_code, 200)
        return r.data["id"]

    def invoice(self, ids, total="179.500", api=None, **extra):
        body = {"supplier": self.supplier.id, "number": "F-218426", "paper_total": total, "receipt_ids": ids, **extra}
        return (api or self.api).post("/api/supplier-invoices/", body, format="json")

    def test_groups_receipts_and_matches_paper_total(self):
        a, b = self.validated_receipt(10), self.validated_receipt(5)  # 119 + 59,5 TTC, + 1 de timbre
        r = self.invoice([a, b], due_date=(timezone.localdate() + timedelta(days=60)).isoformat())
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Decimal(r.data["total_ht"]), Decimal("150"))
        self.assertEqual(Decimal(r.data["timbre"]), Decimal("1"))
        self.assertEqual(Decimal(r.data["computed_total"]), Decimal("179.5"))
        self.assertEqual(Decimal(r.data["gap"]), 0)
        self.assertTrue(r.data["matches"])
        self.assertEqual({x["id"] for x in r.data["receipts"]}, {a, b})
        self.assertEqual(Receipt.objects.filter(supplier_invoice_id=r.data["id"]).count(), 2)
        self.assertTrue(AuditLog.objects.filter(action="supplier_invoice").exists())

    def test_gap_is_shown_but_does_not_block(self):
        a = self.validated_receipt(10)
        r = self.invoice([a], total="132.500")  # 119 + 1 de timbre = 120
        self.assertEqual(r.status_code, 201, r.data)
        self.assertFalse(r.data["matches"])
        self.assertEqual(Decimal(r.data["gap"]), Decimal("12.5"))

    def test_candidates_lists_only_validated_uninvoiced_receipts_of_the_supplier(self):
        a = self.validated_receipt(10)
        self.validated_receipt(3, supplier=self.other)
        draft = self.api.post("/api/receipts/", {"supplier": self.supplier.id,
                              "lines": [{"product": self.p.id, "quantity": 1, "expiry_date": self.exp}]}, format="json").data["id"]
        done = self.validated_receipt(2)
        self.assertEqual(self.invoice([done], total="20").status_code, 201)
        got = self.api.get(f"/api/supplier-invoices/candidates/?supplier={self.supplier.id}")
        self.assertEqual([x["id"] for x in got.data], [a])
        self.assertNotIn(draft, [x["id"] for x in got.data])
        self.assertEqual(Decimal(got.data[0]["total"]), Decimal("119"))
        self.assertEqual(self.api.get("/api/supplier-invoices/candidates/").status_code, 400)

    def test_refuses_wrong_supplier_draft_double_invoicing_and_duplicate_number(self):
        a = self.validated_receipt(10)
        foreign = self.validated_receipt(4, supplier=self.other)
        self.assertEqual(self.invoice([foreign]).status_code, 400)
        draft = self.api.post("/api/receipts/", {"supplier": self.supplier.id,
                              "lines": [{"product": self.p.id, "quantity": 1, "expiry_date": self.exp}]}, format="json").data["id"]
        self.assertEqual(self.invoice([draft]).status_code, 400)
        self.assertEqual(self.invoice([]).status_code, 400)
        self.assertEqual(self.invoice([a], total="120").status_code, 201)
        again = self.invoice([a], number="F-2")
        self.assertEqual(again.status_code, 400)
        self.assertIn("déjà sur une facture", str(again.data))
        b = self.validated_receipt(1)
        dup = self.invoice([b], total="10")
        self.assertEqual(dup.status_code, 400)
        self.assertIn("déjà saisie", str(dup.data))
        self.assertEqual(SupplierInvoice.objects.count(), 1)

    def test_deleting_an_invoice_frees_its_receipts(self):
        a = self.validated_receipt(10)
        inv = self.invoice([a], total="120").data["id"]
        self.assertEqual(self.api.delete(f"/api/supplier-invoices/{inv}/").status_code, 204)
        self.assertIsNone(Receipt.objects.get(pk=a).supplier_invoice_id)
        self.assertEqual(len(self.api.get(f"/api/supplier-invoices/candidates/?supplier={self.supplier.id}").data), 1)

    def test_months_summary_and_direct_invoices_are_not_grouped(self):
        old = self.validated_receipt(10)
        Receipt.objects.filter(pk=old).update(date=timezone.localdate().replace(day=1) - timedelta(days=1))  # mois dernier
        self.validated_receipt(5)
        self.validated_receipt(1)
        direct = self.api.post("/api/receipts/", {"supplier": self.supplier.id, "doc_type": "FACTURE", "supplier_ref": "FA-9",
                               "lines": [{"product": self.p.id, "quantity": 2, "expiry_date": self.exp}]}, format="json")
        self.assertEqual(direct.status_code, 201, direct.data)
        self.api.post(f"/api/receipts/{direct.data['id']}/validate/")
        today = timezone.localdate()
        last = today.replace(day=1) - timedelta(days=1)
        data = self.api.get(f"/api/supplier-invoices/months/?supplier={self.supplier.id}&year={today.year}").data
        self.assertEqual(len(data["months"]), 12)
        self.assertEqual(data["months"][today.month - 1]["count"], 2)  # la facture directe n'y est pas
        self.assertEqual(Decimal(data["months"][today.month - 1]["total"]), Decimal("71.4"))
        old_year = self.api.get(f"/api/supplier-invoices/months/?supplier={self.supplier.id}&year={last.year}").data
        self.assertEqual(old_year["months"][last.month - 1]["count"], 1)
        self.assertEqual(Decimal(old_year["months"][last.month - 1]["total"]), Decimal("119"))
        self.assertIn(last.year, data["years"])
        self.assertEqual(self.api.get(f"/api/supplier-invoices/months/?supplier={self.supplier.id}&year=1990").status_code, 400)
        cands = self.api.get(f"/api/supplier-invoices/candidates/?supplier={self.supplier.id}").data
        self.assertNotIn(direct.data["id"], [c["id"] for c in cands])
        refused = self.invoice([direct.data["id"]])
        self.assertEqual(refused.status_code, 400)
        self.assertIn("seuls les bons de livraison", str(refused.data))
        self.assertEqual(self.api.get("/api/supplier-invoices/months/").status_code, 400)

    def test_products_of_the_period_are_summed_per_product(self):
        q = make_product(name="Gel B", purchase_price=Decimal("4"))
        a = self.validated_receipt(10)
        b = self.api.post("/api/receipts/", {"supplier": self.supplier.id, "supplier_ref": "BL-2", "lines": [
            {"product": self.p.id, "quantity": 5, "unit_price": "10", "discount": "10", "expiry_date": self.exp},
            {"product": q.id, "quantity": 3, "expiry_date": self.exp}]}, format="json").data["id"]
        self.api.post(f"/api/receipts/{b}/validate/")
        old = self.validated_receipt(7)  # hors période
        Receipt.objects.filter(pk=old).update(date=timezone.localdate() - timedelta(days=40))
        self.validated_receipt(4, supplier=self.other)  # autre fournisseur
        today = timezone.localdate()
        url = (f"/api/supplier-invoices/products/?supplier={self.supplier.id}"
               f"&date_from={(today - timedelta(days=5)).isoformat()}&date_to={today.isoformat()}")
        rows = {r["name"]: r for r in self.api.get(url).data}
        self.assertEqual(set(rows), {"Crème A", "Gel B"})
        self.assertEqual(rows["Crème A"]["quantity"], 15)
        self.assertEqual(Decimal(rows["Crème A"]["total_ht"]), Decimal("145"))  # 10 × 10 + 5 × 9
        self.assertEqual(len(rows["Crème A"]["bl"]), 2)
        self.assertIn("BL-2", rows["Crème A"]["bl"])
        self.assertEqual(rows["Gel B"]["quantity"], 3)
        self.assertEqual(Decimal(rows["Gel B"]["total_ht"]), Decimal("12"))
        self.assertEqual(self.invoice([a], total="120").status_code, 201)  # facturé : sort de la liste
        self.assertEqual(self.api.get(url).data[0]["quantity"], 5)
        self.assertEqual(self.api.get("/api/supplier-invoices/products/").status_code, 400)

    def test_entry_screen_lists_supplier_products_of_the_period_for_the_seller_too(self):
        a = self.validated_receipt(10)
        self.invoice([a], total="120")  # même facturé, il reste dans ce que le fournisseur a livré
        r = self.api.post("/api/receipts/", {"supplier": self.supplier.id, "lines": [
            {"product": self.p.id, "quantity": 2, "unit_price": "12", "tva_rate": "7", "discount": "5", "expiry_date": self.exp}]}, format="json")
        self.api.post(f"/api/receipts/{r.data['id']}/validate/")
        self.api.post("/api/receipts/", {"supplier": self.supplier.id,  # brouillon : ne compte pas
                      "lines": [{"product": self.p.id, "quantity": 50, "expiry_date": self.exp}]}, format="json")
        self.validated_receipt(4, supplier=self.other)
        seller = get_user_model().objects.create_user("vendeuse", password=PASSWORD)
        c = APIClient()
        c.force_authenticate(seller)
        today = timezone.localdate().isoformat()
        got = c.get(f"/api/receipts/supplier-products/?supplier={self.supplier.id}&date_from={today}&date_to={today}")
        self.assertEqual(got.status_code, 200)
        self.assertEqual(len(got.data), 1)
        row = got.data[0]
        self.assertEqual(row["quantity"], 12)
        self.assertEqual(Decimal(row["total_ht"]), Decimal("122.8"))  # 100 + 2 × 12 × 0,95
        self.assertEqual((Decimal(row["unit_price"]), Decimal(row["tva_rate"]), Decimal(row["discount"])), (Decimal("12"), Decimal("7"), Decimal("5")))
        old = (timezone.localdate() - timedelta(days=3)).isoformat()
        self.assertEqual(c.get(f"/api/receipts/supplier-products/?supplier={self.supplier.id}&date_to={old}").data, [])
        self.assertEqual(c.get("/api/receipts/supplier-products/").status_code, 400)

    def test_admin_only(self):
        a = self.validated_receipt(10)
        seller = get_user_model().objects.create_user("vendeuse", password=PASSWORD)
        c = APIClient()
        c.force_authenticate(seller)
        self.assertEqual(c.get("/api/supplier-invoices/").status_code, 403)
        self.assertEqual(c.get(f"/api/supplier-invoices/candidates/?supplier={self.supplier.id}").status_code, 403)
        self.assertEqual(c.get(f"/api/supplier-invoices/months/?supplier={self.supplier.id}").status_code, 403)
        self.assertEqual(c.get(f"/api/supplier-invoices/products/?supplier={self.supplier.id}").status_code, 403)
        self.assertEqual(self.invoice([a], api=c).status_code, 403)
        self.assertEqual(SupplierInvoice.objects.count(), 0)
        anon = APIClient()
        self.assertIn(anon.get("/api/supplier-invoices/").status_code, (401, 403))


class InvoiceDocumentTests(LoggedIn):
    def setUp(self):
        super().setUp()
        settings_obj = CompanySettings.load()
        settings_obj.matricule_fiscal = "0000120HPM000"
        settings_obj.show_tva = True
        settings_obj.save()
        self.p = make_product(name="Sérum", sale_price=Decimal("59.500"), tva_rate=Decimal("19"))
        add_lot(self.p, "S1", 10, 200)
        self.client_obj = Client.objects.create(first_name="Amel", last_name="Ben Salah", matricule_fiscal="1234567APM000")

    def test_detail_has_company_client_totals_and_qr(self):
        r = self.api.post("/api/invoices/", {"client": self.client_obj.id, "lines": [{"product": self.p.id, "quantity": 2}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        d = self.api.get(f"/api/invoices/{r.data['id']}/").data
        self.assertEqual(d["company"]["matricule_fiscal"], "0000120/H/P/M/000")
        self.assertEqual(d["client"]["number"], self.client_obj.number)
        self.assertEqual(d["client"]["matricule_fiscal"], "1234567/A/P/M/000")
        self.assertEqual(d["totals"]["ttc"], "119.000")
        self.assertEqual(d["totals"]["ht"], "100.000")
        self.assertEqual(d["totals"]["tva"], "19.000")
        import json
        payload = json.loads(d["qr"]["payload"])
        self.assertEqual(payload, {"invoice": d["number"], "date": timezone.localdate().isoformat(),
                                   "client": self.client_obj.number, "name": "Amel Ben Salah",
                                   "ht": "100.000", "tva": "19.000", "ttc": "119.000", "mf": "0000120HPM000"})
        self.assertTrue(d["qr"]["image"].startswith("data:image/png;base64,"))

    def test_any_tva_rate_gives_exact_totals(self):
        other = make_product(name="Lait", sale_price=Decimal("10.550"), tva_rate=Decimal("5.5"))
        add_lot(other, "L1", 10, 200)
        r = self.api.post("/api/invoices/", {"lines": [{"product": self.p.id, "quantity": 1},
                                                        {"product": other.id, "quantity": 1}]}, format="json")
        d = self.api.get(f"/api/invoices/{r.data['id']}/").data
        rates = {row["rate"]: row for row in d["totals"]["rates"]}
        self.assertEqual(set(rates), {"5.50", "19.00"})
        self.assertEqual(rates["5.50"]["ht"], "10.000")
        self.assertEqual(rates["5.50"]["tva"], "0.550")
        self.assertEqual(d["totals"]["ttc"], "70.050")
        self.assertEqual(Decimal(d["totals"]["ht"]) + Decimal(d["totals"]["tva"]), Decimal("70.050"))

    def test_line_keeps_tva_rate_of_the_day(self):
        r = self.api.post("/api/invoices/", {"lines": [{"product": self.p.id, "quantity": 1}]}, format="json")
        self.p.tva_rate = Decimal("7")
        self.p.save()
        d = self.api.get(f"/api/invoices/{r.data['id']}/").data
        self.assertEqual(d["lines"][0]["tva_rate"], "19.00")
        self.assertIsNone(d["client"])
        self.assertEqual(json_loads(d["qr"]["payload"])["client"], "")


def json_loads(s):
    import json
    return json.loads(s)


class RoleTests(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_superuser("admin1", "", PASSWORD)
        self.vendeuse = User.objects.create_user("vendeuse1", password=PASSWORD, first_name="Rim")
        self.a = APIClient()
        self.a.force_authenticate(self.admin)
        self.v = APIClient()
        self.v.force_authenticate(self.vendeuse)
        self.p = make_product(purchase_price=Decimal("10"), sale_price=Decimal("15"))
        add_lot(self.p, "L1", 10, 200)

    def test_me_reports_role(self):
        self.assertEqual(self.v.get("/api/auth/me/").data["role"], "vendeuse")
        self.assertEqual(self.a.get("/api/auth/me/").data["role"], "admin")

    def test_vendeuse_gets_403_on_admin_actions(self):
        inv = self.a.post("/api/invoices/", {"lines": [{"product": self.p.id, "quantity": 1}]}, format="json").data
        cases = [
            ("get", "/api/users/", None),
            ("post", "/api/users/", {"username": "x", "role": "admin", "password": "Un-mot-de-passe-1"}),
            ("patch", f"/api/users/{self.vendeuse.id}/", {"role": "admin"}),
            ("get", "/api/settings/", None),
            ("patch", "/api/settings/", {"name": "Autre"}),
            ("delete", f"/api/products/{self.p.id}/", None),
            ("post", f"/api/invoices/{inv['id']}/cancel/", None),
            ("delete", f"/api/categories/{self.p.category_id}/", None),
            ("patch", f"/api/invoices/{inv['id']}/", {"note": "x"}),
            ("get", "/api/revenue/", None),
            ("get", "/api/revenue/export/", None),
        ]
        for method, url, body in cases:
            r = getattr(self.v, method)(url, body, format="json")
            self.assertEqual(r.status_code, 403, f"{method.upper()} {url}")
        self.assertTrue(Product.objects.filter(pk=self.p.pk, is_active=True).exists())
        self.assertIsNone(Invoice.objects.get(pk=inv["id"]).cancelled_at)
        self.vendeuse.refresh_from_db()
        self.assertFalse(self.vendeuse.is_superuser)

    def test_vendeuse_edits_product_and_prices_with_history(self):
        r = self.v.patch(f"/api/products/{self.p.id}/", {"name": "Crème riche", "description": "Peaux sèches",
                                                        "purchase_price": "11.000", "sale_price": "16.500"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        rows = {h.field: h for h in PriceHistory.objects.filter(product=self.p)}
        self.assertEqual((rows["purchase_price"].old_price, rows["purchase_price"].new_price), (Decimal("10"), Decimal("11")))
        self.assertEqual((rows["sale_price"].old_price, rows["sale_price"].new_price), (Decimal("15"), Decimal("16.5")))
        self.assertEqual(rows["sale_price"].user, self.vendeuse)
        hist = self.v.get(f"/api/products/{self.p.id}/price-history/").data
        self.assertEqual(len(hist), 2)
        # Même prix renvoyé : aucune ligne de plus
        self.v.patch(f"/api/products/{self.p.id}/", {"sale_price": "16.500"}, format="json")
        self.assertEqual(PriceHistory.objects.filter(product=self.p).count(), 2)

    def test_vendeuse_and_admin_set_any_tva_rate(self):
        r = self.v.patch(f"/api/products/{self.p.id}/", {"tva_rate": "5.5"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["tva_rate"], "5.50")
        self.assertEqual(self.a.patch(f"/api/products/{self.p.id}/", {"tva_rate": "18.75"}, format="json").status_code, 200)
        rows = list(PriceHistory.objects.filter(product=self.p, field=PriceHistory.TVA).order_by("id"))
        self.assertEqual([(h.old_price, h.new_price, h.user) for h in rows],
                         [(Decimal("19"), Decimal("5.5"), self.vendeuse), (Decimal("5.5"), Decimal("18.75"), self.admin)])
        for bad, word in (("-1", "négatif"), ("101", "100 %"), ("5.555", "virgule"), ("abc", "invalide")):
            r = self.v.patch(f"/api/products/{self.p.id}/", {"tva_rate": bad}, format="json")
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn(word, str(r.data["tva_rate"]))

    def test_vendeuse_cannot_archive(self):
        self.assertEqual(self.v.patch(f"/api/products/{self.p.id}/", {"is_active": False}, format="json").status_code, 403)

    def test_prices_cannot_be_negative(self):
        r = self.v.patch(f"/api/products/{self.p.id}/", {"sale_price": "-1"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("sale_price", r.data)

    def test_vendeuse_dashboard_has_no_money(self):
        d = self.v.get("/api/dashboard/").data
        self.assertFalse(d["financials"])
        self.assertNotIn("stock_value", d["kpis"])
        self.assertIsNone(d["revenue_trend"])
        self.assertTrue(all("revenue" not in m for m in d["monthly"]))
        self.assertIn("stock_value", self.a.get("/api/dashboard/").data["kpis"])

    def test_vendeuse_can_sell(self):
        r = self.v.post("/api/invoices/", {"lines": [{"product": self.p.id, "quantity": 2}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)


class UserManagementTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = get_user_model().objects.create_superuser("admin1", "", PASSWORD)
        self.a = APIClient()
        self.a.force_authenticate(self.admin)

    def test_create_vendeuse_then_disable(self):
        r = self.a.post("/api/users/", {"username": "rim", "first_name": "Rim", "last_name": "Saidi",
                                        "role": "vendeuse", "password": "Caisse-du-matin-7"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["role"], "vendeuse")
        self.assertNotIn("password", r.data)
        self.assertTrue(self.client.login(username="rim", password="Caisse-du-matin-7"))
        self.a.patch(f"/api/users/{r.data['id']}/", {"is_active": False}, format="json")
        self.assertFalse(self.client.login(username="rim", password="Caisse-du-matin-7"))

    def test_promote_to_admin(self):
        u = get_user_model().objects.create_user("rim", password=PASSWORD)
        r = self.a.patch(f"/api/users/{u.id}/", {"role": "admin"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        u.refresh_from_db()
        self.assertTrue(u.is_superuser and u.is_staff)

    def test_weak_password_and_missing_password_rejected(self):
        r = self.a.post("/api/users/", {"username": "x", "role": "vendeuse", "password": "123"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("password", r.data)
        self.assertEqual(self.a.post("/api/users/", {"username": "y", "role": "vendeuse"}, format="json").status_code, 400)

    def test_admin_cannot_lock_themselves_out(self):
        for body in ({"role": "vendeuse"}, {"is_active": False}):
            r = self.a.patch(f"/api/users/{self.admin.id}/", body, format="json")
            self.assertEqual(r.status_code, 400, body)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_superuser and self.admin.is_active)


class AuditTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.p = make_product(purchase_price=Decimal("10"), sale_price=Decimal("15"))
        add_lot(self.p, "L1", 10, 300)

    def last(self, action):
        return AuditLog.objects.filter(action=action).latest("id")

    def test_price_change_logged_with_old_and_new(self):
        self.api.patch(f"/api/products/{self.p.id}/", {"sale_price": "17.500"}, format="json")
        log = self.last("price_change")
        self.assertEqual(log.user, self.user)
        self.assertEqual(log.changes, {"sale_price": ["15.000", "17.500"]})

    def test_settings_and_role_changes_logged(self):
        self.api.patch("/api/settings/", {"phone": "71 000 000", "loan_alert_days": 20}, format="json")
        self.assertEqual(self.last("settings_changed").changes, {"phone": ["", "71 000 000"], "loan_alert_days": [15, 20]})
        u = get_user_model().objects.create_user("rim", password=PASSWORD)
        self.api.patch(f"/api/users/{u.id}/", {"role": "admin", "password": "Nouveau-mot-de-passe-9"}, format="json")
        log = self.last("user_changed")
        self.assertEqual(log.changes["role"], ["vendeuse", "admin"])
        self.assertEqual(log.changes["password"], "réinitialisé")

    def test_stock_operations_logged(self):
        self.api.post("/api/movements/", {"product": self.p.id, "quantity": -2, "reason": "damaged"}, format="json")
        self.assertEqual(self.last("adjustment").changes["stock"], [10, 8])
        supplier = Supplier.objects.create(name="Atlas")
        exp = (timezone.localdate() + timedelta(days=300)).isoformat()
        r = self.api.post("/api/receipts/", {"supplier": supplier.id, "lines": [{"product": self.p.id, "quantity": 5, "expiry_date": exp}]}, format="json")
        self.api.post(f"/api/receipts/{r.data['id']}/validate/")
        self.assertEqual(self.last("receipt_validated").changes["units"], 5)
        partner = PartnerParapharmacy.objects.create(name="Para Nour")
        loan = self.api.post("/api/loans/", {"direction": "OUT", "partner": partner.id, "lines": [{"product": self.p.id, "quantity": 3}]}, format="json").data
        self.api.post(f"/api/loans/{loan['id']}/returns/", {"lines": [{"line": loan["lines"][0]["id"], "quantity": 1}]}, format="json")
        self.assertEqual(self.last("loan_created").changes["products"], {self.p.name: 3})
        self.assertEqual(self.last("loan_return").changes["status"], ["OPEN", "PARTIALLY_RETURNED"])

    def test_audit_is_admin_only_and_filterable(self):
        self.api.patch(f"/api/products/{self.p.id}/", {"sale_price": "16"}, format="json")
        rows = self.api.get("/api/audit/?action=price_change").data
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["action_label"], "Changement de prix")
        v = APIClient()
        v.force_authenticate(get_user_model().objects.create_user("rim", password=PASSWORD))
        self.assertEqual(v.get("/api/audit/").status_code, 403)


class SeedTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def test_seed_creates_accounts_partners_and_stock_through_a_receipt(self):
        out = io.StringIO()
        call_command("seed", stdout=out)
        User = get_user_model()
        self.assertTrue(User.objects.get(username="pharmacien").is_superuser)
        self.assertFalse(User.objects.get(username="vendeuse").is_superuser)
        self.assertEqual(PartnerParapharmacy.objects.count(), 2)
        self.assertEqual(Supplier.objects.count(), 1)
        products = Product.objects.all()
        self.assertEqual(products.count(), 5)
        self.assertTrue(all(p.image and p.quantity > 0 for p in products))
        self.assertEqual(set(StockMovement.objects.values_list("type", flat=True)), {"SUPPLIER_DELIVERY"})
        self.assertEqual(Receipt.objects.get().status, "VALIDATED")
        self.assertIn("Mot de passe", out.getvalue())
        # Deuxième passage : rien n'est dupliqué, les comptes ne sont pas touchés
        call_command("seed", stdout=io.StringIO())
        self.assertEqual((Product.objects.count(), StockMovement.objects.count(), User.objects.count()), (5, 5, 2))


class InvoiceWithoutTvaTests(LoggedIn):
    def test_qr_has_only_ttc_when_tva_is_off(self):
        self.assertFalse(CompanySettings.load().show_tva)  # réglage par défaut : sans TVA
        p = make_product(sale_price=Decimal("20"))
        add_lot(p, "L", 5, 200)
        r = self.api.post("/api/invoices/", {"lines": [{"product": p.id, "quantity": 2}]}, format="json")
        d = self.api.get(f"/api/invoices/{r.data['id']}/").data
        self.assertFalse(d["company"]["show_tva"])
        payload = json_loads(d["qr"]["payload"])
        self.assertEqual(payload["ttc"], "40.000")
        self.assertNotIn("ht", payload)
        self.assertNotIn("tva", payload)
        r = self.api.patch("/api/settings/", {"show_tva": True}, format="json")
        self.assertTrue(r.data["show_tva"])
        self.assertIn("tva", json_loads(self.api.get(f"/api/invoices/{d['id']}/").data["qr"]["payload"]))


class PasswordChangeTests(TestCase):
    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_superuser("admin1", "", PASSWORD)
        self.a = APIClient()
        self.a.force_authenticate(self.admin)

    def test_user_changes_own_password(self):
        c = APIClient()
        c.force_authenticate(self.admin)
        bad = c.post("/api/auth/password/", {"old_password": "faux", "new_password": "Nouveau-mot-2026"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("old_password", bad.data)
        weak = c.post("/api/auth/password/", {"old_password": PASSWORD, "new_password": "123"}, format="json")
        self.assertIn("new_password", weak.data)
        ok = c.post("/api/auth/password/", {"old_password": PASSWORD, "new_password": "Nouveau-mot-2026"}, format="json")
        self.assertEqual(ok.status_code, 200, ok.data)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password("Nouveau-mot-2026"))
        self.assertEqual(AuditLog.objects.filter(action="user_changed").latest("id").changes["password"], "changé par l'utilisateur")

    def test_accounts_set_by_admin_must_change_password(self):
        r = self.a.post("/api/users/", {"username": "rim", "role": "vendeuse", "password": "Caisse-du-matin-7"}, format="json")
        rim = get_user_model().objects.get(pk=r.data["id"])
        v = APIClient()
        v.force_authenticate(rim)
        self.assertTrue(v.get("/api/auth/me/").data["must_change_password"])
        v.post("/api/auth/password/", {"old_password": "Caisse-du-matin-7", "new_password": "Mon-propre-mot-9"}, format="json")
        self.assertFalse(v.get("/api/auth/me/").data["must_change_password"])
        # Réinitialisation par l'admin : de nouveau à changer
        self.a.patch(f"/api/users/{rim.id}/", {"password": "Remis-par-admin-3"}, format="json")
        self.assertTrue(UserProfile.of(rim).must_change_password)

    def test_first_launch_creates_admin_with_forced_change(self):
        get_user_model().objects.all().delete()
        call_command("premier_demarrage", stdout=io.StringIO())
        admin = get_user_model().objects.get(username="admin")
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.check_password("Mimosa-2026"))
        self.assertTrue(UserProfile.of(admin).must_change_password)
        self.assertEqual(Category.objects.count(), 7)
        call_command("premier_demarrage", stdout=io.StringIO())  # relancé : rien en double
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_api_blocked_until_password_changed(self):
        user = get_user_model().objects.create_user("rim", password="Donne-par-admin-1")
        UserProfile.objects.create(user=user, must_change_password=True)
        self.assertTrue(self.client.login(username="rim", password="Donne-par-admin-1"))
        self.assertEqual(self.client.get("/api/products/").status_code, 403)
        self.assertTrue(self.client.get("/api/auth/me/").json()["must_change_password"])
        token = self.client.cookies["csrftoken"].value if "csrftoken" in self.client.cookies else ""
        r = self.client.post("/api/auth/password/", {"old_password": "Donne-par-admin-1", "new_password": "Mon-propre-mot-9"},
                             content_type="application/json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.client.get("/api/products/").status_code, 200)


class CategoryTests(TestCase):
    """Admin et vendeuse ajoutent et renomment des catégories ; seule l'admin supprime une catégorie vide."""

    setUp = RoleTests.setUp

    def test_both_roles_add_categories(self):
        r = self.v.post("/api/categories/", {"name": "  Maquillage   minéral "}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["name"], "Maquillage minéral")
        self.assertRegex(r.data["color"], r"^#[0-9A-F]{6}$")
        self.assertEqual(self.a.post("/api/categories/", {"name": "Parfums"}, format="json").status_code, 201)
        log = AuditLog.objects.filter(action=AuditLog.CATEGORY_CHANGED).order_by("id")
        self.assertEqual([(e.user, e.changes["name"][1]) for e in log],
                         [(self.vendeuse, "Maquillage minéral"), (self.admin, "Parfums")])

    def test_duplicates_and_blank_names_are_refused(self):
        self.v.post("/api/categories/", {"name": "Parfums"}, format="json")
        r = self.v.post("/api/categories/", {"name": "parfums"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("existe déjà", str(r.data["name"]))
        self.assertEqual(self.v.post("/api/categories/", {"name": "   "}, format="json").status_code, 400)

    def test_vendeuse_renames_but_only_admin_deletes_empty_category(self):
        cat = self.v.post("/api/categories/", {"name": "Parfum"}, format="json").data
        r = self.v.patch(f"/api/categories/{cat['id']}/", {"name": "Parfums"}, format="json")
        self.assertEqual(r.data["name"], "Parfums")
        self.assertEqual(self.v.delete(f"/api/categories/{cat['id']}/").status_code, 403)
        used = self.p.category
        r = self.a.delete(f"/api/categories/{used.id}/")
        self.assertEqual(r.status_code, 400)
        self.assertIn("contient 1 produit", r.data["detail"])
        self.assertEqual(self.a.delete(f"/api/categories/{cat['id']}/").status_code, 204)

    def test_vendeuse_adds_and_edits_supplier_but_cannot_delete(self):
        r = self.v.post("/api/suppliers/", {"name": "Atlas Dermo", "phone": "71 234 567", "lead_time_days": 2}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        sid = r.data["id"]
        self.assertEqual(self.v.patch(f"/api/suppliers/{sid}/", {"city": "Sfax"}, format="json").data["city"], "Sfax")
        self.assertEqual(self.v.patch(f"/api/products/{self.p.id}/", {"supplier": sid}, format="json").status_code, 200)
        self.assertEqual(self.v.delete(f"/api/suppliers/{sid}/").status_code, 403)
        self.assertTrue(Supplier.objects.filter(pk=sid).exists())

    def test_new_category_is_usable_for_a_product(self):
        cat = self.v.post("/api/categories/", {"name": "Parfums"}, format="json").data
        r = self.v.patch(f"/api/products/{self.p.id}/", {"category": cat["id"]}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["category_name"], "Parfums")


class InvoiceEditTests(LoggedIn):
    """L'admin corrige le client ou la note d'une facture émise ; les lignes et le stock ne bougent pas."""

    def setUp(self):
        super().setUp()
        self.p = make_product(sale_price=Decimal("11.900"), tva_rate=Decimal("19"))
        add_lot(self.p, "L1", 20, 300)
        self.amel = Client.objects.create(first_name="Amel", last_name="Ben Salah")
        self.sami = Client.objects.create(first_name="Sami", last_name="Trabelsi")
        self.inv = self.api.post("/api/invoices/", {"lines": [{"product": self.p.id, "quantity": 2}], "client": self.amel.id},
                                 format="json").data

    def test_admin_changes_client_and_note_with_audit(self):
        r = self.api.patch(f"/api/invoices/{self.inv['id']}/", {"client": self.sami.id, "note": "  Remise   accordée "}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["client"]["full_name"], "Sami Trabelsi")
        self.assertEqual(r.data["note"], "Remise accordée")
        self.assertEqual(r.data["total"], self.inv["total"])
        self.assertEqual(r.data["number"], self.inv["number"])
        self.assertEqual(Lot.objects.get(lot_number="L1").quantity, 18)
        log = AuditLog.objects.get(action=AuditLog.INVOICE_CHANGED)
        self.assertEqual(log.changes["client"], [f"{self.amel.number} · Amel Ben Salah", f"{self.sami.number} · Sami Trabelsi"])
        self.assertEqual(log.changes["note"], ["", "Remise accordée"])

    def test_remove_client_and_no_change_writes_no_log(self):
        r = self.api.patch(f"/api/invoices/{self.inv['id']}/", {"client": None}, format="json")
        self.assertIsNone(r.data["client"])
        self.api.patch(f"/api/invoices/{self.inv['id']}/", {"client": None, "note": ""}, format="json")
        self.assertEqual(AuditLog.objects.filter(action=AuditLog.INVOICE_CHANGED).count(), 1)

    def test_lines_are_ignored_and_cancelled_invoice_is_locked(self):
        r = self.api.patch(f"/api/invoices/{self.inv['id']}/", {"lines": [], "number": "X"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data["lines"]), 1)
        self.api.post(f"/api/invoices/{self.inv['id']}/cancel/")
        r = self.api.patch(f"/api/invoices/{self.inv['id']}/", {"note": "trop tard"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("annulée", str(r.data))


class RevenueTests(LoggedIn):
    """Recettes : factures émises sur la période, sans les annulées, par jour ou par mois, et CSV."""

    def setUp(self):
        super().setUp()
        self.p = make_product(sale_price=Decimal("11.900"), tva_rate=Decimal("19"))
        self.q = make_product(sale_price=Decimal("10.700"), tva_rate=Decimal("7"))
        add_lot(self.p, "L1", 50, 300)
        add_lot(self.q, "L2", 50, 300)
        self.today = timezone.localdate()

    def sell(self, lines, days_ago=0):
        inv = self.api.post("/api/invoices/", {"lines": lines}, format="json").data
        when = timezone.now() - timedelta(days=days_ago)
        Invoice.objects.filter(pk=inv["id"]).update(created_at=when)
        return inv

    def get(self, **params):
        return self.api.get("/api/revenue/", params)

    def test_totals_by_day_without_cancelled(self):
        self.sell([{"product": self.p.id, "quantity": 2}])                                      # 23.800 TTC
        self.sell([{"product": self.q.id, "quantity": 1}, {"product": self.p.id, "quantity": 1}])  # 22.600 TTC
        old = self.sell([{"product": self.p.id, "quantity": 1}], days_ago=40)
        gone = self.sell([{"product": self.p.id, "quantity": 3}])
        self.api.post(f"/api/invoices/{gone['id']}/cancel/")
        day = self.today.isoformat()
        r = self.get(date_from=day, date_to=day)
        self.assertEqual(r.status_code, 200, r.data)
        t = r.data["totals"]
        self.assertEqual((t["count"], t["items"]), (2, 4))
        self.assertEqual(Decimal(t["ttc"]), Decimal("46.400"))
        self.assertEqual(Decimal(t["ht"]) + Decimal(t["tva"]), Decimal("46.400"))
        self.assertEqual(Decimal(t["average"]), Decimal("23.200"))
        self.assertEqual(r.data["cancelled"], {"count": 1, "ttc": "35.700"})
        self.assertEqual([x["rate"] for x in r.data["rates"]], ["7.00", "19.00"])
        self.assertEqual(len(r.data["rows"]), 1)
        # La facture d'il y a 40 jours compte quand la période l'inclut
        r = self.get(date_from=(self.today - timedelta(days=60)).isoformat(), date_to=day, group="month")
        self.assertEqual(r.data["totals"]["count"], 3)
        self.assertIn(old["number"], self.api.get("/api/revenue/export/", {
            "date_from": (self.today - timedelta(days=60)).isoformat(), "date_to": day}).content.decode("utf-8-sig"))

    def test_bad_periods_are_refused(self):
        self.assertEqual(self.get(date_from="2026-12-10", date_to="2026-12-01").status_code, 400)
        self.assertEqual(self.get(date_from="hier").status_code, 400)
        self.assertEqual(self.get(group="year").status_code, 400)
        r = self.get()  # par défaut : le mois en cours
        self.assertEqual(r.data["date_from"], self.today.replace(day=1))

    def test_csv_for_excel(self):
        inv = self.sell([{"product": self.p.id, "quantity": 2}])
        day = self.today.isoformat()
        r = self.api.get("/api/revenue/export/", {"date_from": day, "date_to": day})
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment;", r["Content-Disposition"])
        text = r.content.decode("utf-8")
        self.assertTrue(text.startswith("\ufeff"))
        self.assertIn(f"{inv['number']};", text)
        self.assertIn("23,800", text)
        self.assertIn("Total encaissé", text)


class ReceiptOperatorAndDiscountTests(LoggedIn):
    """Comme l'ancien logiciel : code opérateur, code fournisseur, remise % par ligne, HT par taux de TVA."""

    def setUp(self):
        super().setUp()
        self.supplier = Supplier.objects.create(name="Centrale Nord", code="CNP")
        self.p = make_product(name="Crème A", purchase_price=Decimal("10"), tva_rate=Decimal("19"))
        self.q = make_product(name="Gel B", purchase_price=Decimal("4"), tva_rate=Decimal("7"))
        self.exp = (timezone.localdate() + timedelta(days=500)).isoformat()
        self.seller = get_user_model().objects.create_user("rim", password=PASSWORD, first_name="Rim")
        UserProfile.objects.update_or_create(user=self.seller, defaults={"operator_code": "R12"})

    def post(self, **extra):
        body = {"supplier": self.supplier.id, "lines": [
            {"product": self.p.id, "quantity": 10, "discount": "10", "expiry_date": self.exp},
            {"product": self.q.id, "quantity": 5, "expiry_date": self.exp}], **extra}
        return self.api.post("/api/receipts/", body, format="json")

    def test_discount_per_line_and_ht_by_rate(self):
        r = self.post()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Decimal(r.data["lines"][0]["subtotal"]), Decimal("90"))  # 10 × 10 − 10 %
        t = r.data["totals"]
        self.assertEqual(Decimal(t["total_ht"]), Decimal("110"))
        self.assertEqual(Decimal(t["total_tva"]), Decimal("18.5"))  # 90 × 19 % + 20 × 7 %
        self.assertEqual([(Decimal(x["rate"]), Decimal(x["ht"])) for x in t["rates"]],
                         [(Decimal("7"), Decimal("20")), (Decimal("19"), Decimal("90"))])
        self.api.post(f"/api/receipts/{r.data['id']}/validate/")
        mv = StockMovement.objects.get(receipt_id=r.data["id"], product=self.p)
        self.assertEqual(mv.unit_price, Decimal("9"))  # prix net après remise
        self.assertEqual(self.post(lines=[{"product": self.p.id, "quantity": 1, "discount": "120",
                                           "expiry_date": self.exp}]).status_code, 400)

    def test_operator_code(self):
        r = self.post(operator_code="r12")  # majuscules indifférentes
        self.assertEqual(r.data["operator_name"], "Rim")
        r = self.post()
        self.assertEqual(r.data["operator_name"], "pharmacien")  # vide : le compte connecté
        bad = self.post(operator_code="ZZ9")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("Code opérateur inconnu", str(bad.data))
        self.seller.is_active = False
        self.seller.save()
        self.assertEqual(self.post(operator_code="R12").status_code, 400)

    def test_codes_are_unique_and_searchable(self):
        r = self.api.patch(f"/api/users/{self.user.id}/", {"operator_code": "r12"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.api.patch(f"/api/users/{self.user.id}/", {"operator_code": "ph1"}, format="json")
        self.assertEqual(r.data["operator_code"], "PH1")
        r = self.api.post("/api/suppliers/", {"name": "Autre", "code": "cnp"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.post()
        self.assertEqual(len(self.api.get("/api/receipts/", {"q": "cnp"}).data), 1)
