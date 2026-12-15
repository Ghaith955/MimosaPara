from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, Http404
from django.urls import include, path, re_path
from django.views.decorators.cache import never_cache
from django.views.static import serve
from rest_framework.routers import DefaultRouter

from stock import audit, auth_views, clients, company, loans, receipts, revenue, supplier_invoices, users, views

router = DefaultRouter()
router.register("categories", views.CategoryViewSet, basename="category")
router.register("suppliers", views.SupplierViewSet, basename="supplier")
router.register("products", views.ProductViewSet, basename="product")
router.register("lots", views.LotViewSet, basename="lot")
router.register("movements", views.MovementViewSet, basename="movement")
router.register("invoices", views.InvoiceViewSet, basename="invoice")
router.register("clients", clients.ClientViewSet, basename="client")
router.register("users", users.UserViewSet, basename="user")
router.register("receipts", receipts.ReceiptViewSet, basename="receipt")
router.register("supplier-invoices", supplier_invoices.SupplierInvoiceViewSet, basename="supplier-invoice")
router.register("partners", loans.PartnerViewSet, basename="partner")
router.register("loans", loans.LoanViewSet, basename="loan")
router.register("audit", audit.AuditLogViewSet, basename="audit")

admin.site.site_header = "Mimosa Para · Administration"
admin.site.site_title = "Mimosa Para"
admin.site.index_title = "Gestion des données"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/me/", auth_views.me),
    path("api/auth/login/", auth_views.login_view),
    path("api/auth/logout/", auth_views.logout_view),
    path("api/auth/password/", auth_views.change_password),
    path("api/dashboard/", views.dashboard),
    path("api/revenue/", revenue.revenue),
    path("api/revenue/export/", revenue.revenue_export),
    path("api/settings/", company.company_settings),
    path("api/", include(router.urls)),
]

# Photos des produits
if settings.DEBUG or settings.SERVE_MEDIA:
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]


# Application React compilée (npm run build) : toute autre adresse renvoie index.html,
# le routeur React s'occupe ensuite de la page (/produits, /mouvements…).
# Le navigateur n'exécute que les scripts servis par Mimosa Para lui-même :
# un script injecté (XSS) serait bloqué. Polices embarquées : aucun appel externe.
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "font-src 'self' data:",
    "img-src 'self' data: blob:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])


@never_cache
def spa_index(request):
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        raise Http404("Front-end non compilé : lancez « npm run build » dans frontend/.")
    response = FileResponse(open(index, "rb"), content_type="text/html")
    response["Content-Security-Policy"] = CSP
    return response


urlpatterns += [re_path(r"^(?!api/|admin/|media/|static/).*$", spa_index)]
