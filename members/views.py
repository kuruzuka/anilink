from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.roles import ENCODER, MANAGER
from core.audit import log_action
from core.htmx import is_partial_request
from harvests.services import grand_total, summarize_by_crop

from .forms import MemberForm
from .models import Member
from .services import count_by_status, suggest_next_member_id

# Tuple: allowed values of the status filter.
STATUS_FILTERS = ("all", "active", "inactive")


@role_required(MANAGER, ENCODER)
def member_list(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "all")
    if status not in STATUS_FILTERS:
        status = "all"

    members = Member.objects.all()
    if query:
        members = members.filter(
            Q(full_name__icontains=query) | Q(member_id__icontains=query) | Q(barangay__icontains=query)
        )
    if status == "active":
        members = members.filter(is_active=True)
    elif status == "inactive":
        members = members.filter(is_active=False)

    context = {
        "members": members,
        "query": query,
        "status": status,
        "status_filters": STATUS_FILTERS,
        "counts": count_by_status(Member.objects.all()),
    }
    if is_partial_request(request):
        return render(request, "members/_member_rows.html", context)
    return render(request, "members/member_list.html", context)


@role_required(MANAGER, ENCODER)
def member_detail(request, pk):
    member = get_object_or_404(Member, pk=pk)
    harvests = list(member.harvests.all())
    context = {
        "member": member,
        "harvests": harvests[:10],
        "by_crop": summarize_by_crop(harvests),
        "totals": grand_total(harvests),
    }
    return render(request, "members/member_detail.html", context)


@role_required(MANAGER)
def member_create(request):
    if request.method == "POST":
        form = MemberForm(request.POST)
        if form.is_valid():
            member = form.save()
            log_action(request.user, "MEMBER_CREATED", str(member))
            messages.success(request, f"{member.full_name} was added as {member.member_id}.")
            return redirect("members:detail", pk=member.pk)
    else:
        existing_ids = Member.objects.values_list("member_id", flat=True)
        form = MemberForm(initial={"member_id": suggest_next_member_id(existing_ids)})
    return render(request, "members/member_form.html", {"form": form, "is_new": True})


@role_required(MANAGER)
def member_edit(request, pk):
    member = get_object_or_404(Member, pk=pk)
    if request.method == "POST":
        form = MemberForm(request.POST, instance=member)
        if form.is_valid():
            form.save()
            log_action(request.user, "MEMBER_UPDATED", str(member))
            messages.success(request, f"{member.full_name}'s record was updated.")
            return redirect("members:detail", pk=member.pk)
    else:
        form = MemberForm(instance=member)
    return render(request, "members/member_form.html", {"form": form, "member": member, "is_new": False})


@require_POST
@role_required(MANAGER)
def member_toggle(request, pk):
    member = get_object_or_404(Member, pk=pk)
    member.is_active = not member.is_active
    member.save(update_fields=["is_active"])
    action = "MEMBER_REACTIVATED" if member.is_active else "MEMBER_DEACTIVATED"
    log_action(request.user, action, str(member))
    state = "reactivated" if member.is_active else "deactivated"
    messages.success(request, f"{member.full_name} was {state}.")
    return redirect("members:detail", pk=member.pk)
