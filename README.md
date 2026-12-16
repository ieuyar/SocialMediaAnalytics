# SocialMediaAnalytics

**Your own Supermetrics, for one creator.** Pulls post-level statistics from Instagram, Facebook, TikTok, Threads and YouTube through their official APIs, keeps the history in CSV files in a folder you own (a synced Google Drive folder works well), and merges everything into one table that any dashboard or BI tool can read.

Built for the [Etem Visuals](https://etemvisuals.com) accounts: about 280K followers across five platforms, synced every morning since late 2026.

![Dashboard built on dashboard_data.csv](docs/dashboard.png)

- **Every post, every platform, one table.** Views, reach, likes, comments, shares, saves, follows, watch time and earnings in a single `dashboard_data.csv`, with the same columns everywhere.
- **Follower history.** Followers per platform per day, rebuilt as far back as each API allows (YouTube since the channel began, Facebook two years, Instagram about 30 days, then grown by the daily run).
- **No subscription, no server.** Python standard library only. A daily `launchd` job on your Mac does the work; your data never leaves your own accounts and folder.
- **Official APIs only.** Your own developer apps, your own consent, polite request volumes. No scraping.

## How it works

```mermaid
flowchart LR
    IG[Instagram] --> M[meta/instagram.py]
    FB[Facebook Page] --> F[meta/facebook.py]
    IG & FB --> FO[meta/followers.py]
    TT[TikTok] --> T[tiktok/sync.py<br/>tiktok/business.py]
    TH[Threads] --> TS[threads/sync.py]
    YT[YouTube] --> Y[youtube/sync.py]
    M & F & FO & T & TS & Y --> D[(STATS_DIR<br/>per-platform CSVs)]
    D --> B[build_dashboard_data.py]
    B --> C[dashboard_data.csv<br/>followers_history.csv]
    C --> V[dashboard/serve.py<br/>or Power BI / Looker Studio / Qlik]
```

`run_sync.sh` runs every sync and then the merge; `schedule.sh` installs it as a daily job. A platform you haven't connected is skipped, and if one platform fails the others are still merged.

| File | What it does |
|---|---|
| `meta/login.py` | Connects your Meta app to your Facebook Page and Instagram account, once |
| `meta/instagram.py` | Every Instagram post, reel and story with views, reach, likes, comments, shares, saves, follows |
| `meta/facebook.py` | Facebook Page: every post and reel with views, viewers, reactions, comments, shares, clicks, watch time, earnings |
| `meta/followers.py` | Daily follower history for Instagram and the Facebook Page |
| `tiktok/sync.py` | Every TikTok video with lifetime views, likes, comments and shares, plus a follower snapshot (personal API) |
| `tiktok/business.py` | Optional: the same plus reach, saves and watch time per video (TikTok API for Business) |
| `threads/sync.py` | Threads: followers, every post with views, likes, replies, reposts, quotes, shares, and daily profile views |
| `youtube/sync.py` | YouTube: subscribers, every video and Short with views, likes, comments, shares, watch time, subscribers gained, earnings, and daily subscriber history |
| `build_dashboard_data.py` | Merges all platforms into `dashboard_data.csv` and `followers_history.csv` |
| `run_sync.sh` / `schedule.sh` | Run everything / install the daily run (macOS `launchd`) |
| `dashboard/serve.py` | Serves the dashboard on `localhost` (page in `dashboard/`) |
| `countries.py` | Guesses each post's country from its caption |
| `common.py` | Shared settings, HTTP and CSV helpers |

## Try it in 10 seconds

```sh
git clone https://github.com/ieuyar/SocialMediaAnalytics.git
cd SocialMediaAnalytics
python3 dashboard/serve.py --demo
```

The dashboard opens with fictional sample data for all five platforms, so you can see what you'll get before setting up any developer apps.

## Requirements

- Python 3.9 or newer (`python3 --version`). No packages to install.
- macOS for the built-in daily schedule. The scripts themselves run anywhere; on Linux, call `run_sync.sh` from `cron`.
- A developer app on each platform you want to track (free). The setup below walks through each one; budget 15 to 30 minutes per platform the first time.
- An `https://` address you control to use as the OAuth redirect for TikTok and Threads (your website's home page is fine). YouTube logs in through `localhost` instead.

## Setup

1. Clone the repo, outside any synced folder, and create your settings file:
   ```sh
   git clone https://github.com/ieuyar/SocialMediaAnalytics.git
   cd SocialMediaAnalytics
   cp settings.example.env settings.env
   ```
2. In `settings.env`, set `STATS_DIR` to the folder where the CSVs should go, and `TIMEZONE` to your time zone. Then fill in the keys for each platform as you connect it below.

`settings.env` and the saved logins in `.tokens/` are git-ignored. Never commit them, and paste tokens only into Terminal, never into a chat or a document.

### TikTok

TikTok has two APIs, and you can use either or both:

| | Personal (`tiktok/sync.py`) | Business (`tiktok/business.py`) |
|---|---|---|
| Views, likes, comments, shares, followers | Yes | Yes |
| Reach (unique viewers) | No: views stand in for it | Yes |
| Saves (favorites) | No | Yes |
| Watch time, average watch time, completion rate | No | Yes |
| Follows and profile views per video | No | Yes |
| Works with | Any TikTok account | A TikTok Business account |
| Developer account | TikTok for Developers, anyone | TikTok API for Business: a company with an email and website on its own domain; profile and app review take a few business days |

Start with the personal one if you're not sure; you can add the business one later and the dashboard combines them per video.

#### Personal: TikTok for Developers

1. [TikTok for Developers](https://developers.tiktok.com/): create an app, add **Login Kit**, and add the scopes `user.info.basic`, `user.info.stats` and `video.list`.
2. Under Login Kit, register your redirect address. Put the same address in `settings.env` as `TIKTOK_REDIRECT_URI`, character for character.
3. In **Sandbox**, add your own TikTok account under **Target users**, and copy the **Client key** and **Client secret** into `settings.env`.
4. Run `python3 tiktok/sync.py login`. Your browser opens TikTok; approve, and TikTok sends you to your redirect address with `?code=...` in the address bar. Copy that **whole address** and paste it into Terminal. The login renews itself.

#### Business: TikTok API for Business

1. Switch your TikTok profile to a **Business account** if it isn't one (TikTok app: Settings, Account, Switch to Business Account).
2. At [business-api.tiktok.com](https://business-api.tiktok.com/), create a TikTok for Business account with an email on your own domain, then **Register as a developer** (user type: Direct Advertiser) with your company website. TikTok reviews the profile, usually within three business days.
3. Fill in the **Accounts API access application** if TikTok asks for it: you read your own account's organic data, read-only.
4. **Create an app**: any name, a read-only description, your website as the advertiser redirect URL, and under **TikTok accounts** only **Account user** (basic info and insights) and **Get account media**. Nothing for posting, comments or ads. Submit it for review.
5. Once approved, on the app's page set the **TikTok account holder redirect URL** (your website is fine), then copy the **App ID**, **Secret** and the **TikTok account holder authorization URL** (it starts with `https://www.tiktok.com/`; the advertiser authorization URL on the same page won't work) into `settings.env` as `TIKTOK_BIZ_APP_ID`, `TIKTOK_BIZ_SECRET` and `TIKTOK_BIZ_AUTH_URL`.
6. Run `python3 tiktok/business.py login`, approve as your TikTok Business account, and paste the address TikTok sends you to. Then `python3 tiktok/business.py`.

The access token lasts a day and the refresh token a year; the daily run renews both, so you only log in again if the Mac doesn't run the sync for a year.

### Instagram and Facebook (Meta)

1. Meta for Developers: create an app (use case **Other**, type **Business**), keep it in **Development** mode, and add the **Instagram** product. Put the **App ID** and **App Secret** (App settings, Basic) in `settings.env`.
2. Make sure the app belongs to your business portfolio (App settings, Basic, **Business portfolio**).
3. In **Meta Business Suite**, go to **Settings**, then **Users**, then **System users**, and **Add** one (for example `analytics-sync`, role Admin).
4. On that system user, **Assign assets**: your Facebook Page, your Instagram account, and the app. Give it full control or at least the insights/analytics access.
5. Click **Generate new token**: pick the app, set expiry to **Never**, and tick
   `business_management`, `pages_show_list`, `pages_read_engagement`, `read_insights`, `instagram_basic`, `instagram_manage_insights`.
6. Copy the token and run `python3 meta/login.py`. Paste it into Terminal (input is hidden), never into a chat or a file.
7. Run `python3 meta/instagram.py --full` for the first full pull.

The system-user token never expires; nothing needs renewing. (A User Access Token from Graph API Explorer also works; the script swaps it for a long-lived one.) Meta only shares story insights for 24 hours, so stories are collected by the daily run while they're live; any older Business Suite story exports you drop in the stats folder are kept as history.

### Threads

Threads has its own API with its own login, separate from the Meta app above.

1. Meta for Developers, **Create app**, use case **Access the Threads API** (any name). Keep it in Development mode.
2. **Use cases**, then **Access the Threads API**, then **Permissions**: make sure `threads_basic` and `threads_manage_insights` are added.
3. Same use case, **Settings**: add your redirect address (the same `https://` address you put in `THREADS_REDIRECT_URI`) to **Redirect callback URLs** (also fill in the uninstall and delete callback URLs; the same address is fine). Copy the **Threads app ID** and **Threads app secret** into `settings.env` as `THREADS_APP_ID` and `THREADS_APP_SECRET`.
4. **App roles**, then **Roles**, then **Add people**, role **Threads Tester**, your Threads username. Then accept the invite on Threads: profile, **Settings**, **Account**, **Website permissions**, **Invites**.
5. Run `python3 threads/sync.py login`, allow access, and paste the address Threads sends you to (with `?code=...`) into Terminal.
6. Run `python3 threads/sync.py --full` for the first pull.

The token lasts 60 days and each daily run renews it, so it only needs logging in again if the Mac doesn't run the sync for two months.

### YouTube

1. [Google Cloud Console](https://console.cloud.google.com/): create a project (any name).
2. **APIs & Services**, **Library**: enable **YouTube Data API v3** and **YouTube Analytics API**.
3. **APIs & Services**, **OAuth consent screen** (Google Auth Platform): app name, your email, audience **External**. Add yourself under test users if asked, then on **Audience** press **Publish app** so the status is **In production**. In Testing, Google ends the login every 7 days.
4. **Credentials**, **Create credentials**, **OAuth client ID**, type **Desktop app**. Put its client ID and secret in `settings.env` as `YOUTUBE_CLIENT_ID` and `YOUTUBE_CLIENT_SECRET`.
5. Run `python3 youtube/sync.py login`. Pick the Google account, and the channel if it has several, that you want to track. Google warns the app isn't verified: **Advanced**, **Go to ... (unsafe)**; it's your own app. Google then sends you straight back to Terminal.
6. Run `python3 youtube/sync.py`.

Shorts are told apart by date and length (since September 2020; up to 60 seconds, or 3 minutes from 15 October 2024), since the API has no Shorts flag. Private and unlisted uploads are kept in the CSV but left out of the dashboard. YouTube Analytics lags 2 to 3 days, so the newest videos' watch time and the last days of subscriber history fill in later.

## Getting fresh numbers

```sh
./run_sync.sh                     # every connected platform, then dashboard_data.csv
python3 meta/instagram.py         # just Instagram (add --full to refresh every post)
python3 meta/facebook.py          # just the Facebook Page (add --full to refresh every post)
python3 tiktok/sync.py            # just TikTok (personal API)
python3 tiktok/business.py        # just TikTok (business API, if set up)
python3 threads/sync.py           # just Threads (add --full to refresh every post)
python3 youtube/sync.py           # just YouTube
python3 meta/followers.py         # follower history for Instagram and Facebook
python3 build_dashboard_data.py   # just the merge
```

Daily runs refresh recent posts; the Sunday run refreshes everything. Older Meta Business Suite exports dropped into `Instagram/Posts`, `Instagram/Stories` and `Facebook/Posts` in your stats folder are merged in as history (useful for stories, whose insights Meta only shares for 24 hours).

## Run it automatically every day

```sh
./schedule.sh install          # daily at 07:15; or e.g. ./schedule.sh install 06:30
./schedule.sh status           # is it installed, and how did the last run go
./schedule.sh remove           # stop it
```

This uses macOS launchd, so it runs on your Mac with no server. If the Mac is asleep at that time, the run happens when it next wakes. Each run logs to `logs/` and shows a macOS notification only if something fails. If one platform fails, the others are still merged.

If the log shows "Operation not permitted" for the Google Drive folder, give Python access: System Settings, then Privacy & Security, then Full Disk Access, and add the Python shown by `./schedule.sh install`.

### Or in the cloud, with your computer off (GitHub Actions)

If `STATS_DIR` is a Google Drive folder, GitHub can run the sync every morning instead of your Mac. Each run downloads the CSVs from Drive, syncs every platform, uploads what changed and saves the renewed logins. It is free: a run takes a few minutes of a private repo's 2,000 free minutes a month.

It runs in a **separate private repo** that holds only the workflow and your logins, encrypted. The code still comes from this repo. Don't run it in a public repo: GitHub shows the logs of public repos to everyone, and the logs show your numbers.

1. In the Google Cloud project you made for YouTube, turn on the **Google Drive API** (APIs & Services, then Library). On the OAuth consent screen, the app should be **In production**. In Testing, Google ends the login after 7 days.
2. Let the sync use your Drive: `python3 cloud/drive.py login`
3. Install the GitHub CLI and sign in: `brew install gh`, then `gh auth login`
4. `./cloud/setup.sh install`. This makes the private repo `social-sync-runner`, sends `settings.env` and your logins as encrypted GitHub secrets, turns off the Mac's daily sync and starts a first run.

After that:

```sh
./cloud/setup.sh run              # sync now
./cloud/setup.sh status           # the last runs
./cloud/setup.sh tokens tiktok    # after logging in to a platform again on your computer
./cloud/setup.sh settings         # after changing settings.env
```

GitHub sometimes skips a scheduled run when it is busy, so the workflow tries four times a day and only the first run that starts syncs. GitHub emails you when a run fails. After a `git pull` that changes `cloud/workflow.yml`, run `./cloud/setup.sh workflow`. Sunday runs refresh every post, as on the Mac. The run time in `cloud/workflow.yml` is in UTC, so 07:15 in Amsterdam in winter becomes 08:15 in summer.

### Staying in the platforms' good books

- Only official APIs, with your own registered apps and your own consent. No scraping, no automating the apps or websites.
- One run a day is about 15 TikTok requests, and for Instagram one request per recent post plus a few. The Instagram sync reads Meta's usage headers and stops at 75% of the limit; the next run carries on.
- Don't schedule it more than a few times a day; the numbers don't change meaningfully faster than that.
- Keep `settings.env` and `.tokens/` private (both are git-ignored).
- A TikTok app in **Sandbox** mode is meant for testing with your own accounts. It works for personal use; to track other people's accounts, submit it for Production review.
- If a saved login expires or you revoke it (TikTok app: Settings, Security, Apps and services), the run fails with a notification. Run `python3 tiktok/sync.py login` once.

## The dashboard

```sh
python3 dashboard/serve.py          # opens http://localhost:8000
python3 dashboard/serve.py --lan    # also open it on your phone, on the same Wi-Fi
python3 dashboard/serve.py --demo   # made-up sample data: try it before connecting anything
```

`serve.py` runs while its Terminal window is open. To keep the dashboard running in the background instead, starting at login and coming back if it stops:

```sh
./dashboard/service.sh install          # http://localhost:8000; add a port (8080) or --lan if you like
./dashboard/service.sh status
./dashboard/service.sh restart          # after a git pull that changed serve.py
./dashboard/service.sh remove
```

A local page that reads `dashboard_data.csv` and `followers_history.csv` straight from your `STATS_DIR`: an Overview and a tab per platform, filters by format, year, month, country and caption, headline numbers with a summary of the current selection, follower history per platform, views and engagement over time, views by country, best day and hour to post, Facebook monetization, a sortable Top 50, and every post in a sortable table you can download as CSV. Long sections fold away. Reload it after a sync to see the new numbers. Filters are kept in the address bar, so a view can be bookmarked. The title comes from `DASHBOARD_NAME` and `DASHBOARD_HANDLE` in `settings.env`: "Your Name - @handle Social Media Analytics".

Nothing to install and nothing leaves your computer: the server is the Python standard library, [d3](https://d3js.org) is bundled in `dashboard/vendor/`, and only the dashboard's own files and those two CSVs are served. With `--lan`, anyone on your network can open it while it runs.

## Using another BI tool

`dashboard_data.csv` has one row per post or story, with the same columns for every platform:

| Column | Meaning |
|---|---|
| `id`, `platform`, `content`, `format` | Post id, platform, content type, format (`Reel`, `Photo`, `Carousel`, `Story`, `Text`, `Video`, `Link`, `Other`) |
| `date`, `year`, `month`, `weekday`, `hour`, `time` | When it was posted, in your `TIMEZONE` (`time` as HH:MM) |
| `views`, `reach` | Views and accounts reached (reach equals views where the platform has no reach metric) |
| `likes`, `comments`, `shares`, `saves`, `replies` | Engagement counts |
| `follows`, `profile_visits`, `link_clicks` | Follows and visits the post drove, where the platform reports them |
| `watch_hours`, `duration_sec` | Watch time and video length |
| `er_base` | The denominator for engagement rate on this row |
| `earnings_usd` | Monetization earnings, where the platform reports them |
| `country` | The country the post is about, guessed from its caption (empty when it names no place) |
| `caption`, `link` | First 100 characters of the caption, and the post's link |

`followers_history.csv` has followers per platform per day. To add history from before the syncs, such as counts from old screenshots, put them in `followers_manual.csv` in `STATS_DIR` (columns `date,platform,followers,note`); synced counts win on the same day. Point Power BI, Looker Studio, Qlik or Excel at these two files; with `STATS_DIR` in a synced folder the dashboard updates itself after each morning run.

## What gets written (in `STATS_DIR`)

| File | Contents |
|---|---|
| `TikTok/tiktok_videos.csv` | Every public video with its current lifetime stats |
| `TikTok/tiktok_business_videos.csv` | With the business API: every video with reach, saves and watch time |
| `TikTok/tiktok_profile_history.csv` | One row per sync: followers, following, total likes, video count |
| `TikTok/history/videos_YYYY-MM-DD.csv` | Dated copy of each sync, to track how videos grow |
| `Instagram/API/instagram_posts.csv` | Every post and reel with its latest insights |
| `Instagram/API/instagram_stories.csv` | Every story collected while live |
| `Instagram/API/instagram_profile_history.csv` | One row per sync: followers, following, media count |
| `Facebook/API/facebook_posts.csv` | Every Facebook post and reel with its latest insights |
| `Facebook/API/facebook_earnings_daily.csv` | Page monetization earnings per day, when Meta shares them |
| `Facebook/API/facebook_page_history.csv` | One row per sync: Page followers and likes |
| `Instagram/API/instagram_followers_daily.csv` | Followers per day, rebuilt from daily gains (approximate: unfollows aren't in Meta's daily metric) |
| `Facebook/API/facebook_followers_daily.csv` | Page followers per day |
| `Threads/threads_posts.csv` | Every Threads post with its latest insights |
| `Threads/threads_profile_history.csv` | One row per sync: Threads followers |
| `Threads/threads_views_daily.csv` | Profile views per day, last 2 years |
| `YouTube/youtube_videos.csv` | Every video and Short with lifetime stats and analytics |
| `YouTube/youtube_channel_history.csv` | One row per sync: subscribers, total views, video count |
| `YouTube/youtube_followers_daily.csv` | Subscribers per day since the channel began |
| `YouTube/youtube_earnings_daily.csv` | Estimated revenue per day, if monetized |
| `followers_history.csv` | Followers per platform per day, for the dashboard |
| `dashboard_data.csv` | All platforms combined, one row per post or story |

## Troubleshooting

- **"Not logged in yet" / "login has expired"**: run `python3 tiktok/sync.py login` again.
- **`scope_not_authorized`**: a scope is missing from the app (Sandbox, then Scopes) or wasn't approved at login. Fix it, then log in again.
- **Login fails right away**: in Sandbox mode only accounts listed under **Sandbox settings, then Target users** can log in.
- **Certificate errors**: something on the network inspects HTTPS. The script already trusts the macOS keychain; otherwise set `CA_BUNDLE` in `settings.env`.
- **Fewer videos than your profile shows**: the API only returns public videos.

- **A platform is skipped by `run_sync.sh`**: it only runs syncs whose login exists in `.tokens/`. Run that platform's `login` first.

## Notes on the numbers

- Reels and videos are one format, `Reel`, on every platform except long YouTube videos (`Video`). YouTube Shorts are told apart by date and length, since the API has no Shorts flag.
- Engagement-rate base (`er_base`): the larger of reach and views for Instagram and Facebook; views for TikTok, Threads and YouTube.
- Country comes from the caption: country names, flag emojis, and well-known cities, regions and landmarks, also inside run-together hashtags (#amsterdamcity). The country mentioned most wins. Add places it doesn't know with `COUNTRY_KEYWORDS` in `settings.env` (e.g. `COUNTRY_KEYWORDS=my village:Germany`) or extend `PLACES` in `countries.py`. To set the country of a single post, add a row to `country_overrides.csv` in `STATS_DIR` (columns `id,country,note`, with the `id` from `dashboard_data.csv`); those always win.
- Facebook Reel views include replays (`fb_reels_total_plays`), matching what Meta shows in the app.
- TikTok's personal API has no reach, saves or follows per video; the business API has all three. YouTube and Threads have no reach either. Where reach is missing it's set to views, so totals aren't misleadingly low.
- Some platforms don't offer affordable API access at all (X charges per call; Reddit closed new API access in 2026), so they aren't included.

## License

[MIT](LICENSE). Not affiliated with Meta, TikTok, Google or YouTube. You're responsible for following each platform's developer terms with your own apps.
