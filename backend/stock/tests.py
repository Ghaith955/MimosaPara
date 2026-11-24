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

from .models import Category, Invoice, Lot, Product, StockMovement, Supplier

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
        self.user = get_user_model().objects.create_user("pharmacien", password=PASSWORD)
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


class StockInTests(LoggedIn):
    def test_entry_creates_lot(self):
        p = make_product()
        r = self.move(product=p.id, type="in", reason="purchase", quantity=12,
                      lot_number="A1", expiry_date="2030-01-01")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(p.quantity, 12)
        self.assertEqual(Lot.objects.get(product=p).lot_number, "A1")

    def test_entry_on_existing_lot_adds_up(self):
        p = make_product()
        lot = add_lot(p, "A1", 5, 300)
        self.move(product=p.id, type="in", reason="purchase", quantity=3, lot=lot.id)
        lot.refresh_from_db()
        self.assertEqual(lot.quantity, 8)

    def test_entry_requires_lot_and_expiry(self):
        p = make_product()
        r = self.move(product=p.id, type="in", reason="purchase", quantity=3)
        self.assertEqual(r.status_code, 400)
        self.assertIn("lot_number", r.data)
        r = self.move(product=p.id, type="in", reason="purchase", quantity=3, lot_number="B2")
        self.assertIn("expiry_date", r.data)

    def test_quantity_must_be_positive(self):
        p = make_product()
        r = self.move(product=p.id, type="in", reason="purchase", quantity=0, lot_number="A", expiry_date="2030-01-01")
        self.assertEqual(r.status_code, 400)


class StockOutTests(LoggedIn):
    def setUp(self):
        super().setUp()
        self.p = make_product()
        self.late = add_lot(self.p, "LATE", 10, 400)
        self.soon = add_lot(self.p, "SOON", 4, 20)

    def test_fefo_takes_soonest_expiry_first(self):
        r = self.move(product=self.p.id, type="out", reason="sale", quantity=6, unit_price="15")
        self.assertEqual(r.status_code, 201, r.data)
        self.soon.refresh_from_db()
        self.late.refresh_from_db()
        self.assertEqual(self.soon.quantity, 0)
        self.assertEqual(self.late.quantity, 8)
        # une ligne de registre par lot touché
        self.assertEqual(list(StockMovement.objects.order_by("id").values_list("lot__lot_number", "quantity")),
                         [("SOON", 4), ("LATE", 2)])
        # la réponse liste chaque ligne créée, pas seulement la première
        self.assertEqual([(m["lot_label"], m["quantity"]) for m in r.data], [("SOON", 4), ("LATE", 2)])

    def test_cannot_sell_more_than_stock(self):
        r = self.move(product=self.p.id, type="out", reason="sale", quantity=15)
        self.assertEqual(r.status_code, 400)
        self.assertIn("Stock insuffisant", str(r.data["quantity"]))
        self.assertEqual(self.p.quantity, 14)
        self.assertFalse(StockMovement.objects.exists())

    def test_out_from_chosen_lot(self):
        self.move(product=self.p.id, type="out", reason="expired", quantity=3, lot=self.late.id)
        self.late.refresh_from_db()
        self.soon.refresh_from_db()
        self.assertEqual((self.late.quantity, self.soon.quantity), (7, 4))

    def test_chosen_lot_limit(self):
        r = self.move(product=self.p.id, type="out", reason="sale", quantity=5, lot=self.soon.id)
        self.assertEqual(r.status_code, 400)

    def test_adjustment_never_goes_negative(self):
        self.move(product=self.p.id, type="adjust", reason="inventory", quantity=-50, lot=self.soon.id)
        self.soon.refresh_from_db()
        self.assertEqual(self.soon.quantity, 0)
        # le registre garde l'écart réellement appliqué, pas -50
        self.assertEqual(StockMovement.objects.get().quantity, -4)

    def test_sale_skips_expired_lots(self):
        old = add_lot(self.p, "OLD", 5, -3)
        r = self.move(product=self.p.id, type="out", reason="sale", quantity=6)
        self.assertEqual(r.status_code, 201, r.data)
        old.refresh_from_db()
        self.soon.refresh_from_db()
        self.assertEqual((old.quantity, self.soon.quantity), (5, 0))
        # le stock périmé ne compte pas comme vendable
        r = self.move(product=self.p.id, type="out", reason="sale", quantity=9)
        self.assertIn("Stock insuffisant", str(r.data["quantity"]))
        # vendre un lot périmé choisi : refusé ; le retirer comme périmé : accepté
        r = self.move(product=self.p.id, type="out", reason="sale", quantity=1, lot=old.id)
        self.assertEqual(r.status_code, 400)
        r = self.move(product=self.p.id, type="out", reason="expired", quantity=5, lot=old.id)
        self.assertEqual(r.status_code, 201, r.data)

    def test_lot_must_belong_to_product(self):
        other = make_product(name="Autre")
        r = self.move(product=other.id, type="out", reason="expired", quantity=1, lot=self.late.id)
        self.assertEqual(r.status_code, 400)
        self.late.refresh_from_db()
        self.assertEqual(self.late.quantity, 10)

    def test_bad_query_params_give_400(self):
        for url in ("/api/lots/?within=abc", "/api/movements/?limit=-1", "/api/movements/?limit=x"):
            self.assertEqual(self.api.get(url).status_code, 400, url)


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
        self.move(product=p.id, type="out", reason="sale", quantity=1)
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
        r = self.invoice([{"product": self.a.id, "quantity": 5}, {"product": self.b.id, "quantity": 2, "unit_price": "11"}],
                         customer_name="Mme Ben Salah")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["number"], f"F{timezone.localdate().year}-0001")
        self.assertEqual(Decimal(r.data["total"]), Decimal("122"))  # 5 × 20 (prix du produit) + 2 × 11 (prix saisi)
        for lot, left in ((self.a_soon, 0), (self.a_late, 8), (self.b_lot, 2)):
            lot.refresh_from_db()
            self.assertEqual(lot.quantity, left)
        self.assertEqual(StockMovement.objects.filter(invoice_id=r.data["id"], reason="sale").count(), 3)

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
