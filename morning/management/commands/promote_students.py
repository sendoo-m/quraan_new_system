from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from morning.models import AcademicYear
from morning.services import promote, promotion_plan


class Command(BaseCommand):
    help = 'Promote morning students once per academic year, retaining summer participation and history.'

    def add_arguments(self, parser):
        parser.add_argument('--from-year', required=True, help='Academic year name')
        parser.add_argument('--to-year', required=True, help='Academic year name')
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        try:
            source = AcademicYear.objects.get(name=options['from_year'])
            target = AcademicYear.objects.get(name=options['to_year'])
            if options['dry_run']:
                rows = promotion_plan(source, target)
                for row in rows:
                    self.stdout.write(f'{row.student_id}: {row.grade} -> {"archived" if row.grade.is_final else row.grade.next_grade}')
                self.stdout.write(f'DRY RUN: {len(rows)} students; no changes.')
            else:
                self.stdout.write(self.style.SUCCESS(f'Promoted/archived: {promote(source, target)}'))
        except (AcademicYear.DoesNotExist, ValidationError) as error:
            raise CommandError(str(error)) from error
