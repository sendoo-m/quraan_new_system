from django.http import HttpResponse, HttpResponseRedirect

from accounts.models import SiteSettings


def favicon(request):
    """Reuse the current site logo as the browser icon."""
    logo = SiteSettings.get_settings().logo
    if logo:
        return HttpResponseRedirect(logo.url)
    return HttpResponse(status=204)
