from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.roles import ENCODER, MANAGER, get_role
from core.audit import log_action
from core.errors import HaulingError
from harvests.constants import CROP_CODES, CROPS
from harvests.models import Harvest
from market.finance import TripFinancials
from market.forms import SaleForm

from .forms import DeliverForm, TripForm, VehicleForm
from .models import HaulingTrip, Vehicle

# Tuple: allowed values of the status filter on the trip list.
STATUS_FILTERS = ("all",) + tuple(value for value, label in HaulingTrip.Status.choices)


# ------------------------------------------------------------------
# Trips
# ------------------------------------------------------------------

@role_required(MANAGER, ENCODER)
def trip_list(request):
    status = request.GET.get("status", "all")
    if status not in STATUS_FILTERS:
        status = "all"
    trips = HaulingTrip.objects.select_related("vehicle").prefetch_related("loads__harvest")
    if status != "all":
        trips = trips.filter(status=status)

    rows = []
    for trip in trips:
        loads = list(trip.loads.all())
        load_kg = sum((load.harvest.weight_kg for load in loads), 0)
        rows.append({
            "trip": trip,
            "batches": len(loads),
            "load_kg": load_kg,
            "load_percent": min(100, round(load_kg / trip.vehicle.capacity_kg * 100)) if trip.vehicle.capacity_kg else 0,
        })
    counts = {value: HaulingTrip.objects.filter(status=value).count() for value, label in HaulingTrip.Status.choices}
    context = {"rows": rows, "status": status, "status_choices": HaulingTrip.Status.choices, "counts": counts}
    return render(request, "hauling/trip_list.html", context)


def render_trip(request, trip, sale_form=None, deliver_form=None, status=200):
    """Show one trip. Also used to show the page again with form errors."""
    is_manager = get_role(request.user) == MANAGER
    context = {"trip": trip, "loads": trip.loads.select_related("harvest__member", "harvest"), "is_manager": is_manager}

    if trip.is_planned:
        crop = request.GET.get("crop", "")
        available = (
            Harvest.objects.filter(trip_load__isnull=True, harvest_date__lte=trip.trip_date)
            .select_related("member")
            .order_by("harvest_date", "id")
        )
        if crop in CROP_CODES:
            available = available.filter(crop=crop)
        context.update({
            "available": available[:200],
            "crop_filter": crop if crop in CROP_CODES else "",
            "crops": CROPS,
            "remaining_kg": trip.remaining_capacity_kg(),
            "deliver_form": deliver_form or DeliverForm(initial={
                "fuel_cost": trip.fuel_cost, "driver_fee": trip.driver_fee, "other_cost": trip.other_cost,
            }),
        })

    if trip.is_delivered:
        money = TripFinancials(trip)
        context.update({
            "money": money,
            "lots": money.lots(),
            "sales": trip.sales.all(),
            "sale_form": sale_form or SaleForm(available=money.available_to_sell(),
                                               initial={"sale_date": timezone.localdate()}),
            "can_sell": bool(money.available_to_sell()),
        })
    return render(request, "hauling/trip_detail.html", context, status=status)


@role_required(MANAGER, ENCODER)
def trip_detail(request, pk):
    trip = get_object_or_404(HaulingTrip.objects.select_related("vehicle", "created_by"), pk=pk)
    return render_trip(request, trip)


@role_required(MANAGER, ENCODER)
def trip_create(request):
    if not Vehicle.objects.filter(is_active=True).exists():
        messages.error(request, "Register an active vehicle before planning a trip.")
        return redirect("hauling:vehicles" if get_role(request.user) == MANAGER else "hauling:list")
    if request.method == "POST":
        form = TripForm(request.POST)
        if form.is_valid():
            trip = form.save(commit=False)
            trip.created_by = request.user
            trip.save()
            log_action(request.user, "TRIP_CREATED", f"{trip.code} {trip.vehicle.plate_number} to {trip.destination}")
            messages.success(request, f"{trip.code} was planned. Now load harvest batches onto it.")
            return redirect("hauling:detail", pk=trip.pk)
    else:
        form = TripForm(initial={"trip_date": timezone.localdate()})
    return render(request, "hauling/trip_form.html", {"form": form, "is_new": True})


