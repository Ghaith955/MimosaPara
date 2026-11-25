from django.contrib import admin

from .models import (
    Category, Client, CompanySettings, Invoice, InvoiceLine, Loan, LoanLine, Lot, PartnerParapharmacy, PriceHistory,
    Product, Receipt, ReceiptLine, StockMovement, Supplier,
)


class LotInline(admin.TabularInline):
    """Le stock ne bouge que par des mouvements : la quantité d'un lot n'est pas modifiable ici."""

    model = Lot
    extra = 0
    readonly_fields = ["quantity"]
    can_delete = False


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "brand", "barcode", "category", "supplier", "sale_price", "min_stock")
    list_filter = ("category", "supplier", "is_active")
    search_fields = ("name", "brand", "barcode")
    inlines = [LotInline]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    """Registre en lecture seule : un mouvement se crée par son document (facture, bon, prêt, ajustement)."""

    list_display = ("created_at", "type", "reason", "product", "lot", "quantity", "partner", "user")
    list_filter = ("type", "reason")
    search_fields = ("product__name",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Category)
admin.site.register(Supplier)


@admin.register(Lot)
class LotAdmin(admin.ModelAdmin):
    list_display = ("product", "lot_number", "expiry_date", "quantity")
    search_fields = ("product__name", "lot_number")
    readonly_fields = ("quantity",)


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine
    extra = 0
    readonly_fields = ["product", "quantity", "unit_price", "tva_rate"]
    can_delete = False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ["number", "client", "created_at", "cancelled_at"]
    search_fields = ["number", "client__number", "client__first_name", "client__last_name"]
    readonly_fields = ["number", "client", "created_at", "created_by", "cancelled_at"]
    inlines = [InvoiceLineInline]


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ["number", "first_name", "last_name", "matricule_fiscal", "created_at"]
    search_fields = ["number", "first_name", "last_name", "matricule_fiscal"]
    readonly_fields = ["number"]


@admin.register(CompanySettings)
class CompanySettingsAdmin(admin.ModelAdmin):
    list_display = ["name", "matricule_fiscal", "loan_alert_days", "updated_at"]

    def has_add_permission(self, request):
        return not CompanySettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


class ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class ReceiptLineInline(ReadOnlyInline):
    model = ReceiptLine


@admin.register(Receipt)
class ReceiptAdmin(admin.ModelAdmin):
    list_display = ["number", "supplier", "date", "status", "validated_at"]
    list_filter = ["status"]
    readonly_fields = ["number", "status", "created_by", "created_at", "validated_by", "validated_at"]
    inlines = [ReceiptLineInline]


class LoanLineInline(ReadOnlyInline):
    model = LoanLine


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ["number", "direction", "partner", "date", "status"]
    list_filter = ["direction", "status"]
    readonly_fields = ["number", "direction", "partner", "status", "created_by", "created_at", "closed_at"]
    inlines = [LoanLineInline]


@admin.register(PartnerParapharmacy)
class PartnerAdmin(admin.ModelAdmin):
    list_display = ["name", "contact_name", "phone", "matricule_fiscal"]
    search_fields = ["name"]


@admin.register(PriceHistory)
class PriceHistoryAdmin(admin.ModelAdmin):
    list_display = ["changed_at", "product", "field", "old_price", "new_price", "user"]
    list_filter = ["field"]

    def has_change_permission(self, request, obj=None):
        return False
