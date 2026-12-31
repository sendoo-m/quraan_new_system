from django.core.management.base import BaseCommand
from django.db.models import Count

from certificates.models import CertificateTemplate, IssuedCertificate
from students.models import Student


class Command(BaseCommand):
    help = 'Read-only certificate diagnostics; counts only, without names or phone numbers.'

    def add_arguments(self, parser):
        parser.add_argument('--program', choices=['morning', 'summer'], default='morning')

    def handle(self, *args, **options):
        program = options['program']
        certificates = IssuedCertificate.all_objects.filter(program_id=program)
        total = certificates.count()
        published = certificates.filter(template__is_published=True).count()
        self.stdout.write(f'Program: {program}')
        self.stdout.write(f'Students: {Student.all_objects.filter(program_id=program).count()}')
        self.stdout.write(f'Templates: {CertificateTemplate.all_objects.filter(program_id=program).count()}')
        self.stdout.write(f'Issued: {total} | Published: {published} | Hidden: {total-published}')
        if not total:
            self.stdout.write('NO_ISSUED_CERTIFICATES: create a design, then issue certificates for an eligible month.')
        elif not published:
            self.stdout.write('ALL_CERTIFICATES_HIDDEN: publish the issued design or monthly batch.')
        else:
            self.stdout.write('Published certificates are searchable; check selected program, recorded phone, and at least two name words.')
        if program == 'morning':
            self.stdout.write('Monthly awards by month:')
            rows = certificates.filter(monthlyaward__isnull=False).values('monthlyaward__batch__month').annotate(n=Count('pk')).order_by('-monthlyaward__batch__month')
            for row in rows:
                self.stdout.write(f"{row['monthlyaward__batch__month']:%Y-%m}: {row['n']}")
