from contextlib import contextmanager
from contextvars import ContextVar

from django.db import models

_program = ContextVar('quran_program', default='summer')
_switch = ContextVar('quran_program_switch', default=False)


def current_program():
    return _program.get()


def switching_program():
    return _switch.get()


@contextmanager
def program_scope(code):
    token = _program.set(code)
    try:
        yield
    finally:
        _program.reset(token)


@contextmanager
def allow_program_switch():
    token = _switch.set(True)
    try:
        yield
    finally:
        _switch.reset(token)


class ProgramManager(models.Manager):
    """Legacy code defaults to summer; cross-program services use all_objects."""
    def get_queryset(self):
        return super().get_queryset().filter(program_id=current_program())


class ProgramRecord(models.Model):
    program = models.ForeignKey('morning.Program', on_delete=models.PROTECT, default=current_program)
    objects = ProgramManager()
    all_objects = models.Manager()

    def save(self, *args, **kwargs):
        # Imports must not turn a missing scoped PK into an overwrite in another program.
        if self.pk and not switching_program():
            previous = type(self).all_objects.filter(pk=self.pk).values_list('program_id', flat=True).first()
            if previous and previous != self.program_id:
                from django.core.exceptions import ValidationError
                raise ValidationError('تغيير برنامج سجل قائم يتم من خدمة الالتحاق فقط.')
        super().save(*args, **kwargs)

    class Meta:
        abstract = True
        base_manager_name = 'all_objects'
        default_manager_name = 'objects'
