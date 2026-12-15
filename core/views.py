from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.decorators import role_required
from accounts.roles import ENCODER, FARMER, MANAGER, get_role
from harvests.models import Harvest
from core.errors import PriceListError
from harvests.pricing import PriceList
from harvests.services import grand_total, monthly_totals, summarize_by_crop
from members.models import Member
from members.services import count_by_status

from .audit import read_recent


@role_required(MANAGER, ENCODER, FARMER)
def dashboard(request):
    # Farmers have their own page with only their records.
    if get_role(request.user) == FARMER:
        return redirect("harvests:mine")

    harvests = list(Harvest.objects.select_related("member", "recorded_by"))
    today = timezone.localdate()
    this_month = [h for h in harvests if (h.harvest_date.year, h.harvest_date.month) == (today.year, today.month)]
    by_crop = summarize_by_crop(harvests)
    trend = monthly_totals(harvests, months=6, today=today)

    try:
        PriceList.load()
        price_error = None
    except PriceListError as error:
        price_error = str(error)

    context = {
        "totals": grand_total(harvests),
        "month_totals": grand_total(this_month),
        "member_counts": count_by_status(Member.objects.all()),
        "recent_harvests": harvests[:6],
        "by_crop": by_crop[:5],
        "price_error": price_error,
        "recent_activity": read_recent(6) if get_role(request.user) == MANAGER else [],
        "chart": {
            "trend_labels": [point["label"] for point in trend],
            "trend_values": [float(point["value"]) for point in trend],
            "crop_labels": [row["label"] for row in by_crop],
            "crop_values": [float(row["value"]) for row in by_crop],
        },
    }
    return render(request, "core/dashboard.html", context)


@role_required(MANAGER)
def audit_log(request):
    return render(request, "core/audit_log.html", {"entries": read_recent(200)})
