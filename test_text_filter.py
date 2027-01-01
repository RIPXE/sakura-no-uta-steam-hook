import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from text_filter import ArtemisTextFilter


GOOD = "2:25FB8:14015AFBA:1401A5771:0:Artemis:HS65001#-44@14015AFBA"
NOISE = "3:25FB8:14015AFBA:1401A5C02:0:Artemis:HS65001#-44@14015AFBA"
M = "「」（）『』"

CHOICE_FRAME = (
    M
    + "我其实也挺感谢你的。要是现在不照办，谁知道你之后会怎么说我。"
)
CHOICE_TEXT = (
    "【选择】1. 我其实也挺感谢你的。"
    " 2. 要是现在不照办，谁知道你之后会怎么说我。"
)
CHOSEN_LINE = "直哉「要是现在不照办，谁知道你之后会怎么说我。」"


class ArtemisTextFilterTest(unittest.TestCase):
    def setUp(self):
        self.filter = ArtemisTextFilter()

    def test_accepts_verified_text_context(self):
        self.assertEqual(self.filter.clean(GOOD, "直哉「测试。」"), "直哉「测试。」")

    def test_accepts_unquoted_choice_or_narration(self):
        self.assertEqual(self.filter.clean(GOOD, "去教会"), "去教会")
        self.assertEqual(self.filter.clean(GOOD, "去医院等"), "去医院等")

    def test_rejects_other_context(self):
        self.assertIsNone(self.filter.clean(NOISE, "x\x148@"))

    def test_rejects_history_and_symbols(self):
        self.assertIsNone(self.filter.clean(GOOD, "2026/12/21 17:42ＯＰ自那一天以来……"))
        self.assertIsNone(self.filter.clean(GOOD, M))

    def test_dialogue_mentioning_a_date_is_not_history(self):
        line = "直哉「2026/12/21 17:42，我到了教堂。」"
        self.assertEqual(self.filter.clean(GOOD, line), line)

    def test_narration_starting_with_a_date_without_a_timestamp_is_not_history(self):
        narration = "2026/12/21，我第一次来到这里。"
        self.assertEqual(self.filter.clean(GOOD, narration), narration)

    def test_rejects_consecutive_duplicate(self):
        self.assertIsNotNone(self.filter.clean(GOOD, "神父「当然。」"))
        self.assertIsNone(self.filter.clean(GOOD, "神父「当然。」"))

    def test_emits_only_new_segments_from_cumulative_frame(self):
        first = self.filter.clean(GOOD, "直哉「蓝！」蓝「什么……！」")
        self.assertEqual(first, "直哉「蓝！」\n蓝「什么……！」")
        second = self.filter.clean(GOOD, "蓝「什么……！」直哉「抱歉。」")
        self.assertEqual(second, "直哉「抱歉。」")

    def test_history_frame_is_dropped_without_suppressing_later_replay(self):
        history = M + M + "直哉「蓝！」蓝「什么……！」"
        self.assertIsNone(self.filter.clean(GOOD, history))
        # A rollback/backlog jump replays the scene as plain frames; the
        # history panel must not make that replay look "already seen".
        self.assertEqual(
            self.filter.clean(GOOD, "蓝「什么……！」直哉「蓝！」"),
            "蓝「什么……！」\n直哉「蓝！」",
        )

    def test_multi_marker_backlog_frame_is_dropped_without_seeding(self):
        history = (
            M + M + M + "直哉「嗯？」真琴「怎么了？」直哉「这套衣服的面料是不是和平时那套不太一样？」"
        )
        self.assertIsNone(self.filter.clean(GOOD, history))
        self.assertEqual(self.filter.clean(GOOD, "直哉「嗯？」"), "直哉「嗯？」")
        self.assertEqual(self.filter.clean(GOOD, "真琴「怎么了？」"), "真琴「怎么了？」")

    def test_select_label_with_known_option_is_artifact_without_being_seen(self):
        self.assertIsNone(
            self.filter.clean(GOOD, "选择要是现在不照办，谁知道你之后会怎么说我。")
        )

    def test_marker_only_frame_is_ignored(self):
        self.assertIsNone(self.filter.clean(GOOD, M))
        self.assertIsNone(self.filter.clean(GOOD, M + M + M))
        self.assertIsNone(self.filter.clean(GOOD, "　　　　　　" + M))

    def test_single_marker_message_layer_is_new_text(self):
        # A fresh message layer starts with the indent sample; the line after a
        # choice is new content, not history.
        self.assertEqual(self.filter.clean(GOOD, M + "直哉「旧句。」"), "直哉「旧句。」")
        self.assertEqual(self.filter.clean(GOOD, "直哉「旧句。」蓝「新句。」"), "蓝「新句。」")

    def test_choice_frame_emits_each_option_separately(self):
        self.assertEqual(self.filter.clean(GOOD, CHOICE_FRAME), CHOICE_TEXT)

    def test_choice_frame_replay_is_suppressed(self):
        self.assertEqual(self.filter.clean(GOOD, CHOICE_FRAME), CHOICE_TEXT)
        self.assertIsNone(self.filter.clean(GOOD, CHOICE_FRAME))

    def test_choice_frame_with_ellipsis_inside_option(self):
        frame = M + "嗯，果然是冰川啊。她口中的里奈……竟然是冰川啊……"
        self.assertEqual(
            self.filter.clean(GOOD, frame),
            "【选择】1. 嗯，果然是冰川啊。 2. 她口中的里奈……竟然是冰川啊……",
        )

    def test_choice_frame_with_quoted_second_option(self):
        frame = M + "我是不会想象那个画面啦，不过……「因为我有自制力所以没关系，不过……」"
        self.assertEqual(
            self.filter.clean(GOOD, frame),
            "【选择】1. 我是不会想象那个画面啦，不过……"
            " 2. 「因为我有自制力所以没关系，不过……」",
        )

    def test_choice_frame_with_exclamation_options(self):
        frame = M + "不是的！我喜欢的是女人啊！"
        self.assertEqual(
            self.filter.clean(GOOD, frame),
            "【选择】1. 不是的！ 2. 我喜欢的是女人啊！",
        )

    def test_branch_line_after_choice_is_emitted(self):
        self.assertEqual(self.filter.clean(GOOD, CHOICE_FRAME), CHOICE_TEXT)
        self.assertEqual(self.filter.clean(GOOD, M + CHOSEN_LINE), CHOSEN_LINE)

    def test_backlog_choice_label_frame_is_suppressed(self):
        # Backlog/save screens print the label "选择" plus the chosen option.
        self.assertEqual(self.filter.clean(GOOD, CHOICE_FRAME), CHOICE_TEXT)
        self.assertEqual(self.filter.clean(GOOD, M + CHOSEN_LINE), CHOSEN_LINE)
        self.assertEqual(self.filter.clean(GOOD, "真琴「怎么了？」"), "真琴「怎么了？」")
        backlog = "真琴「怎么了？」选择要是现在不照办，谁知道你之后会怎么说我。"
        self.assertIsNone(self.filter.clean(GOOD, backlog))

    def test_backlog_frame_does_not_replay_new_options(self):
        self.assertEqual(self.filter.clean(GOOD, CHOICE_FRAME), CHOICE_TEXT)
        self.assertEqual(self.filter.clean(GOOD, M + CHOSEN_LINE), CHOSEN_LINE)
        self.assertEqual(self.filter.clean(GOOD, "直哉「嗯？」"), "直哉「嗯？」")
        self.assertEqual(self.filter.clean(GOOD, "真琴「怎么了？」"), "真琴「怎么了？」")
        big = (
            CHOSEN_LINE
            + "直哉「嗯？」真琴「怎么了？」选择要是现在不照办，谁知道你之后会怎么说我。"
            + CHOSEN_LINE
            + "直哉「嗯？」选择要是现在不照办，谁知道你之后会怎么说我。"
        )
        self.assertIsNone(self.filter.clean(GOOD, big))

    def test_narration_using_the_word_choice_is_kept(self):
        narration = "可以看出，即使到了最终阶段，他仍在犹豫该选择哪条灵感。"
        self.assertEqual(self.filter.clean(GOOD, narration), narration)

    def test_single_narration_after_choice_is_not_an_option_frame(self):
        frame = M + "不……还是当作没听到吧。"
        self.assertEqual(self.filter.clean(GOOD, frame), "不……还是当作没听到吧。")

    def test_cumulative_frame_with_known_options_splits_choice(self):
        # Real frame 2027-01-01T09:48:44: the select window appended both
        # options to the currently displayed text page, without a marker.
        frame = (
            "直哉「好好好。」"
            "啊哈哈哈……这家伙的确任性，而且还斤斤计较。"
            "但同时也是个极端的老好人。不过，这才是鸟谷嘛。"
        )
        self.assertEqual(
            self.filter.clean(GOOD, frame),
            "直哉「好好好。」\n"
            "啊哈哈哈……这家伙的确任性，而且还斤斤计较。\n"
            "【选择】1. 但同时也是个极端的老好人。 2. 不过，这才是鸟谷嘛。",
        )

    def test_branch_narration_pair_does_not_become_phantom_choice(self):
        options = ["我可不想因为这种事而遭遇生命危险。", "确实不能让冰川遭遇危险。"]
        self.assertEqual(
            self.filter.clean(GOOD, M + "".join(options)),
            "【选择】1. 我可不想因为这种事而遭遇生命危险。 2. 确实不能让冰川遭遇危险。",
        )
        # After choosing option 1 the game narrates that line again and then
        # the other branch line; this must not be reported as a new choice.
        self.assertIsNone(self.filter.clean(GOOD, options[0]))
        self.assertIsNone(self.filter.clean(GOOD, "".join(options)))

    def test_branch_narration_pair_after_fresh_start_is_not_a_choice(self):
        options = ["我可不想因为这种事而遭遇生命危险。", "确实不能让冰川遭遇危险。"]
        self.assertEqual(self.filter.clean(GOOD, options[0]), options[0])
        output = self.filter.clean(GOOD, "".join(options))
        self.assertEqual(output, options[1])
        self.assertFalse(output.startswith("【选择】"))

    def test_unknown_clean_choice_uses_generic_splitter(self):
        frame = M + "去教会。在医院等。"
        self.assertEqual(
            self.filter.clean(GOOD, frame),
            "【选择】1. 去教会。 2. 在医院等。",
        )

    def test_corrupt_known_choices_json_warns_and_still_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "known_choices_cn.json"
            path.write_text("{ this is not valid json", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                choice_filter = ArtemisTextFilter(known_choices_path=path)
            self.assertEqual(choice_filter.known_choices, [])
            self.assertIn("invalid JSON", stderr.getvalue())
            self.assertTrue(
                any("invalid JSON" in warning for warning in choice_filter.warnings)
            )
            self.assertEqual(
                choice_filter.clean(GOOD, M + "去教会。在医院等。"),
                "【选择】1. 去教会。 2. 在医院等。",
            )

    def test_missing_known_choices_file_warns_and_still_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "known_choices_cn.json"
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                choice_filter = ArtemisTextFilter(known_choices_path=path)
            self.assertEqual(choice_filter.known_choices, [])
            self.assertIn("not found", stderr.getvalue())
            self.assertTrue(
                any("not found" in warning for warning in choice_filter.warnings)
            )
            self.assertEqual(
                choice_filter.clean(GOOD, M + "去教会。在医院等。"),
                "【选择】1. 去教会。 2. 在医院等。",
            )


if __name__ == "__main__":
    unittest.main()
