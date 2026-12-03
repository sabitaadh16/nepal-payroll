from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from payroll.payslips import finalized_payslips, render_standalone


SAMPLES = {
    "DEMO-001": "2026-12-demo-001-ssf",
    "DEMO-003": "2026-12-demo-003-non-ssf",
    "DEMO-002": "2026-12-demo-002-progressive-tax",
}


class Command(BaseCommand):
    help = "Export three standalone HTML payslips from finalized December 2026 demo payroll."

    def add_arguments(self, parser):
        parser.add_argument("--output-dir", type=Path, default=settings.BASE_DIR / "sample_payslips")

    def handle(self, *args, **options):
        records = finalized_payslips().filter(
            month=date(2026, 12, 1), employee_snapshot__employee_id__in=list(SAMPLES)
        )
        by_id = {record.employee_snapshot["employee_id"]: record for record in records}
        missing = SAMPLES.keys() - by_id.keys()
        if missing:
            raise CommandError(f"Missing finalized December payroll for {', '.join(sorted(missing))}.")

        output_dir = options["output_dir"]
        output_dir.mkdir(parents=True, exist_ok=True)
        for employee_id, filename in SAMPLES.items():
            target = output_dir / f"{filename}.html"
            html = render_standalone(by_id[employee_id])
            if not target.exists() or target.read_text(encoding="utf-8") != html:
                target.write_text(html, encoding="utf-8", newline="")
            self.stdout.write(str(target))
