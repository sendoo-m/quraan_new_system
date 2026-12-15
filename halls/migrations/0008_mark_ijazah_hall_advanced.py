from django.db import migrations


def mark(apps, schema_editor):
    """قاعة «الإجازات والختمة» قاعة مستوى أعلى (طلب الإدارة)."""
    Hall = apps.get_model('halls', 'Hall')
    Hall.objects.filter(name__contains='الإجازات والختمة').update(is_advanced=True)


class Migration(migrations.Migration):
    dependencies = [('halls', '0007_hall_is_advanced')]
    operations = [migrations.RunPython(mark, migrations.RunPython.noop)]
