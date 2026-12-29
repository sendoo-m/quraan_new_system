from django.core.paginator import Paginator
from django.db.models import QuerySet


def page_size():
    from accounts.models import SiteSettings
    return min(200, max(1, SiteSettings.get_settings().page_size))


class ConfiguredPaginator(Paginator):
    def __init__(self, object_list, per_page=None, *args, **kwargs):
        super().__init__(object_list, page_size(), *args, **kwargs)


def paginate(request, items, key='page', label=''):
    label = {'Students': 'الطلاب', 'Staff': 'الموظفون', 'Attendance': 'الحضور',
             'Evaluations': 'التقييمات', 'Follow-ups': 'المتابعات',
             'Student duplicates': 'الطلاب المكررون', 'Parent duplicates': 'أولياء الأمور المكررون'}.get(label, label)
    if isinstance(items, QuerySet) and not items.ordered:
        items = items.order_by('pk')
    page = ConfiguredPaginator(items).get_page(request.GET.get(key))
    if not hasattr(request, '_auto_pages'):
        request._auto_pages = []
    def link(number):
        query = request.GET.copy()
        query[key] = number
        return '?' + query.urlencode()
    request._auto_pages.append({
        'page': page, 'label': label,
        'previous': link(page.previous_page_number()) if page.has_previous() else '',
        'next': link(page.next_page_number()) if page.has_next() else '',
    })
    return page


def pagination_context(request):
    return {'AUTO_PAGES': getattr(request, '_auto_pages', [])}
