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

    def test_robase_and_rblxvalue_writers_share_archive_branch_concurrency(self):
        robase_workflow = self.content
        rblxvalue_workflow = (
            WORKFLOW.parent / "rblxvalue-daily-history.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("group: rblxvalue-daily-history", robase_workflow)
        self.assertIn("group: rblxvalue-daily-history", rblxvalue_workflow)
        self.assertIn("cancel-in-progress: false", robase_workflow)
        self.assertIn("cancel-in-progress: false", rblxvalue_workflow)

    def test_persistent_history_branch_is_checked_out_before_append(self):
        checkout = self.content.index("- name: Checkout persistent daily-history branch")
        append = self.content.index("- name: Append validated daily weapon observations")
        self.assertLess(checkout, append)
        checkout_block = self.content[checkout:append]
        self.assertIn("ref: robase-daily-history", checkout_block)
        self.assertIn("path: robase-daily-history", checkout_block)
        self.assertIn("persist-credentials: true", checkout_block)

    def test_archive_append_precedes_previous_day_verification(self):
        append = self.content.index("- name: Append validated daily weapon observations")
        verify = self.content.index("- name: Verify previous completed-day selector against persistent archive")
        upload = self.content.index("- name: Upload diagnostic report")
        self.assertLess(append, verify)
        self.assertLess(verify, upload)

    def test_pricing_ci_scopes_live_222_validation_to_active_price_code(self):
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github"
            / "workflows"
            / "robase-pricing-tests.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("Detect active ROBASE pricing changes", workflow)
        self.assertIn("steps.active_robase_changes.outputs.required == 'true'", workflow)
        self.assertIn("Could not determine PR diff; keeping live validation enabled.", workflow)
        self.assertIn("tools/robase_prices.py", workflow)
        self.assertIn("tools/robase_identity.py", workflow)
        self.assertIn("tools/cash_market.py", workflow)
        self.assertIn('"tools/robase_daily_archive.py"', workflow)
        self.assertIn('"tests/test_robase_daily_archive.py"', workflow)
        self.assertIn("daily_archive == 'true'", workflow)
        self.assertIn("Dry-run full 214-weapon Chroma archive through Jina Reader", workflow)
        self.assertIn("python -m tools.robase_daily_archive", workflow)
        self.assertIn('archive["rows"] == 214 * 60', workflow)

    def test_pricing_ci_reuses_one_durable_catalogue_fetch_for_live_validation(self):
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github"
            / "workflows"
            / "robase-pricing-tests.yml"
        ).read_text(encoding="utf-8")
        prepare = workflow.split(
            "- name: Prepare durable source catalogues for live validation", 1
        )[1].split("- name:", 1)[0]
        dry_run = workflow.split(
            "- name: Dry-run full 214-weapon Chroma archive through Jina Reader", 1
        )[1].split("- name:", 1)[0]
        live = workflow.split(
            "- name: Validate the full 222-item snapshot through free Reader transport", 1
        )[1].split("- name:", 1)[0]
        self.assertIn("refs/heads/robase-prices", prepare)
        self.assertIn("refs/heads/state", prepare)
        self.assertIn("robase-daily-input/robase_prices.json", prepare)
        self.assertIn("robase-daily-input/bloxswaps_items.json", prepare)
        self.assertIn("test -s", prepare)
        self.assertIn("steps.active_robase_changes.outputs.daily_archive == 'true'", prepare)
        self.assertNotIn("git fetch", dry_run)
        self.assertNotIn("git fetch", live)
        self.assertIn("cp \"$RUNNER_TEMP/robase-daily-input/robase_prices.json\"", live)
        self.assertIn("tools.robase_prices --output", live)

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
        module = (Path(__file__).resolve().parents[1] / "tools" / "robase_daily_archive.py").read_text(encoding="utf-8")
        self.assertIn("weapons_daily_chromas_after_fees.csv", self.content)
        self.assertIn("chromas_price_after_fee", self.content)
        self.assertIn('"weapon_daily_chromas_archive"', module)
        self.assertIn('"weapon_chromas_archive"', module)
        self.assertIn("chromas_manifest_target", self.content)
        self.assertIn("data/chromas_manifest.json", self.content)
        self.assertIn('bat["chromas_sold"] != 9', self.content)
        self.assertIn('bat["cash_price_usd"] - 2.67', self.content)
        self.assertIn("Chroma.gg reference does not match the verified screenshot", self.content)
        self.assertIn('chromas_fields = [', self.content)
        self.assertIn('daily_fields = ["date", "chromas_sold", "chromas_price_after_fee"]', module)
        self.assertIn('"used_for_active_cash_pricing": False', module)
        self.assertIn("verify_bat_screenshot", module)
        self.assertIn('"matches_screenshot"', module)
        self.assertNotIn("tooltip_target_scan", self.content)

    def test_daily_archive_uses_jina_reader_and_exact_weapon_catalog_branches(self):
        self.assertIn("python -m tools.robase_daily_archive", self.content)
        self.assertIn("refs/heads/robase-prices", self.content)
        self.assertIn("refs/heads/state", self.content)
        self.assertIn("data/robase_prices.json", self.content)
        self.assertIn("data/bloxswaps_items.json", self.content)
        module = (Path(__file__).resolve().parents[1] / "tools" / "robase_daily_archive.py").read_text(encoding="utf-8")
        self.assertIn("JINA_REQUEST_INTERVAL_SECONDS = 3.2", module)
        self.assertIn("HISTORY_DAYS = 60", module)
        self.assertIn("API_LOOKBACK_DAYS = 365", module)
        self.assertIn("https://r.jina.ai/http://", module)
        self.assertIn("for item_slug in weapon_slugs", module)
        self.assertNotIn("for item_slug in all_slugs", module)
        self.assertIn("validate_chromas_series_against_snapshot", module)
        self.assertIn("despite verified 7D Chroma sales", module)
        self.assertIn("BloxSwaps catalogue is outside the 36-hour freshness window", module)
        self.assertIn('robase_catalog.get("price_basis") != "chromas_gg_7d_price"', module)
        self.assertIn("ROBASE catalogue snapshot is outside the 36-hour freshness window", module)
        self.assertIn("ROBASE catalogue contains duplicate or missing item slugs", module)
        self.assertEqual(35, int(re.search(r"timeout-minutes:\s*(\d+)", self.content).group(1)))

    def test_weapon_archive_gate_is_independent_of_non_weapon_catalogue_rows(self):
        module = (Path(__file__).resolve().parents[1] / "tools" / "robase_daily_archive.py").read_text(encoding="utf-8")
        self.assertIn("len(weapon_slugs) != EXPECTED_WEAPON_COUNT", module)
        self.assertIn("EXPECTED_WEAPON_COUNT = 214", module)
        self.assertNotIn("all_catalog_complete", module)

    def test_daily_archive_does_not_depend_on_blocked_item_page_routes(self):
        module = (Path(__file__).resolve().parents[1] / "tools" / "robase_daily_archive.py").read_text(encoding="utf-8")
        self.assertIn('homepage_document = fetcher(ROOT + "/")', module)
        self.assertIn("parse_chromas_fee_from_reader_text(homepage_document)", module)
        self.assertIn('f"{ROOT}/api.php?item={quote(item_slug, safe=\'\')}&days={API_LOOKBACK_DAYS}"', module)
        self.assertNotIn('f"{ROOT}/item/{item_slug}', module)
        self.assertNotIn('base = f"https://robase.gg/item/', self.content)

    def test_absent_chromas_series_is_recorded_as_zero_sales_not_missing_catalogue(self):
        module = (Path(__file__).resolve().parents[1] / "tools" / "robase_daily_archive.py").read_text(encoding="utf-8")
        chart_module = (Path(__file__).resolve().parents[1] / "tools" / "robase_daily_chart_prices.py").read_text(encoding="utf-8")
        self.assertIn("chromas_points_or_empty(markets)", module)
        self.assertIn("ROBASE Chroma.gg series must be a list or null", chart_module)
        self.assertIn('"scan_errors": scan_errors[:50]', module)

    def test_post_append_verification_requires_full_weapon_coverage(self):
        verify_start = self.content.index("- name: Verify previous completed-day selector")
        verify_end = self.content.index("- name: Upload diagnostic report", verify_start)
        verify_block = self.content[verify_start:verify_end]
        self.assertIn("load_exact_previous_day_prices", verify_block)
        self.assertIn("len(prices) != 214", verify_block)

