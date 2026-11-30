import unittest

from src.radar_app.content_cleaning import clean_content


class CleanContentTest(unittest.TestCase):
    def test_empty_input_gives_empty_text(self):
        for value in (None, "", "   ", "\n\n", "<p></p>"):
            with self.subTest(value=value):
                self.assertEqual(clean_content(value), "")

    def test_plain_text_stays_the_same(self):
        self.assertEqual(clean_content("Een bedrijf bouwt een fermentatiefabriek."), "Een bedrijf bouwt een fermentatiefabriek.")

    def test_tags_are_removed_and_whitespace_is_collapsed(self):
        self.assertEqual(clean_content("<p>Eerste   zin.</p>\n\n<p>Tweede\tzin.</p>"), "Eerste zin. Tweede zin.")

    def test_script_and_style_blocks_are_removed_with_their_content(self):
        raw = "Voor<script type='x'>alert(1)</script><style>p {color: red}</style>Na"
        self.assertEqual(clean_content(raw), "Voor Na")

    def test_escaped_markup_is_cleaned_after_unescaping(self):
        self.assertEqual(clean_content("&lt;b&gt;Vet&lt;/b&gt; &amp; krachtig"), "Vet & krachtig")

    def test_urls_and_image_names_are_removed(self):
        raw = "Zie https://voorbeeld.nl/pagina?x=1 en www.voorbeeld.nl en foto.jpg voor meer."
        self.assertEqual(clean_content(raw), "Zie en en voor meer.")

    def test_images_and_figures_are_removed(self):
        raw = "Tekst <img src='a.png' alt='x'> en <figure><img src='b.png'><figcaption>Bijschrift</figcaption></figure> einde"
        self.assertEqual(clean_content(raw), "Tekst en einde")

    def test_caption_and_feed_boilerplate_lines_are_dropped(self):
        raw = "\n".join([
            "Echte zin over productie.",
            "Photo by Iemand",
            "The post appeared first on Blog",
            "Read more at voorbeeld",
            "Originally published at ergens",
            "Tweede echte zin.",
        ])
        self.assertEqual(clean_content(raw), "Echte zin over productie. Tweede echte zin.")

    def test_filler_words_are_removed(self):
        self.assertEqual(clean_content("Nieuws. Click here voor de RSS newsletter."), "Nieuws. voor de .")

    def test_copyright_prefix_is_removed_from_a_line(self):
        self.assertEqual(clean_content("© Reuters Nieuwe fabriek geopend."), "Nieuwe fabriek geopend.")

    def test_copyright_prefix_stops_at_the_first_capitalised_word_as_in_v3(self):
        # Overgenomen V3-gedrag: de regel is lui en verwijdert alleen tot het eerste woord dat met een hoofdletter begint.
        self.assertEqual(clean_content("© Voorbeeld Bedrijf B.V. Nieuwe fabriek geopend."), "Bedrijf B.V. Nieuwe fabriek geopend.")

    def test_result_is_stable_when_cleaned_twice(self):
        raw = "<div>© Test Corp Nieuwe stap.</div>\n<script>x()</script>\nPhoto by A\nTweede https://x.nl zin."
        once = clean_content(raw)
        self.assertEqual(clean_content(once), once)


if __name__ == "__main__":
    unittest.main()
