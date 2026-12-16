from django.db import migrations


def seed(apps, schema_editor):
    from certificates.defaults import BUILTIN_WORDINGS
    W = apps.get_model('certificates', 'CertificateWording')
    for title, before, after in BUILTIN_WORDINGS:
        W.objects.get_or_create(title=title, is_builtin=True, defaults={'before_name': before, 'after_name': after})


class Migration(migrations.Migration):
    dependencies = [('certificates', '0001_initial')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
