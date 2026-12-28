import json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import voice as v

TITLES = [("robots", "Personal"), ("score keeper", "Personal"), ("kitchen", "Personal"), ("$$$", "Personal"),
          ("todo", "Personal"), ("web project", "Personal"), ("summer trip packing list", "Personal"),
          ("v1 docs", "work review"), ("api alerts", "work")]


def make_tabs():
    return [{"id": t, "title": t, "names": [t], "say": v.spoken_name(t), "selected": t == "todo", "group": g,
             "session": {"surfaceId": "s-" + t, "transcriptPath": "/t/" + t, "sessionId": "id-" + t}} for t, g in TITLES]


class FakeCmux:
    def __init__(self): self.calls, self.items, self.fail = [], [], False
    def tabs(self): return make_tabs(), [{"id": "g1", "name": "Personal"}, {"id": "g2", "name": "work"}, {"id": "g3", "name": "work review"}]
    def select(self, t): self.calls.append(("select", t["id"]))
    def submit(self, t, text):
        if self.fail: raise v.CmuxError("draft")
        self.raw = text; self.calls.append(("submit", t["id"], text.replace(v.VOICE_NOTE, "")))
    def new_tab(self, n, g, f): self.calls.append(("new", n, g and g["name"]))
    def pending(self): return self.items
    def answer_permission(self, i, ok): self.calls.append(("permission", i, ok))


class FakeEar:
    def __init__(self): self.sent = []
    def send(self, **c): self.sent.append(c)


