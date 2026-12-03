from datetime import date
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from payroll.models import FiscalYear, PayrollRun
from payroll.processing import create_draft, finalize_run
from payroll.services import PayrollConfigurationError


class Command(BaseCommand):
    help = "Migrate, seed and finalize the December 2026 demo, then export sample HTML payslips."

    def add_arguments(self, parser):
        parser.add_argument("--output-dir", type=Path)

    def handle(self, *args, **options):
        call_command("migrate", interactive=False, stdout=self.stdout)
        call_command("seed_demo", stdout=self.stdout)
        month = date(2026, 12, 1)
        try:
            with transaction.atomic():
                runs = PayrollRun.objects.filter(month=month)
                if not runs.exists():
                    run = create_draft(month, FiscalYear.objects.get(name="2083/84"))
                    finalize_run(run.pk)
                elif runs.filter(status=PayrollRun.Status.DRAFT).exists():
                    raise CommandError("Review or discard existing December drafts before preparing samples.")
        except PayrollConfigurationError as exc:
            raise CommandError(str(exc)) from exc
        export_options = {"stdout": self.stdout}
        if options["output_dir"] is not None:
            export_options["output_dir"] = options["output_dir"]
        call_command("export_sample_payslips", **export_options)
