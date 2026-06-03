import unittest

from serialtool.formatting import (
    BG_BLUE,
    BG_DEFAULT,
    FG_GREEN,
    FG_RED,
    FG_WHITE,
    FG_YELLOW,
    RESET,
    bytes_to_hex,
    colorize_text,
    format_line,
)


class FormattingTests(unittest.TestCase):
    def test_plain_error_word_does_not_color_without_bracket_level(self):
        text = colorize_text("boot error happened", color=True)
        self.assertEqual(text, "boot error happened")

    def test_colorize_bracket_info_line(self):
        text = colorize_text("[I] boot: Enabling RNG early entropy source...", color=True)
        self.assertTrue(text.startswith(FG_GREEN))

    def test_colorize_bracket_warning_line_case_insensitive(self):
        text = colorize_text("[w] boot: WDT rst info", color=True)
        self.assertTrue(text.startswith(FG_YELLOW))

    def test_colorize_bracket_error_has_priority(self):
        text = colorize_text("[I] startup [E] failed", color=True)
        self.assertTrue(text.startswith(FG_RED))

    def test_front_color_tag(self):
        text = colorize_text("[F_WHITE]visible[RESET]", color=True)
        self.assertEqual(text, f"{FG_WHITE}visible{RESET}")

    def test_background_color_tag(self):
        text = colorize_text("[B_BLUE]panel[B_NULL]", color=True)
        self.assertEqual(text, f"{BG_BLUE}panel{BG_DEFAULT}{RESET}")

    def test_color_tag_is_case_insensitive(self):
        text = colorize_text("[f_green]ok", color=True)
        self.assertEqual(text, f"{FG_GREEN}ok{RESET}")

    def test_color_tags_are_removed_when_color_disabled(self):
        text = colorize_text("[F_RED]error[RESET]", color=False)
        self.assertEqual(text, "error")

    def test_non_bracket_esp_idf_style_is_not_special_cased(self):
        text = colorize_text("I (86) boot: Enabling RNG early entropy source...", color=True)
        self.assertEqual(text, "I (86) boot: Enabling RNG early entropy source...")

    def test_hex_format(self):
        self.assertEqual(bytes_to_hex(b"\x01\x02\xff"), "01 02 ff")

    def test_format_line_no_color(self):
        line = format_line(ts=0, direction="rx", data=b"OK\n", text="OK", timestamp=False, color=False)
        self.assertEqual(line, "RX OK")


if __name__ == "__main__":
    unittest.main()
