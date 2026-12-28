"""Posts new GitHub releases to Discord: the headlines, and a link to the full notes.

    python releases/post.py                      posts what's new since releases/posted.json
    python releases/post.py --backdate COUNT     first posts that many old ones of each new project
    python releases/post.py --check              asks Discord whether each address works, posts nothing
    python releases/post.py --show OWNER/REPO [TAG]   prints the post for a release, and sends nothing

releases/feeds.json says which projects are posted, and which environment variable has the webhook
each one goes to. The variable PRIVATE_FEEDS can hold more of the same, for channels that not
everyone can see. Those have a "key" too, which stands for them in the log and in posted.json.
A webhook's address is a secret: it's never printed.
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
FEEDS = HERE / "feeds.json"
POSTED = HERE / "posted.json"

HEADLINES = 8
LONGEST = 220
# Discord's flag for a message that notifies nobody.
SILENT = 1 << 12
# Discord takes 30 posts a minute in a channel.
PAUSE = 2.5
# A feed with "gather" waits until a project has been quiet this long, or this long at most since
# the first release, and then puts everything in one post.
QUIET = timedelta(hours=6)
PATIENCE = timedelta(hours=24)
# A release whose illustrated notes take longer than this isn't news any more.
NEWS = timedelta(days=7)
COMPARE = re.compile(r"(https://github\.com/\S+/compare/)(\S+?)\.\.\.(\S+)")
# Sections that are the same in every release.
SKIPPED = re.compile(r"^#+\s*(install|download|checksums|assets|verify)", re.I)

# Upkeep that nobody outside the code would notice.
UPKEEP = re.compile(r"\bclippy\b|\brustfmt\b|^address(es)? review", re.I)
# A commit that says what the release is about, as Hoard's do.
SUMMARY = re.compile(r"Release v?\d[\d.]*: *(.)")


def plain(text):
    """One line, with links down to their words: links in release notes are often relative."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return " ".join(text.split())


def shorten(text):
    """The first sentence, or as many words as fit."""
    first = re.match(r"(.+?[.!?])\s+[A-Z`]", text)
    if first and len(first[1]) >= 25:
        text = first[1]
    if len(text) > LONGEST:
        text = text[:LONGEST].rsplit(" ", 1)[0]
        text = re.sub(r"\. \S+$", "", text).rstrip(",;:. ") + "…"
    return text.rstrip(".,:")


def headlines(notes):
    """The features (paragraphs that open in bold), and the changes (items of a list)."""
    lines, skipping, code = [], False, False
    for line in notes.replace("\r\n", "\n").split("\n"):
        if line.startswith("```"):
            code = not code
            continue
        if code:
            continue
        if line.startswith("#"):
            skipping = bool(SKIPPED.match(line))
            line = ""
        if not skipping:
            lines.append(line)

    features, changes = [], []
    for block in re.split(r"\n\s*\n|\n(?=[-*] )", "\n".join(lines)):
        block = block.strip("\n")
        bold = re.match(r"\*\*(?!Full Changelog)(.+?)\*\*", block, re.S)
        if bold:
            features.append(shorten(plain(bold[1])))
        elif re.match(r"[-*] ", block):
            change = plain(block[2:].replace("**", ""))
            if UPKEEP.search(change):
                continue
            if summary := SUMMARY.match(change):
                changes.insert(0, shorten(summary[1].upper() + change[summary.end() :]))
            else:
                changes.append(shorten(change))
    return list(dict.fromkeys(features)), list(dict.fromkeys(changes))


def count(n, one, many):
    return f"{n} {one if n == 1 else many}"


def compare(batch):
    """A link to the commits of all these releases, when their notes link to them."""
    first = COMPARE.search(batch[0]["body"] or "")
    last = COMPARE.search(batch[-1]["body"] or "")
    return first and last and f"{first[1]}{first[2]}...{last[3]}"


