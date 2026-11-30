import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone

from gh_pr_audit.audit import PR, collect_prs, find_stale, format_report, main, parse_prs, redact

SAMPLE = json.dumps([{
    "number": 12, "title": "Fix redirect", "url": "https://github.com/o/r/pull/12",
    "isDraft": False, "updatedAt": "2026-11-20T10:00:00Z",
    "repository": {"nameWithOwner": "o/r"}, "author": {"login": "alice"},
}])


class RedactTest(unittest.TestCase):
    def test_redacts_token_prefixes(self):
        prefixes = ["gho_", "ghp_", "ghu_", "ghs_", "ghr_", "github_pat_"]
        result = redact(" ".join(p + "secret123" for p in prefixes))
        for prefix in prefixes:
            self.assertNotIn(prefix + "secret123", result)
        self.assertEqual(result.count("[REDACTED]"), len(prefixes))

    def test_redacts_url_userinfo(self):
        self.assertEqual(redact("https://x-access-token:secret123@github.com/org/repo"),
                         "https://x-access-token:[REDACTED]@github.com/org/repo")

    def test_preserves_unrelated_text(self):
        self.assertEqual(redact("ordinary error message"), "ordinary error message")


class ParsePrsTest(unittest.TestCase):
    def test_extracts_search_fields_into_pr(self):
        prs = parse_prs(SAMPLE)
        self.assertEqual(len(prs), 1)
        pr = prs[0]
        self.assertEqual(pr.repo, "o/r")
        self.assertEqual(pr.number, 12)
        self.assertEqual(pr.url, "https://github.com/o/r/pull/12")
        self.assertFalse(pr.is_draft)
        self.assertEqual(pr.author, "alice")
        self.assertEqual(pr.updated_at, datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc))


class CollectPrsTest(unittest.TestCase):
    def test_deduplicates_across_roles_and_forwards_limit(self):
        calls = []
        def runner(args):
            calls.append(args)
            joined = " ".join(args)
            return SAMPLE if "--author" in joined or "--review-requested" in joined else "[]"
        prs = collect_prs(runner=runner, limit=25)
        self.assertEqual(len(prs), 1)
        self.assertEqual(len(calls), 3)
        self.assertTrue(all("--limit" in c and "25" in c for c in calls))


class FindStaleTest(unittest.TestCase):
    def test_flags_only_prs_older_than_threshold(self):
        now = datetime(2026, 11, 30, tzinfo=timezone.utc)
        recent = PR("o/r", 1, "new", "https://github.com/o/r/pull/1", False, "alice", now-timedelta(days=29))
        old = PR("o/r", 2, "old", "https://github.com/o/r/pull/2", False, "alice", now-timedelta(days=31))
        self.assertEqual(find_stale([recent, old], days=30, now=now), [old])


class FormatReportTest(unittest.TestCase):
    def test_report_includes_links_and_stale_count(self):
        now = datetime(2026, 11, 30, tzinfo=timezone.utc)
        pr = PR("o/r", 7, "Fix", "https://github.com/o/r/pull/7", False, "alice", now-timedelta(days=40))
        text = format_report([pr], [pr], days=30, now=now)
        self.assertIn("# PR audit", text)
        self.assertIn("https://github.com/o/r/pull/7", text)
        self.assertIn("1 open PR", text)
        self.assertIn("1 stale PR", text)


class MainTest(unittest.TestCase):
    def test_json_output_is_machine_readable(self):
        def runner(args):
            return SAMPLE if "--author" in " ".join(args) else "[]"
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--format", "json"], runner=runner)
        payload = json.loads(out.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(payload["total"], 1)


if __name__ == "__main__":
    unittest.main()