class Base(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.c, self.e = FakeCmux(), FakeEar()
        self.v = v.Voice(self.c, self.e, dict(v.DEFAULTS), clock=lambda: self.now, log=lambda s: None)
        self.replies = {}
        v.tail_lines = lambda path, size=0: self.replies.get(path[3:], [])

    def reply(self, tab, text, uid="u1", stop="end_turn"):
        self.replies[tab] = [json.dumps({"type": "assistant", "uuid": uid, "message": {"stop_reason": stop, "content": [{"type": "text", "text": text}]}})]

    def finish(self):
        for s in list(self.v.speaking): self.v.spoke(s)

    def hear(self, text, **k):
        self.v.heard(text, **k); said = self.v.last_said; self.finish(); return said


class Wake(unittest.TestCase):
    def test_heard_spellings(self):
        for t, want in [("Hey Pikachu, read robots", "read robots"), ("Pikachu read robots", "read robots"), ("he Pikachu stop", "stop"), ("hey peek a chu stop", "stop"),
                        ("hey pika chu, repeat that", "repeat that"), ("Hey Pikachu's list my tabs", "list my tabs"), ("so anyway hey Pikachu stop", "stop"), ("hey Pikachu", ""),
                        ("hey Pikachu tell web project to render pikachu", "tell web project to render pikachu")]:
            got = v.after_wake(t)
            self.assertIsNotNone(got, t); self.assertEqual(v.norm(got), v.norm(want), t)

    def test_hey_misheard(self):
        for first in ("Play", "Type", "Pay", "Play."):
            for strict in (False, True):
                self.assertEqual(v.after_wake(first + " Pikachu what's left to do?", strict), "what's left to do?")

    def test_not_for_us(self):
        for t in ["hey Mark, how are you?", "hey Max stop", "I finished the Pikachu model", "I made a Pikachu today", "the Pikachu render is done", "my Pikachu broke", "read the news", "what's up", "peekaboo", "hey picture this", "hey Siri stop", ""]:
            self.assertIsNone(v.after_wake(t), t)
        self.assertIsNone(v.after_wake("Pikachu is done", strict=True)); self.assertIsNotNone(v.after_wake("hey Pikachu stop", strict=True))


class Commands(Base):
    def test_kinds(self):
        for t, k in [("repeat that", "repeat"), ("say that again", "repeat"), ("stop", "stop"), ("stop listening", "off"), ("list my tabs", "list"),
                     ("read my tabs", "list"), ("what needs me", "needs"), ("read robots", "read"), ("what did robots say", "read"), ("what's score keeper doing", "read"),
                     ("go to kitchen", "go"), ("compact this", "compact"), ("new tab", "new"), ("create a tab called x", "new"), ("skip", "skip"),
                     ("keep going", "more"), ("tell robots hi", "tell"), ("banana", "unknown")]:
            self.assertEqual(v.parse(t)[0], k, t)

    def test_read_repeat_more(self):
        self.reply("robots", "Done.\n\n" + "This is a sentence of words. " * 30 + "\n\nWant me to publish it?")
        s = self.hear("hey Pikachu read robots")
        self.assertTrue(s.startswith("robots. Done.")); self.assertIn("Want me to publish it?", s); self.assertIn("Say more", s)
        self.assertEqual(self.hear("hey Pikachu repeat that"), s)
        self.assertNotEqual(self.hear("more"), s)

    def test_read_ignores_trailing_words(self):
        self.reply("score keeper", "Fixed it.")
        for t in ("what did score keeper say", "what's score keeper doing", "read the latest reply from score keeper"):
            self.assertEqual(self.hear("hey Pikachu " + t), "score keeper. Fixed it.")

    def test_tell_confirm_send(self):
        s = self.hear("hey Pikachu tell score keeper to add a chart for Spares")
        self.assertEqual(s, "To score keeper: add a chart for Spares. Send it?"); self.assertEqual(self.c.calls, [])
        self.hear("send"); self.assertEqual(self.c.calls, [("submit", "score keeper", "add a chart for Spares")])

    def test_cancel_change_dictate(self):
        self.hear("hey Pikachu tell robots hello"); self.hear("cancel"); self.assertEqual(self.c.calls, [])
        self.hear("send"); self.assertEqual(self.c.calls, [])
        self.hear("hey Pikachu tell robots"); self.hear("add more zombies"); self.hear("change it"); self.hear("add fewer zombies"); self.hear("yes send")
        self.assertEqual(self.c.calls, [("submit", "robots", "add fewer zombies")])

    def test_chatter_never_sends(self):
        self.hear("hey Pikachu tell robots hello"); self.hear("what do you want for dinner"); self.hear("yes I think so")
        self.assertEqual(self.c.calls, [])
        self.now += 100; self.v.tick(); self.finish(); self.hear("send"); self.assertEqual(self.c.calls, [])

    def test_no_slash_commands_by_dictation(self):
        self.hear("hey Pikachu tell robots /clear"); self.hear("send"); self.assertEqual(self.c.calls, [("submit", "robots", "clear")])

    def test_send_failure_is_said(self):
        self.c.fail = True; self.hear("hey Pikachu tell robots hello"); self.assertIn("couldn't send", self.hear("send"))

    def test_go_compact_new(self):
        self.hear("hey Pikachu go to kitchen"); self.hear("hey Pikachu compact this"); self.hear("hey Pikachu new tab in Personal called recipes")
        self.hear("hey Pikachu open a new tab called taxes")
        self.assertEqual(self.c.calls, [("select", "kitchen"), ("submit", "kitchen", "/compact"), ("new", "recipes", "Personal"), ("new", "taxes", "Personal")])

    def test_names(self):
        for said, want in [("money", "$$$"), ("summer trip", "summer trip packing list"), ("kit chen", "kitchen"), ("score keepers", "score keeper"), ("to do", "todo")]:
            found, _ = v.match_tab(said, make_tabs()); self.assertEqual([t["id"] for t in found], [want], said)
        self.assertIn("couldn't find", self.hear("hey Pikachu go to bananas"))

    def test_scope(self):
        self.v.config["groups"] = ["Personal"]
        self.assertIn("isn't set up", self.hear("hey Pikachu tell api alerts hello")); self.assertIsNone(self.v.waiting)
        self.reply("api alerts", "secret"); self.assertNotIn("secret", self.hear("hey Pikachu read api alerts"))

    def test_needs_wake_word_after_window(self):
        self.now += 100; self.v.heard("go to kitchen"); self.assertEqual(self.c.calls, [])
        self.hear("hey Pikachu go to kitchen"); self.v.heard("compact this"); self.assertEqual(len(self.c.calls), 2)

    def test_chatter_in_window_gets_no_answer(self):
        self.hear("hey Pikachu go to kitchen"); n = self.v.n; self.hear("what do you want for dinner"); self.assertEqual(self.v.n, n)

    def test_own_voice_ignored(self):
        self.hear("hey Pikachu tell robots hello"); self.v.heard("send it", overlap=True); self.assertEqual(self.c.calls, [])


class Sounds(Base):
    def names(self): return [x["name"] for x in self.e.sent if x["cmd"] == "sound"]

    def test_start_and_end(self):
        self.v.partial("hey"); self.assertEqual(self.names(), [])
        self.v.partial("hey Pikachu"); self.v.partial("hey Pikachu go to"); self.assertEqual(self.names(), ["Glass"])
        self.v.heard("hey Pikachu go to kitchen"); self.assertEqual(self.names(), ["Glass", "Bottle"]); self.finish()
        self.v.heard("hey Pikachu list my tabs"); self.assertEqual(self.names(), ["Glass", "Bottle"] * 2)

    def test_wait_for_ding_then_talk(self):
        self.now += 100
        self.v.partial("hey Pikachu"); self.v.heard("hey Pikachu"); self.assertEqual(self.names(), ["Glass"]); self.assertEqual(self.v.n, 0)
        self.v.heard("go to kitchen"); self.assertEqual(self.c.calls, [("select", "kitchen")])

    def test_a_ding_always_gets_an_answer(self):
        q = "which of my projects are waiting on me"
        for steps in ([("hey Pikachu " + q, False)], [("Pikachu " + q, False)], [("he Pikachu, " + q, False)], [("hey pika chu " + q, False)],
                      [("hey Pikachu", False), (q, False)], [("hey Pika chu", False), (q, False)], [("hey Pikachu " + q, True)], [("hey Pikachu", True), (q, True)]):
            self.setUp(); asked = []; self.v.ask = lambda n, q, c, system=None: asked.append(q); self.now += 100
            for text, overlap in steps:
                for i in range(1, len(text.split()) + 1): self.v.partial(" ".join(text.split()[:i]))
                self.v.heard(text, overlap)
            self.assertEqual([v.norm(a) for a in asked], [q], steps); self.assertEqual(self.names(), ["Glass", "Bottle"], steps)

    def test_ding_then_nothing(self):
        self.v.heard("hey Pikachu"); self.now += 11; self.v.tick(); self.assertIn("didn't catch", self.v.last_said)
        n = self.v.n; self.finish(); self.now += 11; self.v.tick(); self.assertEqual(self.v.n, n)

    def test_claude_failure_is_said(self):
        self.v.ask = lambda *a, **k: None; self.v.heard("hey Pikachu what is going on with everything"); self.v.answered(1, {}, "offline"); self.assertIn("Sorry", self.v.last_said)

    def test_chatter_is_silent(self):
        self.v.partial("what's for dinner"); self.v.heard("what's for dinner"); self.assertEqual(self.names(), []); self.assertEqual(self.v.n, 0)

    def test_wake_interrupts_speech(self):
        self.v.say("a long thing"); self.v.partial("hey Pikachu"); self.assertIn({"cmd": "hush"}, self.e.sent)


class Short(Base):
    LONG = "First part. " + "This is a sentence of words. " * 30

    def test_voice_prompts_ask_for_tldr(self):
        self.hear("hey Pikachu tell robots hello"); self.hear("send"); self.assertTrue(self.c.raw.startswith("hello")); self.assertIn("TL;DR:", self.c.raw)
        self.hear("hey Pikachu compact robots"); self.assertEqual(self.c.raw, "/compact")

    def test_reads_tldr_then_more(self):
        self.reply("robots", self.LONG + "\n\n**TL;DR:** Fixed the score. Ship it?")
        self.assertEqual(self.hear("hey Pikachu read robots"), "robots. Fixed the score. Ship it? Say more for the full reply.")
        self.assertTrue(self.hear("more").startswith("First part."))
        self.assertNotIn("TL;DR", " ".join(self.v.more))

    def test_announces_the_tldr(self):
        self.v.poll(first=True); self.reply("robots", self.LONG + "\n\nTL;DR: All done.", "u2"); self.v.poll()
        self.assertIn("robots. All done.", self.v.last_said); self.assertEqual(self.v.unheard, [])

    def test_long_reply_is_summarised(self):
        asked = []; self.v.ask = lambda n, q, c, system=None: asked.append((n, system)); self.reply("robots", self.LONG)
        self.v.heard("hey Pikachu read robots"); self.assertEqual(asked, [(1, v.SUMMARY)])
        self.v.answered(1, {"say": "It fixed the score."}); self.assertEqual(self.v.last_said, "robots. It fixed the score. Say more for the full reply."); self.finish()
        self.assertTrue(self.hear("read the whole thing").startswith("First part."))
        self.v.heard("hey Pikachu read robots"); self.v.answered(2, {}, "offline"); self.assertTrue(self.v.last_said.startswith("robots. First part."))

    def test_short_reply_read_as_is(self):
        self.v.ask = lambda *a, **k: self.fail("no need"); self.reply("robots", "Fixed it."); self.assertEqual(self.hear("hey Pikachu read robots"), "robots. Fixed it.")


class OwnWords(Base):
    def setUp(self):
        super().setUp(); self.asked = []; self.v.ask = lambda n, q, c, system=None: self.asked.append((n, q, c))

    def test_question_is_answered(self):
        self.reply("todo", "I built the calendar."); self.v.config["groups"] = ["Personal"]; self.reply("api alerts", "SECRET")
        self.hear("hey Pikachu, can you tell me what this newly added calendar does")
        n, q, c = self.asked[0]; self.assertIn("I built the calendar", c); self.assertIn('current="yes"', c); self.assertNotIn("SECRET", c)
        self.v.answered(n, {"say": "It shows your week."}); self.assertEqual(self.v.last_said, "It shows your week.")

    def test_which_go_to_claude(self):
        for t, n in [("give me an overview of robots", 1), ("what does robots need from me next", 1), ("what did robots say", 0), ("read robots", 0),
                     ("list my tabs", 0), ("tell me what's left to do", 1), ("tell robots what's left", 0), ("what's robots doing", 0)]:
            self.asked.clear(); self.hear("hey Pikachu " + t); self.hear("cancel"); self.assertEqual(len(self.asked), n, t)

    def test_command_still_needs_send(self):
        self.hear("hey Pikachu could you get robots to fix the score"); self.v.answered(1, {"command": "tell robots fix the score"}); self.finish()
        self.assertEqual(self.c.calls, []); self.hear("send"); self.assertEqual(self.c.calls, [("submit", "robots", "fix the score")])

    def test_only_safe_commands_and_no_loop(self):
        for cmd in ("compact robots", "stop listening", "/clear", "read bananas"):
            self.hear("hey Pikachu do the thing"); k = len(self.asked); self.v.answered(self.v.asking, {"command": cmd}); self.finish()
            self.assertEqual(len(self.asked), k); self.assertFalse(self.v.done)
        self.assertEqual(self.c.calls, [])

    def test_late_answer_dropped_and_chatter_ignored(self):
        self.hear("hey Pikachu do the thing"); self.hear("hey Pikachu go to kitchen"); self.v.answered(1, {"say": "late"}); self.assertNotEqual(self.v.last_said, "late")
        self.hear("so what are we having for dinner"); self.assertEqual(len(self.asked), 1)


class ByItself(Base):
    def test_announces_once(self):
        self.reply("robots", "Old."); self.v.poll(first=True); self.v.poll(); self.assertEqual(self.v.last_said, "")
        self.reply("robots", "Built it. Should I publish?", "u2"); self.v.poll()
        self.assertEqual(self.v.last_said, "robots is done. It's asking: Should I publish?"); self.finish()
        said = self.v.n; self.now += 100; self.v.poll(); self.assertEqual(self.v.n, said)
        self.assertIn("Built it", self.hear("hey Pikachu read it"))

    def test_waits_for_a_gap(self):
        self.v.poll(first=True); self.hear("hey Pikachu tell todo hi"); self.reply("robots", "Done.", "u2")
        self.v.poll(); self.assertIn("Send it?", self.v.last_said)
        self.hear("cancel"); self.now += 100; self.v.poll(); self.assertIn("robots is done", self.v.last_said)

    def item(self):
        import base64
        w = "cmux-feed-v1:x:" + base64.urlsafe_b64encode(b"id-robots").decode().rstrip("=")
        return {"kind": "permissionRequest", "request_id": "r1", "tool_name": "Bash", "tool_input": '{"command":"rm -rf build"}', "workstream_id": w}

    def test_permission_needs_approve(self):
        self.c.items = [self.item()]; self.v.poll(); self.assertIn("rm -rf build", self.v.last_said)
        self.v.heard("approve", overlap=True); self.assertEqual(self.c.calls, [])
        self.v.heard("hey Pikachu approve", overlap=True); self.assertEqual(self.c.calls, [])
        self.finish(); self.hear("yes"); self.hear("sure I approve of that"); self.assertEqual(self.c.calls, [])
        self.hear("approve"); self.assertEqual(self.c.calls, [("permission", "r1", True)])

    def test_permission_deny_and_timeout(self):
        self.c.items = [self.item()]; self.v.poll(); self.finish(); self.hear("deny"); self.assertEqual(self.c.calls, [("permission", "r1", False)])
        self.v.asked.clear(); self.now += 100; self.v.poll(); self.finish(); self.c.items = []
        self.assertIn("timed out", self.hear("approve")); self.assertEqual(len(self.c.calls), 1)

    def test_turns_itself_off(self):
        self.now += 3601; self.v.tick(); self.assertTrue(self.v.done)


class Reading(unittest.TestCase):
    def test_markdown(self):
        s = " ".join(v.speakable("## Hi\n**Bold** [link](http://x.y) `code`\n- one\n- two\n\n```py\nx=1\n```\n| a | b |\n|---|---|\n\ncmux, hey Pikachu, see /Users/x/y/file.py"))
        self.assertEqual(s, "Hi. Bold link code. one. two. There's a code block on screen. There's a table on screen. see-mux, Pikachu, see file.py.")

    def test_unfinished(self):
        a = json.dumps({"type": "assistant", "uuid": "a", "message": {"stop_reason": "end_turn", "content": [{"type": "text", "text": "x"}]}})
        u = json.dumps({"type": "user", "message": {"content": "next"}})
        self.assertTrue(v.last_reply([a])[2]); self.assertFalse(v.last_reply([a, u])[2])


if __name__ == "__main__":
    unittest.main()
