from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.roles import MANAGER
from core.audit import log_action
from core.errors import SaleError
from hauling.models import HaulingTrip
from hauling.views import render_trip

from .finance import TripFinancials
from .forms import SaleForm
from .models import MarketSale
from .reports import REPORT_TYPES, MonthlyIncomeReport, TripIncomeReport
from .services import record_sale


def delivered_trips():
    """Delivered trips with their loads and sales loaded in a few queries."""
    return (
        HaulingTrip.objects.filter(status=HaulingTrip.Status.DELIVERED)
        .select_related("vehicle")
        .prefetch_related("loads__harvest", "sales")
    )


@role_required(MANAGER)
def income_overview(request):
    trips = list(delivered_trips())
    by_trip = TripIncomeReport(trips)
    by_month = MonthlyIncomeReport(trips)
    months = list(reversed(by_month.rows()))[-6:]    # oldest first for the chart
    context = {
        "totals": by_trip.totals(),
        "trip_count": len(by_trip),
        "recent_trips": by_trip.rows()[:6],
        # Every report class, so the page can link to each one (polymorphism: same attributes, different classes).
        "report_classes": REPORT_TYPES.values(),
        "chart": {
            "labels": [row["label"] for row in months],
            "revenue": [float(row["revenue"]) for row in months],
            "net": [float(row["net_income"]) for row in months],
        },
    }
    return render(request, "market/income_overview.html", context)


def _get_report(slug):
    report_class = REPORT_TYPES.get(slug)
    if report_class is None:
        raise Http404("Unknown report.")
    return report_class(delivered_trips())


@role_required(MANAGER)
def report_detail(request, slug):
    report = _get_report(slug)
    return render(request, "market/report_detail.html", {"report": report, "report_classes": REPORT_TYPES.values()})


@role_required(MANAGER)
def report_export(request, slug):
    report = _get_report(slug)
    path = report.export_csv()
    log_action(request.user, "REPORT_EXPORT", f"{path.name} ({len(report)} rows)")
    return FileResponse(open(path, "rb"), as_attachment=True, filename=path.name, content_type="text/csv")


@require_POST
@role_required(MANAGER)
def sale_create(request, trip_pk):
    trip = get_object_or_404(HaulingTrip.objects.select_related("vehicle"), pk=trip_pk)
    available = TripFinancials(trip).available_to_sell()
    form = SaleForm(request.POST, available=available)
    if form.is_valid():
        crop, grade = form.crop_and_grade()
        try:
            sale = record_sale(
                trip, crop, grade, form.cleaned_data["weight_kg"], form.cleaned_data["price_per_kg"],
                form.cleaned_data["buyer"], form.cleaned_data["sale_date"], user=request.user,
            )
        except SaleError as error:
            form.add_error(None, str(error))
        else:
            log_action(request.user, "SALE_RECORDED", f"{sale} at ₱{sale.price_per_kg}/kg = ₱{sale.value}")
            messages.success(request, f"Sale recorded: {sale.weight_kg} kg of {sale.crop_label} for ₱{sale.value:,.2f}.")
            return redirect("hauling:detail", pk=trip.pk)
    return render_trip(request, trip, sale_form=form, status=400)


@require_POST
@role_required(MANAGER)
def sale_delete(request, pk):
    sale = get_object_or_404(MarketSale.objects.select_related("trip"), pk=pk)
    trip_pk = sale.trip_id
    description = str(sale)
    sale.delete()
    log_action(request.user, "SALE_DELETED", description)
    messages.success(request, "The sale was deleted.")
    return redirect("hauling:detail", pk=trip_pk)
