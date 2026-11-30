import argparse
import unittest
from decimal import Decimal

from src.radar_app.cli_arguments import euro


class EuroTest(unittest.TestCase):
    def test_valid_amounts(self):
        for text, expected in (("0", Decimal("0")), ("2", Decimal("2")), ("2.50", Decimal("2.50")), (" 7 ", Decimal("7")), ("1e2", Decimal("1E+2"))):
            with self.subTest(text=text):
                self.assertEqual(euro(text), expected)

    def test_invalid_amounts_name_the_value(self):
        for text in ("veel", "", "  ", "2,50", "€2", "-0.01", "NaN", "Infinity", "-Infinity"):
            with self.subTest(text=text):
                with self.assertRaisesRegex(argparse.ArgumentTypeError, "geen geldig bedrag in euro"):
                    euro(text)

    def test_works_as_argparse_type(self):
        parser = argparse.ArgumentParser()
        parser.add_argument("--bedrag", type=euro, default=Decimal("1"))
        self.assertEqual(parser.parse_args(["--bedrag", "3.5"]).bedrag, Decimal("3.5"))
        self.assertEqual(parser.parse_args([]).bedrag, Decimal("1"))


if __name__ == "__main__":
    unittest.main()