@role_required(MANAGER, ENCODER)
def trip_edit(request, pk):
    trip = get_object_or_404(HaulingTrip, pk=pk)
    if not trip.is_planned:
        messages.error(request, f"{trip.code} is {trip.get_status_display().lower()} and can no longer be changed.")
        return redirect("hauling:detail", pk=trip.pk)
    if request.method == "POST":
        form = TripForm(request.POST, instance=trip)
        if form.is_valid():
            form.save()
            log_action(request.user, "TRIP_UPDATED", trip.code)
            messages.success(request, f"{trip.code} was updated.")
            return redirect("hauling:detail", pk=trip.pk)
    else:
        form = TripForm(instance=trip)
    return render(request, "hauling/trip_form.html", {"form": form, "trip": trip, "is_new": False})


@require_POST
@role_required(MANAGER, ENCODER)
def trip_load(request, pk):
    trip = get_object_or_404(HaulingTrip, pk=pk)
    ids = [value for value in request.POST.getlist("batches") if value.isdigit()]
    harvests = Harvest.objects.filter(pk__in=ids)
    try:
        count = trip.add_batches(harvests)
    except HaulingError as error:
        messages.error(request, str(error))
    else:
        log_action(request.user, "TRIP_LOADED", f"{trip.code}: {count} batch(es), batches {', '.join(ids)}")
        messages.success(request, f"Loaded {count} batch{'es' if count != 1 else ''} onto {trip.code}.")
    return redirect("hauling:detail", pk=trip.pk)


@require_POST
@role_required(MANAGER, ENCODER)
def trip_unload(request, pk, harvest_pk):
    trip = get_object_or_404(HaulingTrip, pk=pk)
    harvest = get_object_or_404(Harvest, pk=harvest_pk)
    try:
        trip.remove_batch(harvest)
    except HaulingError as error:
        messages.error(request, str(error))
    else:
        log_action(request.user, "TRIP_UNLOADED", f"{trip.code}: batch #{harvest.pk}")
        messages.success(request, f"Batch #{harvest.pk} was taken off {trip.code}.")
    return redirect("hauling:detail", pk=trip.pk)


@require_POST
@role_required(MANAGER)
def trip_deliver(request, pk):
    trip = get_object_or_404(HaulingTrip.objects.select_related("vehicle"), pk=pk)
    form = DeliverForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Check the hauling costs: each one must be 0 or more.")
        return render_trip(request, trip, deliver_form=form, status=400)
    try:
        trip.mark_delivered(**form.cleaned_data)
    except HaulingError as error:
        messages.error(request, str(error))
    else:
        log_action(request.user, "TRIP_DELIVERED", f"{trip.code}, hauling cost {trip.hauling_cost()}")
        messages.success(request, f"{trip.code} was marked delivered. You can now record its market sales.")
    return redirect("hauling:detail", pk=trip.pk)


@require_POST
@role_required(MANAGER)
def trip_cancel(request, pk):
    trip = get_object_or_404(HaulingTrip, pk=pk)
    try:
        released = trip.cancel()
    except HaulingError as error:
        messages.error(request, str(error))
    else:
        log_action(request.user, "TRIP_CANCELLED", f"{trip.code}, {released} batch(es) released")
        messages.success(request, f"{trip.code} was cancelled and its {released} batch(es) can go on another trip.")
    return redirect("hauling:detail", pk=trip.pk)


# ------------------------------------------------------------------
# Vehicles
# ------------------------------------------------------------------

@role_required(MANAGER)
def vehicle_list(request):
    if request.method == "POST":
        form = VehicleForm(request.POST)
        if form.is_valid():
            vehicle = form.save()
            log_action(request.user, "VEHICLE_CREATED", str(vehicle))
            messages.success(request, f"{vehicle.plate_number} was added.")
            return redirect("hauling:vehicles")
    else:
        form = VehicleForm()
    vehicles = Vehicle.objects.all()
    return render(request, "hauling/vehicle_list.html", {"vehicles": vehicles, "form": form})


@require_POST
@role_required(MANAGER)
def vehicle_toggle(request, pk):
    vehicle = get_object_or_404(Vehicle, pk=pk)
    vehicle.is_active = not vehicle.is_active
    vehicle.save(update_fields=["is_active"])
    log_action(request.user, "VEHICLE_REACTIVATED" if vehicle.is_active else "VEHICLE_DEACTIVATED", str(vehicle))
    messages.success(request, f"{vehicle.plate_number} was {'reactivated' if vehicle.is_active else 'deactivated'}.")
    return redirect("hauling:vehicles")
