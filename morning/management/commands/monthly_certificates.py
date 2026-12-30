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
        parser.add_argument('--template', type=int, required=True)
        parser.add_argument('--actor', required=True, help='General manager username')

    def handle(self, *args, **options):
        try:
            month = date.fromisoformat(options['month'] + '-01') if options['month'] else (timezone.localdate().replace(day=1) - timedelta(days=1)).replace(day=1)
            actor = User.objects.get(username=options['actor'], role='general_manager', is_active=True)
            template = CertificateTemplate.all_objects.get(pk=options['template'], program_id='morning')
            count = issue_monthly(actor, month, template)
        except (ValueError, User.DoesNotExist, CertificateTemplate.DoesNotExist, ValidationError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(self.style.SUCCESS(f'Issued {count} certificates for {month:%Y-%m}.'))