def post(feed, *batch):
    """A post for one release, or for several of one project, oldest first."""
    release = batch[-1]
    found = [headlines(r["body"] or "") for r in reversed(batch)]
    features = list(dict.fromkeys(line for f, _ in found for line in f))
    changes = list(dict.fromkeys(line for _, c in found for line in c))
    shown = (features or changes)[:HEADLINES]
    url = release["html_url"]
    text = "\n".join(f"- {line}" for line in shown)
    more = []
    if len(features) > len(shown):
        more.append(count(len(features) - len(shown), "more feature", "more features"))
    rest = len(changes) if features else len(changes) - len(shown)
    if rest > 0:
        kind = "smaller change" if features else "more change"
        more.append(count(rest, kind, kind + "s"))
    if more:
        text += f"\n\nAnd {' and '.join(more)}."
    text += f"\n\n[Read the full notes]({url})" if shown else f"[See what changed]({compare(batch) or url})"
    version = release["tag_name"].removeprefix("v")
    if len(batch) > 1:
        version = f"{batch[0]['tag_name'].removeprefix('v')} to {version}"
    return {
        "username": feed["name"],
        "allowed_mentions": {"parse": []},
        "embeds": [
            {
                "title": f"{feed['emoji']} {feed['name']} {version}",
                "url": url,
                "color": int(feed["color"].lstrip("#"), 16),
                "description": text.strip(),
                "timestamp": release["published_at"],
            }
        ],
    }


def request(url, body=None, tries=5):
    headers = {"User-Agent": "release-posts"}
    if url.startswith("https://api.github.com/"):
        headers["Accept"] = "application/vnd.github+json"
        if token := os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    try:
        with urllib.request.urlopen(
            urllib.request.Request(url, data, headers), timeout=30
        ) as reply:
            return json.loads(reply.read() or "null")
    except urllib.error.HTTPError as error:
        if error.code != 429 or tries <= 1:
            raise
        time.sleep(float(error.headers.get("Retry-After") or 5) + 0.5)
    return request(url, body, tries - 1)


def releases(repo):
    found = request(f"https://api.github.com/repos/{repo}/releases?per_page=30")
    ready = [
        r
        for r in found
        if not r["draft"] and not r["prerelease"] and re.match(r"v?\d", r["tag_name"])
    ]
    return sorted(ready, key=lambda r: r["published_at"])


def new_releases(found, last):
    """What came out after `last`. A project seen for the first time posts nothing old."""
    return [] if last is None else [r for r in found if r["published_at"] > last]


def key(feed):
    """What a feed is called where everyone can read it."""
    return feed.get("key", feed["repo"])


def private_feeds():
    try:
        feeds = json.loads(os.environ.get("PRIVATE_FEEDS") or "[]")
        if all("key" in feed for feed in feeds):
            return feeds
    except (TypeError, ValueError):
        pass
    sys.exit("PRIVATE_FEEDS isn't a list of feeds that each have a key")


def told(feed, *batch):
    """A line for the log. A private feed's says nothing about the release."""
    tags = "" if "key" in feed else "".join(f" {r['tag_name']}" for r in batch)
    return f"posted {key(feed)}{tags}"


def batches(feed, new, now):
    """What to post now, each a list of releases that share a post."""
    if not feed.get("gather"):
        return [[release] for release in new]
    if not new:
        return []
    age = lambda release: now - datetime.fromisoformat(release["published_at"])
    ready = age(new[-1]) >= QUIET or age(new[0]) >= PATIENCE
    return [new] if ready else []


def backdate(feeds, posted, number, find=releases, send=request, save=lambda posted: None):
    """Posts the last releases of projects that never posted, all in the order they came out.

    A project whose newest notes say nothing gets a post for that one only.
    """
    old = []
    for feed in feeds:
        if key(feed) in posted:
            continue
        found = find(feed["repo"])[-number:]
        if found and not any(headlines(found[-1]["body"] or "")):
            found = found[-1:]
        old += [(r["published_at"], feed, r) for r in found]
    for at, feed, release in sorted(old, key=lambda one: one[0]):
        send(os.environ[feed["webhook"]] + "?wait=true", post(feed, release) | {"flags": SILENT})
        posted[key(feed)] = at
        save(posted)
        print(told(feed, release))
        time.sleep(PAUSE)


