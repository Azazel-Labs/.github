"""python -m unittest discover releases"""

import json
import os
import unittest
import urllib.error
from datetime import datetime
from unittest import mock

import post

FEED = {"repo": "a/b", "name": "Thing", "emoji": "🐐", "color": "#010203", "webhook": "HOOK"}


def release(tag="v1.2.0", body="", at="2026-01-02T00:00:00Z"):
    return {"tag_name": tag, "body": body, "published_at": at, "html_url": f"https://x/{tag}"}


def text(body):
    return post.post(FEED, release(body=body))["embeds"][0]["description"]


class Posts(unittest.TestCase):
    def test_features_lead_and_the_rest_is_counted(self):
        body = "**It flies.** Far\nand wide.\n- A detail.\n- Another.\n\n**It [swims](docs/swim.md), too.**\nYes."
        self.assertEqual(
            text(body),
            "- It flies\n- It swims, too\n\nAnd 2 smaller changes.\n\n[Read the full notes](https://x/v1.2.0)",
        )

    def test_a_plain_list_gives_its_first_items(self):
        body = "\n".join(f"- Change {n}" for n in range(12))
        self.assertIn("- Change 7\n\nAnd 4 more changes.", text(body))

    def test_install_steps_and_code_are_left_out(self):
        body = "- Works\n\n## Install\n\n- Do this\n```sh\n- not a change\n```"
        self.assertEqual(text(body), "- Works\n\n[Read the full notes](https://x/v1.2.0)")

    def test_a_line_about_the_whole_release_leads(self):
        body = "- One\n- Tidy for clippy\n- Release 2.1.0: packs as cards"
        self.assertTrue(text(body).startswith("- Packs as cards\n- One\n\n[Read"))

    def test_notes_with_nothing_in_them_still_link(self):
        self.assertEqual(
            text("**Full Changelog**: https://x/compare"), "[See what changed](https://x/v1.2.0)"
        )

    def test_the_longest_notes_fit_in_a_post(self):
        self.assertLess(len(text("\n\n".join(["**" + "word " * 900 + "**"] * 50))), 4096)

    def test_nobody_is_pinged(self):
        self.assertEqual(post.post(FEED, release())["allowed_mentions"], {"parse": []})


