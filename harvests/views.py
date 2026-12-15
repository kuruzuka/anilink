from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.roles import ENCODER, FARMER, MANAGER, get_role
from core.audit import log_action
from core.errors import ImportFileError, PriceListError
from core.htmx import is_partial_request
from members.models import Member

from .constants import CROP_CODES, CROPS, GRADES, REQUIRED_IMPORT_COLUMNS
from .forms import HarvestForm, ImportForm, PriceListForm
from .models import Harvest
from .pricing import PriceList
from .services import (
    grand_total,
    parse_import_file,
    save_import_rows,
    summarize_by_crop,
    summarize_by_member,
    totals_match,
    write_export_file,
)

PAGE_SIZE = 20


def _try_load_prices():
    """Return (prices, error_message). Exactly one of them is None."""
    try:
        return PriceList.load(), None
    except PriceListError as error:
        return None, str(error)


def _prices_for_js(prices):
    """Prices as plain numbers so the form can preview the value while typing."""
    return prices.as_floats() if prices else {}


def _is_on_trip(request, harvest):
    """A batch on a hauling trip cannot be changed: it would change the trip's load and income."""
    load = getattr(harvest, "trip_load", None)  # None when the batch is not on any trip
    if load is None:
        return False
    messages.error(request, f"Batch #{harvest.pk} is on hauling trip {load.trip.code}, so it can no longer be edited or deleted.")
    return True


def _filtered_harvests(params):
    """Apply the search and filter boxes. Returns (queryset, filters dictionary)."""
    filters = {
        "q": params.get("q", "").strip(),
        "crop": params.get("crop", ""),
        "grade": params.get("grade", ""),
    }
    harvests = Harvest.objects.select_related("member", "recorded_by")
    if filters["q"]:
        harvests = harvests.filter(
            Q(member__full_name__icontains=filters["q"]) | Q(member__member_id__icontains=filters["q"])
        )
    if filters["crop"] in CROP_CODES:
        harvests = harvests.filter(crop=filters["crop"])
    else:
        filters["crop"] = ""
    if filters["grade"] in GRADES:
        harvests = harvests.filter(grade=filters["grade"])
    else:
        filters["grade"] = ""
    return harvests, filters


# ------------------------------------------------------------------
# Harvest records
# ------------------------------------------------------------------

@role_required(MANAGER, ENCODER)
def harvest_list(request):
    harvests, filters = _filtered_harvests(request.GET)
    page = Paginator(harvests, PAGE_SIZE).get_page(request.GET.get("page"))
    context = {
        "page": page,
        "filters": filters,
        "crops": CROPS,
        "grades": GRADES,
        "filtered_totals": grand_total(harvests),
        "is_filtered": any(filters.values()),
    }
    if is_partial_request(request):
        return render(request, "harvests/_harvest_results.html", context)
    return render(request, "harvests/harvest_list.html", context)


@role_required(MANAGER, ENCODER, FARMER)
def harvest_detail(request, pk):
    harvest = get_object_or_404(Harvest.objects.select_related("member", "recorded_by"), pk=pk)
    role = get_role(request.user)
    # A farmer may open only records that belong to their own member account.
    if role == FARMER and harvest.member.user_id != request.user.id:
        log_action(request.user, "ACCESS_DENIED", request.path)
        raise PermissionDenied
    return render(request, "harvests/harvest_detail.html", {"harvest": harvest})


@role_required(MANAGER, ENCODER)
def harvest_create(request):
    prices, price_error = _try_load_prices()
    if request.method == "POST":
        form = HarvestForm(request.POST, prices=prices)
        if form.is_valid():
            harvest = form.save(user=request.user)
            log_action(request.user, "HARVEST_CREATED", str(harvest))
            messages.success(
                request,
                f"Recorded {harvest.weight_kg} kg of {harvest.crop_label}, grade {harvest.grade}, "
                f"for {harvest.member.full_name}, valued at ₱{harvest.value:,.2f}.",
            )
            if "add_another" in request.POST:
                return redirect("harvests:create")
            return redirect("harvests:list")
    else:
        form = HarvestForm(prices=prices, initial={"harvest_date": timezone.localdate()})
    context = {
        "form": form,
        "price_error": price_error,
        "prices_js": _prices_for_js(prices),
        "initial_js": form.initial_for_js(),
        "is_new": True,
    }
    return render(request, "harvests/harvest_form.html", context)


@role_required(MANAGER)
def harvest_edit(request, pk):
    harvest = get_object_or_404(Harvest, pk=pk)
    if _is_on_trip(request, harvest):
        return redirect("harvests:detail", pk=harvest.pk)
    prices, price_error = _try_load_prices()
    if request.method == "POST":
        form = HarvestForm(request.POST, instance=harvest, prices=prices)
        if form.is_valid():
            form.save()
            log_action(request.user, "HARVEST_UPDATED", str(harvest))
            messages.success(request, f"Record #{harvest.pk} was updated.")
            return redirect("harvests:detail", pk=harvest.pk)
    else:
        form = HarvestForm(instance=harvest, prices=prices)
    context = {
        "form": form,
        "harvest": harvest,
        "price_error": price_error,
        "prices_js": _prices_for_js(prices),
        "initial_js": form.initial_for_js(),
        "is_new": False,
    }
    return render(request, "harvests/harvest_form.html", context)