def run(feeds, posted, find=releases, send=request, save=lambda posted: None, now=None):
    """Posts what's new. A project that fails doesn't stop the others, and is tried again next time."""
    failed = []
    for feed in feeds:
        name = key(feed)
        try:
            found = find(feed["repo"])
            new = new_releases(found, posted.get(name))
            for batch in batches(feed, new, now or datetime.now(timezone.utc)):
                send(os.environ[feed["webhook"]] + "?wait=true", post(feed, *batch))
                posted[name] = batch[-1]["published_at"]
                save(posted)
                print(told(feed, *batch))
            if name not in posted:
                posted[name] = found[-1]["published_at"] if found else ""
                save(posted)
        except urllib.error.HTTPError as error:
            failed.append(f"{name}: HTTP {error.code}")
        except (urllib.error.URLError, KeyError, TimeoutError, ValueError) as error:
            # Only the kind: the message can have the webhook's address in it.
            failed.append(f"{name}: {type(error).__name__}")
    return failed


def live(page):
    """Whether a page is up. Only a 404 means that it isn't there yet."""
    asked = urllib.request.Request(page, headers={"User-Agent": "release-posts"}, method="HEAD")
    try:
        with urllib.request.urlopen(asked, timeout=30):
            return True
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise


def announce(feeds, posted, find=releases, send=request, up=live, save=lambda posted: None, now=None):
    """A short post for each big release (X.Y.0) of a feed with "notes", once its illustrated notes are up."""
    failed = []
    for feed in feeds:
        if "notes" not in feed:
            continue
        name = f"{key(feed)} notes"
        try:
            found = [r for r in find(feed["repo"]) if re.fullmatch(r"v?\d+\.\d+\.0", r["tag_name"])]
            if name not in posted:
                posted[name] = found[-1]["published_at"] if found else ""
                save(posted)
            for release in new_releases(found, posted[name]):
                version = release["tag_name"].removeprefix("v").removesuffix(".0")
                page = feed["notes"]["page"].replace("VERSION", version)
                age = (now or datetime.now(timezone.utc)) - datetime.fromisoformat(release["published_at"])
                if age > NEWS or not up(page):
                    continue
                text = f"🎉 **{feed['name']} {version} is out!**\nSee what's new, with pictures and clips: {page}"
                body = {"username": feed["name"], "allowed_mentions": {"parse": []}, "content": text}
                send(os.environ[feed["notes"]["webhook"]] + "?wait=true", body)
                posted[name] = release["published_at"]
                save(posted)
                print(f"announced {key(feed)}" + ("" if "key" in feed else f" {version}"))
        except urllib.error.HTTPError as error:
            failed.append(f"{name}: HTTP {error.code}")
        except (urllib.error.URLError, KeyError, TimeoutError, ValueError) as error:
            failed.append(f"{name}: {type(error).__name__}")
    return failed


def check(feeds):
    bad = []
    for feed in feeds:
        try:
            found = releases(feed["repo"])
            hook = request(os.environ[feed["webhook"]])
            print(f"{key(feed)}: {len(found)} releases, channel {hook['channel_id']} answers")
            if "notes" in feed:
                hook = request(os.environ[feed["notes"]["webhook"]])
                print(f"{key(feed)} notes: channel {hook['channel_id']} answers")
        except Exception as error:  # Only the kind: the message can have the address in it.
            bad.append(f"{key(feed)}: {type(error).__name__}")
    return bad


def main():
    feeds = json.loads(FEEDS.read_text(encoding="utf-8")) + private_feeds()
    if sys.argv[1:2] == ["--show"]:
        feed = next(f for f in feeds if f["repo"] == sys.argv[2])
        found = releases(feed["repo"])
        if sys.argv[3:]:
            found = [r for r in found if r["tag_name"] == sys.argv[3]]
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(post(feed, found[-1]), indent=2, ensure_ascii=False))
        return
    if sys.argv[1:] == ["--check"]:
        sys.exit("\n".join(check(feeds)) or None)
    posted = json.loads(POSTED.read_text()) if POSTED.exists() else {}
    save = lambda posted: POSTED.write_text(json.dumps(posted, indent=2, sort_keys=True) + "\n")
    if sys.argv[1:2] == ["--backdate"]:
        try:
            backdate(feeds, posted, int(sys.argv[2]), save=save)
        except urllib.error.HTTPError as error:
            sys.exit(f"HTTP {error.code}")
        except (urllib.error.URLError, KeyError, TimeoutError, ValueError) as error:
            sys.exit(type(error).__name__)
    if failed := run(feeds, posted, save=save) + announce(feeds, posted, save=save):
        sys.exit("\n".join(failed))


if __name__ == "__main__":
    main()
