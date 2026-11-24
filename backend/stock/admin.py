from django.contrib import admin

from .models import Category, Invoice, InvoiceLine, Lot, Product, StockMovement, Supplier


class LotInline(admin.TabularInline):
    model = Lot
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "brand", "barcode", "category", "supplier", "sale_price", "min_stock")
    list_filter = ("category", "supplier", "is_active")
    search_fields = ("name", "brand", "barcode")
    inlines = [LotInline]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("created_at", "type", "reason", "product", "lot", "quantity")
    list_filter = ("type", "reason")
    search_fields = ("product__name",)


admin.site.register(Category)
admin.site.register(Supplier)
admin.site.register(Lot)


class InvoiceLineInline(admin.TabularInline):
    model = InvoiceLine
    extra = 0
    readonly_fields = ["product", "quantity", "unit_price"]
    can_delete = False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ["number", "customer_name", "created_at", "cancelled_at"]
    search_fields = ["number", "customer_name"]
    readonly_fields = ["number", "created_at", "cancelled_at"]
    inlines = [InvoiceLineInline]
