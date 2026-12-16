from django.contrib import admin
from django.db.models import Count

from core.admin_ui import BaseAdmin
from .models import Surah


@admin.register(Surah)
class SurahAdmin(BaseAdmin):
    list_display = ('number', 'name_arabic', 'name_english', 'juz', 'total_verses', 'memorized_by_count')
    list_display_links = ('number', 'name_arabic')
    list_filter = ('juz',)
    search_fields = ('name_arabic', 'name_english', 'number')
    ordering = ('number',)
    list_per_page = 114

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(n_students=Count('memorized_by', distinct=True))

    @admin.display(description='Memorized by', ordering='n_students')
    def memorized_by_count(self, obj):
        return obj.n_students
