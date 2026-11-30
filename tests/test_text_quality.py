import unittest

from src.radar_app import text_quality


class EnoughTextTest(unittest.TestCase):
    def test_extracted_page_text_counts(self):
        self.assertTrue(text_quality.has_full_text({"source_id": "foodnavigator", "text_status": "available"}))

    def test_full_text_in_the_feed_counts(self):
        record = {"source_id": "foodnavigator", "text_status": "limited", "content_fetch_status": "rss_sufficient"}
        self.assertEqual(text_quality.full_text_reason(record), "volledige tekst in de feed")

    def test_summary_counts_after_a_text_attempt(self):
        for status in ("too_thin", "provider_error", "UNKNOWN", None):
            record = {"source_id": "foodnavigator", "text_status": "limited", "content_fetch_status": status, "content": "x" * 400}
            self.assertEqual(text_quality.full_text_reason(record), "samenvatting", status)

    def test_short_summary_or_no_text_attempt_does_not_count(self):
        record = {"source_id": "foodnavigator", "text_status": "limited", "content_fetch_status": "too_thin", "content": "kort"}
        self.assertFalse(text_quality.has_full_text(record))
        self.assertFalse(text_quality.has_full_text({**record, "content": "x" * 2000, "content_fetch_status": "feed_only"}))
        self.assertFalse(text_quality.has_full_text({"source_id": "foodnavigator", "text_status": "missing"}))

    def test_europe_pmc_abstract_counts_when_long_enough(self):
        record = {"source_id": "v5_europepmc_food_biotech", "text_status": "limited", "content": "a" * 400}
        self.assertEqual(text_quality.full_text_reason(record), "wetenschappelijke samenvatting")
        self.assertFalse(text_quality.has_full_text({**record, "content": "kort"}))
        self.assertTrue(text_quality.has_full_text({**record, "content": None}, content_chars=300))

    def test_invalid_input(self):
        self.assertFalse(text_quality.has_full_text(None))


if __name__ == "__main__":
    unittest.main()