class Runs(unittest.TestCase):
    old = release("v1.0.0", at="2026-01-01T00:00:00Z")
    new = release("v1.1.0", at="2026-01-02T00:00:00Z")

    def run_with(self, posted, send, feeds=(FEED,)):
        with mock.patch.dict(os.environ, {"HOOK": "https://secret"}), mock.patch("builtins.print"):
            return post.run(feeds, posted, find=lambda repo: [self.old, self.new], send=send)

    def test_only_what_is_new_is_posted_and_only_once(self):
        posted, sent = {"a/b": self.old["published_at"]}, []
        for _ in range(2):
            self.assertEqual(self.run_with(posted, lambda url, body: sent.append(body)), [])
        self.assertEqual([s["embeds"][0]["title"] for s in sent], ["🐐 Thing 1.1.0"])

    def test_a_project_seen_for_the_first_time_posts_nothing_old(self):
        posted, sent = {}, []
        self.run_with(posted, lambda url, body: sent.append(body))
        self.assertEqual((sent, posted), ([], {"a/b": self.new["published_at"]}))

    def test_old_releases_come_in_order_silently_and_once(self):
        other = FEED | {"repo": "c/d", "name": "Bare"}
        found = {
            "a/b": [release(f"v1.{n}.0", "- Yes", f"2026-01-0{n}T00:00:00Z") for n in range(1, 6)],
            "c/d": [
                release(f"v2.{n}.0", "- Yes" if n == 3 else "", f"2026-01-0{n}T12:00:00Z")
                for n in range(1, 5)
            ],
        }
        posted, sent = {}, []
        for _ in range(2):
            with (
                mock.patch.dict(os.environ, {"HOOK": "https://secret"}),
                mock.patch("builtins.print"),
                mock.patch("time.sleep"),
            ):
                post.backdate(
                    [FEED, other], posted, 2, found.get, lambda url, body: sent.append(body)
                )
        self.assertEqual(
            [s["embeds"][0]["title"] for s in sent],
            ["🐐 Thing 1.4.0", "🐐 Bare 2.4.0", "🐐 Thing 1.5.0"],
        )
        self.assertEqual({s["flags"] for s in sent}, {4096})
        self.assertEqual(posted, {"a/b": "2026-01-05T00:00:00Z", "c/d": "2026-01-04T12:00:00Z"})

    def test_releases_close_together_share_a_post(self):
        gather = FEED | {"gather": True}
        found = [
            release(f"v0.{n}.0", f"**Full Changelog**: https://github.com/a/b/compare/v0.{n - 1}.0...v0.{n}.0", at)
            for n, at in ((19, "2026-01-02T10:00:00Z"), (20, "2026-01-02T11:00:00Z"))
        ]
        posted, sent = {"a/b": self.old["published_at"]}, []

        def at(hour):
            with mock.patch.dict(os.environ, {"HOOK": "https://secret"}), mock.patch("builtins.print"):
                post.run(
                    [gather],
                    posted,
                    lambda repo: [self.old, *found],
                    lambda url, body: sent.append(body["embeds"][0]),
                    now=datetime.fromisoformat(f"2026-01-02T{hour}:30:00Z"),
                )

        at(12)
        self.assertEqual(sent, [])
        at(17)
        at(18)
        self.assertEqual([s["title"] for s in sent], ["🐐 Thing 0.19.0 to 0.20.0"])
        self.assertEqual(
            sent[0]["description"],
            "[See what changed](https://github.com/a/b/compare/v0.18.0...v0.20.0)",
        )

    def test_the_first_release_of_a_project_without_any_is_posted(self):
        posted, sent = {}, []
        for found in ([], [self.new]):
            with mock.patch.dict(os.environ, {"HOOK": "https://secret"}), mock.patch("builtins.print"):
                post.run([FEED], posted, lambda repo: found, lambda url, body: sent.append(body))
        self.assertEqual(len(sent), 1)

    def test_a_private_project_is_never_named(self):
        private = FEED | {"key": "private-1"}
        posted, printed = {"private-1": self.old["published_at"]}, []
        env = {"HOOK": "https://secret", "PRIVATE_FEEDS": json.dumps([private])}
        with mock.patch.dict(os.environ, env), mock.patch("builtins.print", printed.append):
            self.assertEqual(post.private_feeds(), [private])
            post.run([private], posted, lambda repo: [self.new], lambda url, body: None)
        self.assertEqual(printed, ["posted private-1"])
        self.assertEqual(posted, {"private-1": self.new["published_at"]})

    def test_a_private_project_needs_a_name_to_go_by(self):
        with mock.patch.dict(os.environ, {"PRIVATE_FEEDS": json.dumps([FEED])}):
            with self.assertRaises(SystemExit):
                post.private_feeds()

    def test_a_failed_post_is_tried_again_and_never_tells_the_address(self):
        def fail(url, body):
            raise urllib.error.URLError(url)

        posted = {"a/b": self.old["published_at"]}
        failed = self.run_with(posted, fail)
        self.assertEqual(posted, {"a/b": self.old["published_at"]})
        self.assertNotIn("secret", "".join(failed))


class Notes(unittest.TestCase):
    feed = FEED | {"notes": {"page": "https://x/notes/VERSION/", "webhook": "GENERAL"}}

    def announce(self, posted, *found, up=lambda page: True, now="2026-01-03T00:00:00Z"):
        sent = []
        with mock.patch.dict(os.environ, {"GENERAL": "https://secret"}), mock.patch("builtins.print"):
            failed = post.announce(
                [self.feed, FEED], posted, lambda repo: list(found), lambda url, body: sent.append(body["content"]),
                up, now=datetime.fromisoformat(now),
            )
        self.assertEqual(failed, [])
        return sent

    def test_a_big_release_is_announced_once_its_page_is_up(self):
        posted = {"a/b notes": "2026-01-01T00:00:00Z"}
        self.assertEqual(self.announce(posted, release(), up=lambda page: False), [])
        sent = self.announce(posted, release())
        self.assertEqual(len(sent), 1)
        self.assertIn("Thing 1.2 is out!", sent[0])
        self.assertIn("https://x/notes/1.2/", sent[0])
        self.assertEqual(self.announce(posted, release()), [])

    def test_patches_and_old_news_are_not_announced(self):
        posted = {"a/b notes": "2026-01-01T00:00:00Z"}
        self.assertEqual(self.announce(posted, release("v1.2.1")), [])
        self.assertEqual(self.announce(posted, release(), now="2026-02-01T00:00:00Z"), [])

    def test_a_new_feed_announces_nothing_old(self):
        self.assertEqual(self.announce({}, release()), [])


if __name__ == "__main__":
    unittest.main()
