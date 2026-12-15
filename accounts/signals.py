"""Write logins, failed logins, and logouts to the audit log."""

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from core.audit import log_action


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    log_action(user, "LOGIN")


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        log_action(user, "LOGOUT")


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    log_action(credentials.get("username", "unknown"), "LOGIN_FAILED")
