"""Regression guards for the daily ROBASE archive workflow ordering and timezone."""

from pathlib import Path
import re
import textwrap

from test_support import IsolatedDataTestCase


WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "robase-daily-history.yml"


class DailyArchiveWorkflowTests(IsolatedDataTestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = WORKFLOW.read_text(encoding="utf-8")

    def test_archive_append_precedes_previous_day_verification(self):
        append = self.content.index("- name: Append validated daily weapon observations")
        verify = self.content.index("- name: Verify previous completed-day selector against persistent archive")
        upload = self.content.index("- name: Upload diagnostic report")
        self.assertLess(append, verify)
        self.assertLess(verify, upload)

    def test_all_embedded_python_scripts_compile(self):
        scripts = re.findall(r"python - <<'PY'\n(.*?)\n\s*PY(?:\n|$)", self.content, re.DOTALL)
        self.assertTrue(scripts, "expected embedded Python scripts in the workflow")
        for index, script in enumerate(scripts, start=1):
            with self.subTest(script=index):
                compile(textwrap.dedent(script), f"robase-daily-history-{index}", "exec")

    def test_archive_uses_algeria_local_calendar_day(self):
        self.assertIn('datetime.now(ZoneInfo("Africa/Algiers"))', self.content)
        self.assertNotIn("today_utc = datetime.now(timezone.utc).date()", self.content)

    def test_append_requires_previous_completed_day_in_incoming_matrix(self):
        self.assertIn("max(incoming_chromas_days) != yesterday_key", self.content)
        self.assertIn("yesterday_key not in incoming_chromas_days", self.content)
        self.assertIn("Expected exactly 214 exact Chroma.gg weapon identities", self.content)

    def test_append_rejects_non_canonical_dates(self):
        self.assertIn("parsed_day.isoformat() != day", self.content)

    def test_post_append_verification_requires_manifest_consistency(self):
        verify_start = self.content.index("- name: Verify previous completed-day selector")
        verify_end = self.content.index("- name: Upload diagnostic report", verify_start)
        verify_block = self.content[verify_start:verify_end]
        self.assertIn('manifest.get("last_date") != target', verify_block)
        self.assertIn('manifest.get("daily_rows") != manifest.get("dates_covered", 0) * 214', verify_block)

    def test_daily_archive_contains_chromas_only_weapon_series_and_screenshot_gate(self):
        self.assertIn("weapons_daily_chromas_after_fees.csv", self.content)
        self.assertIn("chromas_price_after_fee", self.content)
        self.assertIn("weapon_chromas_archive_complete", self.content)
        self.assertIn("chromas_manifest_target", self.content)
        self.assertIn("data/chromas_manifest.json", self.content)
        self.assertIn('bat["chromas_sold"] != 9', self.content)
        self.assertIn('bat["cash_price_usd"] - 2.67', self.content)
        self.assertIn("Chroma.gg reference does not match the verified screenshot", self.content)
        self.assertIn('csv_fields = ["date", "chromas_sold", "chromas_price_after_fee"]', self.content)
        self.assertIn('"used_for_active_cash_pricing": False', self.content)
        self.assertNotIn("tooltip_target_scan", self.content)

    def test_non_weapon_page_errors_do_not_block_the_214_weapon_archive(self):
        self.assertIn('error.get("slug") in weapon_robase_slugs', self.content)
        self.assertIn("and not weapon_scan_errors", self.content)
        gate_start = self.content.index("weapon_archive_complete = (")
        gate_end = self.content.index("\n          )", gate_start) + len("\n          )")
        weapon_gate = self.content[gate_start:gate_end]
        self.assertNotIn("all_catalog_complete", weapon_gate)

    def test_daily_archive_bootstraps_from_homepage_not_blocked_item_route(self):
        self.assertIn('base = "https://robase.gg/"', self.content)
        self.assertIn("home_html = html", self.content)
        self.assertIn("home_parser = parser", self.content)
        self.assertNotIn('base = f"https://robase.gg/item/{slug}?days=365"', self.content)
        self.assertNotIn('home_html = get("https://robase.gg/", 5_000_000)', self.content)

    def test_absent_chromas_series_is_recorded_as_zero_sales_not_missing_catalogue(self):
        self.assertIn("chromas_points_or_empty(item_data[\"markets\"])", self.content)
        self.assertIn('"scan_error_count": len(scan_errors)', self.content)
        self.assertIn('"scan_errors": scan_errors[:50]', self.content)
        self.assertIn("ROBASE Chroma.gg series must be a list or null", (Path(__file__).resolve().parents[1] / "tools" / "robase_daily_chart_prices.py").read_text(encoding="utf-8"))

    def test_post_append_verification_requires_full_weapon_coverage(self):
        verify_start = self.content.index("- name: Verify previous completed-day selector")
        verify_end = self.content.index("- name: Upload diagnostic report", verify_start)
        verify_block = self.content[verify_start:verify_end]
        self.assertIn("load_exact_previous_day_prices", verify_block)
        self.assertIn("len(prices) != 214", verify_block)

