"""Small helper for pages that HTMX updates in place."""


def is_partial_request(request):
    """
    True when HTMX asked for only part of a page (for example, live search
    results). Links boosted by hx-boost still get the full page.
    """
    return (
        request.headers.get("HX-Request") == "true"
        and request.headers.get("HX-Boosted") != "true"
        and request.headers.get("HX-History-Restore-Request") != "true"
    )
