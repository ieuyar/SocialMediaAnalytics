"""Fictional sample data for `serve.py --demo`, so the dashboard can be tried before any platform is connected.

Same columns as dashboard_data.csv and followers_history.csv. Every number and caption is made up;
the same seed always gives the same data.
"""
import csv
import io
import math
import random
from datetime import date, datetime, timedelta

COLUMNS = ["id", "platform", "content", "format", "date", "year", "month", "weekday", "hour", "time", "time",
           "views", "reach", "likes", "comments", "shares", "saves", "follows", "profile_visits",
           "replies", "link_clicks", "watch_hours", "duration_sec", "er_base", "earnings_usd", "country", "caption", "link"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

SUBJECTS = ["Sunrise over the old harbor", "Fog rolling through the pine forest", "City lights from the rooftop",
            "Autumn colors along the river", "Blue hour on the bridge", "First snow in the mountains",
            "Lavender fields in bloom", "Storm clouds over the coast", "Quiet streets after the rain",
            "Golden hour at the lighthouse", "Reflections in the canal", "Night market glow",
            "Tulip rows at dawn", "Waves at the cliffs", "Windmills in the mist", "Northern lights over the lake",
            "Cherry blossoms in the park", "Frozen waterfall", "Desert dunes at sunset", "Train through the valley"]
HOOKS = ["Save this spot for your next trip", "Would you visit?", "Which one is your favorite?",
         "Behind the shot: settings in the comments", "One morning, three locations", "Wait for the end",
         "Before and after the edit", "Tag someone you'd bring here"]

# Where the fictional posts were taken: (place, country, weight). Some captions name no place.
PLACES = [("Lisbon", "Portugal", 6), ("Porto", "Portugal", 3), ("Sintra", "Portugal", 2), ("Seville", "Spain", 3),
          ("Barcelona", "Spain", 2), ("Paris", "France", 2), ("Provence", "France", 1), ("Lake Como", "Italy", 2),
          ("Hallstatt", "Austria", 1), ("Iceland", "Iceland", 1), ("", "", 4)]

# platform: (followers now, followers 3 years ago, posts per year, median views, formats with weights)
PLATFORMS = {
    "Instagram": (48200, 9100, 140, 9000, [("Reel", 6), ("Carousel", 3), ("Photo", 2)]),
    "Facebook": (6400, 1200, 90, 2500, [("Reel", 6), ("Photo", 3), ("Link", 1)]),
    "TikTok": (21300, 2400, 110, 7000, [("Reel", 1)]),
    "Threads": (3900, 0, 70, 450, [("Text", 4), ("Photo", 3), ("Carousel", 1)]),
    "YouTube": (2100, 350, 40, 1800, [("Reel", 3), ("Video", 1)]),
}
THREADS_START = date(2023, 7, 6)


def _views(rng, median):
    # Heavy-tailed, like real social reach: most posts near the median, a few break out.
    v = median * math.exp(rng.gauss(0, 0.9))
    if rng.random() < 0.03:
        v *= rng.uniform(15, 80)
    return int(v)


def generate(seed=7, today=None):
    rng = random.Random(seed)
    today = today or date.today()
    start = today - timedelta(days=3 * 365)
    posts = []
    for platform, (_, _, per_year, median, formats) in PLATFORMS.items():
        first = max(start, THREADS_START) if platform == "Threads" else start
        n = int(per_year * (today - first).days / 365)
        fmts, weights = zip(*formats)
        for i in range(n):
            d = first + timedelta(days=rng.randrange((today - first).days))
            fmt = rng.choices(fmts, weights)[0]
            hour = rng.choices(range(24), [1] * 6 + [2, 3, 3, 3, 3, 3, 4, 4, 4, 5, 6, 8, 9, 8, 6, 4, 3, 2])[0]
            views = _views(rng, median * (1.4 if fmt == "Reel" else 1))
            growth = 0.6 + 0.4 * (d - start).days / (today - start).days  # bigger audience later on
            views = int(views * growth)
            reach = int(views * rng.uniform(0.55, 0.85)) if platform in ("Instagram", "Facebook") else views
            likes = int(views * rng.uniform(0.02, 0.07))
            comments = int(likes * rng.uniform(0.005, 0.03))
            shares = int(likes * rng.uniform(0.02, 0.12))
            saves = int(likes * rng.uniform(0.03, 0.15)) if platform in ("Instagram", "Facebook") else None
            follows = int(views * rng.uniform(0.0003, 0.002)) if platform not in ("TikTok", "Threads") else None
            dur = rng.randint(7, 55) if fmt == "Reel" else rng.randint(240, 900) if fmt == "Video" else None
            earnings = round(views / 1000 * rng.uniform(0.01, 0.05), 2) if platform == "Facebook" and fmt == "Reel" and views > 3000 else None
            er_base = max(reach, views) if platform in ("Instagram", "Facebook") else views
            place, country = rng.choices(PLACES, [p[2] for p in PLACES])[0][:2]
            caption = "%s in %s. %s" % (rng.choice(SUBJECTS), place, rng.choice(HOOKS)) if place else "%s. %s" % (rng.choice(SUBJECTS), rng.choice(HOOKS))
            posts.append({
                "id": "DEMO-%s-%d" % (platform[:2].upper(), i), "platform": platform, "content": "Post", "format": fmt,
                "date": d.isoformat(), "year": str(d.year), "month": "%02d" % d.month, "weekday": DAYS[d.weekday()],
                "hour": str(hour), "time": "%02d:%02d" % (hour, rng.randrange(60)), "views": views, "reach": reach, "likes": likes, "comments": comments, "shares": shares,
                "saves": saves, "follows": follows, "profile_visits": None, "replies": None, "link_clicks": None,
                "watch_hours": round(views * (dur or 20) * 0.4 / 3600, 1) if dur else None, "duration_sec": dur,
                "er_base": er_base, "earnings_usd": earnings, "country": country, "caption": caption[:100], "link": "",
            })
    # Instagram stories: daily-ish, small, short-lived.
    for i in range(int((today - start).days * 0.6)):
        d = start + timedelta(days=rng.randrange((today - start).days))
        views = int(rng.uniform(600, 2400) * (0.6 + 0.4 * (d - start).days / (today - start).days))
        likes = int(views * rng.uniform(0.005, 0.02))
        posts.append({c: None for c in COLUMNS} | {
            "id": "DEMO-ST-%d" % i, "platform": "Instagram", "content": "Story", "format": "Story",
            "date": d.isoformat(), "year": str(d.year), "month": "%02d" % d.month, "weekday": DAYS[d.weekday()],
            "hour": str(rng.randint(7, 22)), "views": views, "reach": int(views * 0.92), "likes": likes,
            "comments": 0, "shares": int(views * 0.004), "er_base": views, "caption": "", "link": ""})
    posts.sort(key=lambda r: r["date"], reverse=True)

    followers = []
    for platform, (now, then, _, _, _) in PLATFORMS.items():
        first = THREADS_START if platform == "Threads" else start
        days = (today - first).days
        value = float(then if platform != "Threads" else 1500)
        for k in range(days + 1):
            day = first + timedelta(days=k)
            remaining = days - k
            # Drift towards today's count, with small daily noise and the odd jump after a breakout post.
            step = (now - value) / max(remaining, 1) if remaining else now - value
            value += step + rng.gauss(0, max(1, now * 0.0004))
            if rng.random() < 0.004:
                value += now * rng.uniform(0.01, 0.04)
            followers.append({"date": day.isoformat(), "platform": platform, "followers": max(0, int(round(value)))})
        followers[-1]["followers"] = now
    return _csv(posts, COLUMNS), _csv(followers, ["date", "platform", "followers"])


def _csv(rows, columns):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: "" if r.get(c) is None else r[c] for c in columns})
    return buf.getvalue().encode("utf-8")


if __name__ == "__main__":
    p, f = generate()
    print("%d post rows, %d follower rows (%s)" % (p.count(b"\n") - 1, f.count(b"\n") - 1, datetime.now().date()))
