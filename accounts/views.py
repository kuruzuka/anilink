from django.conf import settings
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.audit import log_action

from .decorators import role_required
from .forms import LoginForm, UserCreateForm
from .roles import MANAGER, ROLE_LABELS, get_role


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["show_demo_accounts"] = settings.SHOW_DEMO_ACCOUNTS
        return context


@role_required(MANAGER)
def user_list(request):
    users = User.objects.prefetch_related("groups").select_related("member").order_by("username")
    rows = []
    for user in users:
        role = get_role(user)
        rows.append({
            "user": user,
            "role": role,
            "role_label": ROLE_LABELS.get(role, "No role"),
            "member": getattr(user, "member", None),
        })
    return render(request, "accounts/user_list.html", {"rows": rows})


@role_required(MANAGER)
def user_create(request):
    if request.method == "POST":
        form = UserCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            log_action(request.user, "USER_CREATED", f"{user.username} ({form.cleaned_data['role']})")
            messages.success(request, f"Account '{user.username}' was created.")
            return redirect("accounts:users")
    else:
        form = UserCreateForm()
    return render(request, "accounts/user_form.html", {"form": form})


@require_POST
@role_required(MANAGER)
def user_toggle(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user == request.user:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect("accounts:users")
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    action = "USER_REACTIVATED" if user.is_active else "USER_DEACTIVATED"
    log_action(request.user, action, user.username)
    state = "reactivated" if user.is_active else "deactivated"
    messages.success(request, f"Account '{user.username}' was {state}.")
    return redirect("accounts:users")
