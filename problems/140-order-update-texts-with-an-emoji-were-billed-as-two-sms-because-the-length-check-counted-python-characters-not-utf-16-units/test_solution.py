import unittest

from solution import (
    fit_one_segment,
    naive_trim,
    sms_segments,
    trim_to_utf16_units,
    utf16_units,
)

PACKAGE = "\U0001F4E6"       # 📦, outside the BMP: 2 UTF-16 units
TRUCK = "\U0001F69A"         # 🚚, 2 units
CHECK = "\u2705"             # ✅, inside the BMP: 1 unit


def order_update(length: int) -> str:
    """A realistic emoji message padded to ``length`` code points."""
    text = PACKAGE + " Your order is on the way " + TRUCK + " track it in the app, ref "
    return (text + "A" * length)[:length]


class ReproduceProblem(unittest.TestCase):
    def test_naive_trim_leaves_message_longer_than_one_segment(self):
        trimmed = naive_trim(order_update(90))
        self.assertEqual(len(trimmed), 70)
        self.assertEqual(utf16_units(trimmed), 72)

    def test_naive_trimmed_message_is_billed_as_two_segments(self):
        self.assertEqual(sms_segments(naive_trim(order_update(90))), 2)


class FixLengthCounting(unittest.TestCase):
    def test_astral_emoji_counts_as_two_units(self):
        self.assertEqual(utf16_units(PACKAGE), 2)

    def test_bmp_symbol_counts_as_one_unit(self):
        self.assertEqual(utf16_units(CHECK), 1)

    def test_plain_ascii_uses_the_160_character_gsm_limit(self):
        self.assertEqual(sms_segments("A" * 160), 1)
        self.assertEqual(sms_segments("A" * 161), 2)

    def test_long_unicode_message_uses_67_units_per_part(self):
        self.assertEqual(sms_segments(CHECK * 134), 2)
        self.assertEqual(sms_segments(CHECK * 135), 3)


class FixTrimming(unittest.TestCase):
    def test_trimmed_emoji_message_fits_one_segment(self):
        trimmed = fit_one_segment(order_update(90))
        self.assertLessEqual(utf16_units(trimmed), 70)
        self.assertEqual(sms_segments(trimmed), 1)
        self.assertTrue(trimmed.endswith("…"))

    def test_emoji_is_never_split_in_half(self):
        # Room for 3 units: "A" + 📦 fits, the next 📦 would need 2 more.
        self.assertEqual(trim_to_utf16_units("A" + PACKAGE * 2, 3), "A" + PACKAGE)
        self.assertEqual(trim_to_utf16_units("A" + PACKAGE * 2, 4), "A" + PACKAGE)

    def test_message_that_already_fits_is_unchanged(self):
        short = PACKAGE + " Delivered"
        self.assertEqual(fit_one_segment(short), short)

    def test_long_gsm_message_is_trimmed_without_switching_to_unicode(self):
        trimmed = fit_one_segment("Order shipped. " * 20)
        self.assertEqual(len(trimmed), 160)
        self.assertEqual(sms_segments(trimmed), 1)


if __name__ == "__main__":
    unittest.main()