@require_POST
@role_required(MANAGER)
def harvest_delete(request, pk):
    harvest = get_object_or_404(Harvest, pk=pk)
    if _is_on_trip(request, harvest):
        return redirect("harvests:detail", pk=harvest.pk)
    description = str(harvest)
    harvest.delete()
    log_action(request.user, "HARVEST_DELETED", description)
    messages.success(request, f"Record {description.split()[0]} was deleted.")
    return redirect("harvests:list")


# ------------------------------------------------------------------
# CSV import and export
# ------------------------------------------------------------------

@role_required(MANAGER, ENCODER)
def harvest_import(request):
    result = None
    if request.method == "POST":
        form = ImportForm(request.POST, request.FILES)
        if form.is_valid():
            prices, price_error = _try_load_prices()
            if price_error:
                form.add_error(None, price_error)
            else:
                members_by_id = {member.member_id: member for member in Member.objects.all()}
                try:
                    valid_rows, errors = parse_import_file(form.cleaned_data["file"], members_by_id, prices)
                except ImportFileError as error:
                    form.add_error("file", str(error))
                else:
                    saved = save_import_rows(valid_rows, request.user)
                    log_action(
                        request.user, "CSV_IMPORT",
                        f"{form.cleaned_data['file'].name}: {saved} saved, {len(errors)} rejected",
                    )
                    result = {
                        "file_name": form.cleaned_data["file"].name,
                        "saved": saved,
                        "rejected": errors,
                        "total_value": sum((row["value"] for row in valid_rows), 0),
                    }
                    form = ImportForm()
    else:
        form = ImportForm()
    context = {"form": form, "result": result, "required_columns": REQUIRED_IMPORT_COLUMNS}
    return render(request, "harvests/harvest_import.html", context)


@role_required(MANAGER)
def harvest_export(request):
    harvests, filters = _filtered_harvests(request.GET)
    path = write_export_file(harvests)
    log_action(request.user, "CSV_EXPORT", f"{path.name} ({harvests.count()} records)")
    return FileResponse(open(path, "rb"), as_attachment=True, filename=path.name, content_type="text/csv")


# ------------------------------------------------------------------
# Summaries
# ------------------------------------------------------------------

@role_required(MANAGER, ENCODER)
def harvest_summary(request):
    harvests = list(Harvest.objects.select_related("member"))
    by_crop = summarize_by_crop(harvests)
    by_member = summarize_by_member(harvests)
    overall = grand_total(harvests)
    context = {
        "by_crop": by_crop,
        "by_member": by_member,
        "overall": overall,
        "crop_check": totals_match(by_crop, overall),
        "member_check": totals_match(by_member, overall),
        "chart": {
            "labels": [row["label"] for row in by_crop],
            "values": [float(row["value"]) for row in by_crop],
            "weights": [float(row["weight"]) for row in by_crop],
        },
    }
    return render(request, "harvests/harvest_summary.html", context)


@role_required(FARMER)
def my_harvests(request):
    member = getattr(request.user, "member", None)
    harvests = list(member.harvests.all()) if member else []
    context = {
        "member": member,
        "harvests": harvests,
        "by_crop": summarize_by_crop(harvests),
        "totals": grand_total(harvests),
    }
    return render(request, "harvests/my_harvests.html", context)


# ------------------------------------------------------------------
# Price list (prices.json)
# ------------------------------------------------------------------

@role_required(MANAGER, ENCODER)
def price_list(request):
    is_manager = get_role(request.user) == MANAGER
    prices, price_error = _try_load_prices()

    if request.method == "POST":
        if not is_manager:
            log_action(request.user, "ACCESS_DENIED", request.path + " (update prices)")
            raise PermissionDenied
        form = PriceListForm(request.POST, prices=prices)
        if form.is_valid():
            PriceList(form.to_prices()).save()
            log_action(request.user, "PRICES_UPDATED", "price list saved")
            messages.success(request, "The buying price list was saved. New batches will use these prices.")
            return redirect("harvests:prices")
    else:
        form = PriceListForm(prices=prices)

    context = {
        "form": form,
        "rows": (prices or PriceList()).as_table(),
        "grades": GRADES,
        "price_error": price_error,
        "is_manager": is_manager,
    }
    return render(request, "harvests/price_list.html", context)


@require_POST
@role_required(MANAGER)
def price_restore(request):
    try:
        PriceList.restore_backup()
    except PriceListError as error:
        messages.error(request, str(error))
    else:
        log_action(request.user, "PRICES_RESTORED", "restored from backup")
        messages.success(request, "The price list was restored from the last backup.")
    return redirect("harvests:prices")
