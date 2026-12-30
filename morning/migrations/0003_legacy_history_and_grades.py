from datetime import datetime, time
from django.db import migrations
from django.utils import timezone


def backfill(apps, schema_editor):
    db = schema_editor.connection.alias
    Stage = apps.get_model('morning', 'EducationStage')
    Grade = apps.get_model('morning', 'GradeLevel')
    previous = None
    stages = [('تمهيدي', ['تمهيدي']), ('رياض أطفال', ['الأول', 'الثاني']),
              ('ابتدائي', ['الأول', 'الثاني', 'الثالث', 'الرابع', 'الخامس', 'السادس']),
              ('إعدادي', ['الأول', 'الثاني', 'الثالث']), ('ثانوي', ['الأول', 'الثاني', 'الثالث'])]
    for order, (name, grades) in enumerate(stages):
        stage, _ = Stage.objects.using(db).get_or_create(name=name, defaults={'order': order})
        for index, label in enumerate(grades):
            grade, _ = Grade.objects.using(db).get_or_create(stage=stage, name=label, defaults={
                'order': index, 'is_final': order == 4 and index == 2})
            if previous:
                Grade.objects.using(db).filter(pk=previous.pk).update(next_grade_id=grade.pk)
            previous = grade
    Settings = apps.get_model('accounts', 'SiteSettings')
    settings = Settings.objects.using(db).filter(pk=1).first()
    if settings:
        apps.get_model('morning', 'Program').objects.using(db).filter(pk='summer').update(
            starts_at=settings.attendance_start_time, late_minutes=settings.late_threshold_minutes)
    Enrollment = apps.get_model('morning', 'ProgramEnrollment')
    Placement = apps.get_model('morning', 'PlacementLog')
    Student = apps.get_model('students', 'Student')
    for student in Student.objects.using(db).all().iterator():
        start = timezone.make_aware(datetime.combine(student.registration_date, time.min))
        enrollment, _ = Enrollment.objects.using(db).get_or_create(student_id=student.pk, program_id='summer', period='legacy',
            defaults={'hall_id': student.hall_id, 'status': student.status, 'started_at': start})
        if student.hall_id:
            Placement.objects.using(db).get_or_create(enrollment=enrollment, hall_id=student.hall_id,
                defaults={'starts_on': student.registration_date})
    Evaluation = apps.get_model('evaluations', 'StudentEvaluation')
    for evaluation in Evaluation.objects.using(db).select_related('student').iterator():
        Evaluation.objects.using(db).filter(pk=evaluation.pk).update(hall_snapshot_id=evaluation.student.hall_id)


class Migration(migrations.Migration):
    dependencies = [
        ('morning', '0002_enrollments'),
        ('accounts', '0009_sitesettings_morning_enabled_and_more'),
        ('attendance', '0005_alter_staffattendance_options_and_more'),
        ('evaluations', '0006_alter_audioupload_options_and_more'),
    ]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
