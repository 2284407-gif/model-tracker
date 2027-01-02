"""Caption choice, caption lines and finishing an answer. Offline."""
import unittest
from unittest.mock import patch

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


# what really went out once: 51 seconds of the host asking, cut off before the guest said a word
HOST = ("One of the places where I get pretty frustrated with the conversation in public about AI is when "
        "people frame this as there's X percent chance that Y will happen. And the reason why that frustrates "
        "me is because it takes away all of our agency to make either way more likely or way less likely. "
        "I think that people feel a lot right now that they don't have that agency, that frankly all of the "
        "control is with yourself or politicians or someone else but not them. And also perhaps we focus so "
        "much on those, I'm just going to flip a coin, would you flip that coin? That we don't actually take "
        "the time to walk through like, okay, what are the things exactly?")
GUEST = ("Yeah. I agree. Every model we train is a decision and nobody made it for us, so blaming the odds is "
         "a way to hide. We held one back for weeks and it cost us a fortune. I would do it again tomorrow, "
         "because the day I stop being willing to lose money over this is the day you should stop trusting me. "
         "People ask me for a number and I tell them the number is whatever we choose to do next. "
         "That is the part that keeps me up at night.")
LATER = "Right. So let us talk about biology and what comes next for the labs in the coming year. " * 4


def talk(marks):
    m = ">> " if marks else ""
    return W(m + HOST, 10, 0.4) + W(m + GUEST, 70, 0.4) + W(m + LATER, 120, 0.4)


class SecondLookTest(unittest.TestCase):
    """The model is played by prepared answers; the cuts and the rules are the real ones."""
    def setUp(self):
        self.enterContext(patch.object(clipper, "log"))
        self.ask = self.enterContext(patch.object(clipper, "_ask"))

    def grade(self, n=1, **k):
        return dict({"n": n, "guest_share": 100, "hook": True, "complete": True, "content": 9, "score": 9,
                     "problem_zh": "", "first_words": "", "last_words": ""}, **k)

    def test_question_is_followed_by_an_answer_with_and_without_speaker_marks(self):
        for marks in (True, False):
            words = talk(marks)
            end = clipper.finish_exchange(words, 9.9, 68)
            self.assertGreater(end, 75, marks)   # past "Yeah. I agree."
            self.assertFalse(clipper.ends_on_question(words, 9.9, end))

    def test_host_monologue_never_goes_out_but_the_answer_is_found(self):
        for marks in (True, False):
            words = talk(marks)
            host = {"first_words": "One of the places where I get pretty", "last_words": "okay, what are the things exactly?",
                    "quote": "all of the control is with yourself or politicians", "why_zh": "x"}
            bad = self.grade(guest_share=12, hook=False, score=4, first_words="Every model we train is a decision and",
                             last_words="is the part that keeps me up at night.")
            self.ask.side_effect = [[host], [bad], [self.grade()]]
            best, seen = clipper.choose("t", 500, words, "the guest")
            self.assertTrue(best["recut"])
            said = clipper._said(words, best["start"], best["end"])
            self.assertTrue(said.startswith("Every model"), said[:60])
            self.assertTrue(said.endswith("at night."), said[-60:])

    def test_rejected_host_clip_is_reported_with_its_faults(self):
        words = talk(True)
        host = {"first_words": "One of the places where I get pretty", "last_words": "okay, what are the things exactly?",
                "quote": "all of the control is with yourself or politicians", "why_zh": "x"}
        self.ask.side_effect = [[host], [self.grade(guest_share=12, hook=False, score=4, content=5)]]
        best, seen = clipper.choose("t", 500, words, "the guest")
        self.assertIsNone(best)
        text = clipper.noted_text(seen, "title", "https://youtu.be/x", words)
        self.assertIn("主要是主持人在说", text)
        self.assertIn("all of the control", text)

    def test_high_score_cannot_hide_a_hard_fault(self):
        words = talk(True)
        clip = {"start": 9.9, "end": 69.0}
        self.ask.side_effect = [[self.grade(score=10)]]
        clipper.review("t", "g", words, [clip])
        self.assertFalse(clip["ok"])   # ends on the host's question, whatever the model says

    def test_best_of_several_wins(self):
        words = talk(True) + W(">> " + GUEST.replace("Every", "Each"), 300, 0.4)
        picks = [{"first_words": "Every model we train is a decision", "last_words": "is the part that keeps me up at night.",
                  "quote": "We held one back for weeks and it cost us", "why_zh": "a"},
                 {"first_words": "Each model we train is a decision", "last_words": "is the part that keeps me up at night.",
                  "quote": "Each model we train is a decision", "why_zh": "b"}]
        self.ask.side_effect = [picks, [self.grade(1, score=8), self.grade(2, score=9)]]
        best, seen = clipper.choose("t", 500, words, "the guest")
        self.assertEqual(best["why_zh"], "b")
        self.assertEqual(len(seen), 2)


if __name__ == "__main__":
    unittest.main()
