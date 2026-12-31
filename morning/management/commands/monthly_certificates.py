from datetime import date, timedelta
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from accounts.models import User
from certificates.models import CertificateTemplate
from morning.services import issue_monthly


class Command(BaseCommand):
    help = 'Issue completed month morning certificates, honoring director exclusions; safe to rerun.'

    def add_arguments(self, parser):
        parser.add_argument('--month', help='YYYY-MM; defaults to previous month')
        targets = parser.add_mutually_exclusive_group(required=True)
        targets.add_argument('--template', type=int)
        targets.add_argument('--all-templates', action='store_true', help='Issue all base designs, most specific grade first')
        parser.add_argument('--actor', required=True, help='General manager username')

    def handle(self, *args, **options):
        try:
            month = date.fromisoformat(options['month'] + '-01') if options['month'] else (timezone.localdate().replace(day=1) - timedelta(days=1)).replace(day=1)
            actor = User.objects.get(username=options['actor'], role='general_manager', is_active=True)
            if options['all_templates']:
                from morning.certificate_forms import base_templates
                templates = list(base_templates().select_related('morning_target').order_by('-updated_at'))
                def priority(template):
                    target = getattr(template, 'morning_target', None)
                    return (4 if target and target.grade_id else 0) + (2 if target and target.stage_id else 0) + bool(template.target_gender)
                templates.sort(key=priority, reverse=True)
            else:
                templates = [CertificateTemplate.all_objects.get(pk=options['template'], program_id='morning')]
            count = sum(issue_monthly(actor, month, template) for template in templates)
        except (ValueError, User.DoesNotExist, CertificateTemplate.DoesNotExist, ValidationError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f'Issued {count} certificates for {month:%Y-%m}.'))
