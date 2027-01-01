"""Caption choice, caption lines and finishing an answer. Offline."""
import unittest

from tracker import clipper


def W(text, t0=0.0, step=0.3):
    return [(t0 + i * step, w) for i, w in enumerate(text.split())]


class CaptionTrackTest(unittest.TestCase):
    def track(self, lang, url):
        return {lang: [{"ext": "json3", "url": url}]}

    def test_original_audio_beats_translated_auto_english(self):
        info = {"language": "en", "automatic_captions": {**self.track("en", "translated"),
                                                          **self.track("en-orig", "orig")}}
        self.assertEqual(clipper._caption_track(info), "orig")

    def test_human_captions_first(self):
        info = {"subtitles": self.track("en", "human"), "automatic_captions": self.track("en-orig", "orig")}
        self.assertEqual(clipper._caption_track(info), "human")

    def test_no_translation_for_a_non_english_video(self):
        info = {"language": "fr", "automatic_captions": {**self.track("en", "translated"),
                                                          **self.track("fr-orig", "fr")}}
        self.assertIsNone(clipper._caption_track(info))


class CaptionLinesTest(unittest.TestCase):
    def test_speaker_marks_fillers_and_stutters(self):
        words = W("we read your blog post. >> Does does Sam call you? >> Yeah, uh it was Sam. "
                  "That was pretty pretty incredible.")
        texts = [c[2] for c in clipper.caption_cues(clipper.caption_words(words, 0, 99))]
        joined = " | ".join(texts)
        self.assertNotIn(">>", joined)
        self.assertNotIn(" uh", joined)
        self.assertIn("Does Sam call you?", texts)
        self.assertIn("pretty pretty", joined)   # emphasis is kept

    def test_lines_fit_and_do_not_end_on_a_small_word(self):
        words = W("It was on a Friday and then on a Monday we got a call from OpenAI and "
                  "it was pretty surprising for everyone involved in the whole thing.", step=0.25)
        cues = clipper.caption_cues(clipper.caption_words(words, 0, 99))
        for _, _, text in cues:
            self.assertLessEqual(len(text), clipper.MAX_CHARS)
            self.assertNotIn(text.split()[-1].lower(), {"a", "the", "of", "to"})
            self.assertGreater(len(text.split()), 1)


class FinishExchangeTest(unittest.TestCase):
    def test_clip_that_ends_on_the_hosts_question_carries_on_through_the_answer(self):
        words = (W("and on Monday we got a call from OpenAI.", 0)
                 + W(">> Who calls you? Is it Sam?", 4)
                 + W(">> Yeah, it was Sam.", 7)
                 + W(">> What did he say?", 9)
                 + W(">> He said it looks like it came from us.", 11)
                 + W(">> Wow.", 14.5)
                 + W(">> So that was pretty incredible. " + "and then we went on to talk about something else " * 6, 15.5))
        end = clipper.finish_exchange(words, 0, 3.5)
        said = " ".join(w for t, w in words if t < end)
        self.assertIn("came from us.", said)
        self.assertIn("incredible.", said)
        self.assertNotIn("something else", said)

    def test_a_finished_answer_is_left_alone(self):
        words = W("That was the plan all along.", 0) + W("And then there is another topic entirely.", 5)
        self.assertEqual(clipper.finish_exchange(words, 0, 3.0), 3.0)

    def test_short_is_found_in_the_episode_past_a_teaser(self):
        line = "lets talk about that attack that occurred back in july i believe"
        rest = ("the number of actions was seventeen thousand in just a few days so we understood "
                "it was an agent driven attack and then we got a call from openai")
        episode = W(line + " " + "teaser noise " * 20, 0) + W("intro words " * 100, 60) \
            + W(line + " " + rest, 600)
        short = W(line + " " + rest, 0)
        at = clipper._locate(episode, short)
        self.assertIsNotNone(at)
        self.assertGreaterEqual(at[0], 600)


if __name__ == "__main__":
    unittest.main()
