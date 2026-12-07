# SocialMediaAnalytics

Pulls statistics for Etem Visuals' social accounts into CSV files for the analytics dashboard, using each platform's official API.

| Folder / file | What it does | Status |
|---|---|---|
| `tiktok/sync.py` | Every TikTok video with lifetime views, likes, comments and shares, plus a follower snapshot (TikTok Login Kit, `video.list`) | Live |
| `meta/instagram.py` | Every Instagram post, reel and story with views, reach, likes, comments, shares, saves, follows (Meta Graph API) | Live |
| `meta/login.py` | Connects the Meta app to your Page and Instagram, once | Live |
| `meta/followers.py` | Daily follower history: Instagram's last ~30 days (rebuilt from daily gains), the Facebook Page up to 2 years back | Live |
| `meta/facebook.py` | Facebook Page: followers, every post and reel with views, viewers, reactions, comments, shares, clicks, watch time, earnings | Live |
| `threads/sync.py` | Threads: followers, every post with views, likes, replies, reposts, quotes, shares, and daily profile views (Threads API) | Live |
| `youtube/sync.py` | YouTube: subscribers, every video and Short with views, likes, comments, shares, watch time, subscribers gained, earnings, and daily subscriber history since the channel began (YouTube Data and Analytics APIs) | Live |
| `build_dashboard_data.py` | Merges all platforms into one `dashboard_data.csv` | Live |
| `run_sync.sh` | Runs every sync, then the merge. Used by the daily schedule | Live |
| `schedule.sh` | Installs the daily run on your Mac (launchd) | Live |
| `common.py` | Shared settings and CSV helpers | |

Standard library only. Needs Python 3.9 or newer (`python3 --version`).

## One-time setup

1. Clone the repo to your Mac, outside Google Drive, and create your settings file:
   ```sh
   git clone https://github.com/ieuyar/SocialMediaAnalytics.git
   cd SocialMediaAnalytics
   cp settings.example.env settings.env
   ```
2. Open `settings.env` and fill in:
   - `TIKTOK_CLIENT_KEY` and `TIKTOK_CLIENT_SECRET`: from TikTok for Developers, then your app, then **Sandbox**, then **Credentials**.
   - `TIKTOK_REDIRECT_URI`: exactly the Redirect URI registered under Login Kit (currently `https://etemvisuals.com/`).
   - `STATS_DIR`: your Social Media Statistics folder (already set to the Google Drive path).

   `settings.env` is git-ignored. Never commit it or share the secret.
3. Log in to TikTok once:
   ```sh
   python3 tiktok/sync.py login
   ```
   Your browser opens TikTok. Approve, and TikTok sends you to etemvisuals.com with `?code=...` in the address bar. Copy that **whole address** and paste it into Terminal. The login is saved in `.tokens/tiktok.json` (git-ignored) and renews itself.

## Connecting Instagram (Meta) once

1. Meta for Developers: create an app (use case **Other**, type **Business**), keep it in **Development** mode, and add the **Instagram** product. Put the **App ID** and **App Secret** (App settings, Basic) in `settings.env`.
2. Make sure the app belongs to your business portfolio (App settings, Basic, **Business portfolio**).
3. In **Meta Business Suite**, go to **Settings**, then **Users**, then **System users**, and **Add** one (for example `analytics-sync`, role Admin).
4. On that system user, **Assign assets**: your Facebook Page, your Instagram account, and the app. Give it full control or at least the insights/analytics access.
5. Click **Generate new token**: pick the app, set expiry to **Never**, and tick
   `business_management`, `pages_show_list`, `pages_read_engagement`, `read_insights`, `instagram_basic`, `instagram_manage_insights`.
6. Copy the token and run `python3 meta/login.py`. Paste it into Terminal (input is hidden), never into a chat or a file.
7. Run `python3 meta/instagram.py --full` for the first full pull.

The system-user token never expires; nothing needs renewing. (A User Access Token from Graph API Explorer also works; the script swaps it for a long-lived one.) Meta only shares story insights for 24 hours, so stories are collected by the daily run while they're live; your old Business Suite story exports stay in the dashboard as history.

## Connecting Threads once

Threads has its own API with its own login, separate from the Meta app above.

1. Meta for Developers, **Create app**, use case **Access the Threads API** (call it e.g. "Etem Visuals Threads"). Keep it in Development mode.
2. **Use cases**, then **Access the Threads API**, then **Permissions**: make sure `threads_basic` and `threads_manage_insights` are added.
3. Same use case, **Settings**: add `https://etemvisuals.com/` to **Redirect callback URLs** (also fill in the uninstall and delete callback URLs; the same address is fine). Copy the **Threads app ID** and **Threads app secret** into `settings.env` as `THREADS_APP_ID` and `THREADS_APP_SECRET`.
4. **App roles**, then **Roles**, then **Add people**, role **Threads Tester**, your Threads username. Then accept the invite on Threads: profile, **Settings**, **Account**, **Website permissions**, **Invites**.
5. Run `python3 threads/sync.py login`, allow access, and paste the address Threads sends you to (with `?code=...`) into Terminal.
6. Run `python3 threads/sync.py --full` for the first pull.

The token lasts 60 days and each daily run renews it, so it only needs logging in again if the Mac doesn't run the sync for two months.

## Connecting YouTube once

1. [Google Cloud Console](https://console.cloud.google.com/): create a project (e.g. "Etem Visuals Analytics").
2. **APIs & Services**, **Library**: enable **YouTube Data API v3** and **YouTube Analytics API**.
3. **APIs & Services**, **OAuth consent screen** (Google Auth Platform): app name, your email, audience **External**. Add yourself under test users if asked, then on **Audience** press **Publish app** so the status is **In production**. In Testing, Google ends the login every 7 days.
4. **Credentials**, **Create credentials**, **OAuth client ID**, type **Desktop app**. Put its client ID and secret in `settings.env` as `YOUTUBE_CLIENT_ID` and `YOUTUBE_CLIENT_SECRET`.
5. Run `python3 youtube/sync.py login`. Pick the account (and channel) that owns Etem Visuals (@ieuyar). Google warns the app isn't verified: **Advanced**, **Go to ... (unsafe)**; it's your own app. Google then sends you straight back to Terminal.
6. Run `python3 youtube/sync.py`.

Shorts are told apart by date and length (since September 2020; up to 60 seconds, or 3 minutes from 15 October 2024), since the API has no Shorts flag. Private and unlisted uploads are kept in the CSV but left out of the dashboard. YouTube Analytics lags 2 to 3 days, so the newest videos' watch time and the last days of subscriber history fill in later.

## Getting fresh numbers

By hand:
```sh
./run_sync.sh                     # all platforms, then dashboard_data.csv
python3 tiktok/sync.py            # or just TikTok
python3 meta/instagram.py         # or just Instagram (add --full to refresh every post)
python3 meta/facebook.py          # or just the Facebook Page (add --full to refresh every post)
python3 threads/sync.py           # or just Threads (add --full to refresh every post)
python3 youtube/sync.py           # or just YouTube
python3 meta/followers.py         # follower history (Instagram ~30 days back, Facebook up to 2 years)
python3 build_dashboard_data.py   # or just the merge
```

For Instagram and Facebook, until their syncs exist, drop new Meta Business Suite exports into `Instagram/Posts`, `Instagram/Stories` and `Facebook/Posts` in your stats folder.

## Run it automatically every day

```sh
./schedule.sh install          # daily at 07:15; or e.g. ./schedule.sh install 06:30
./schedule.sh status           # is it installed, and how did the last run go
./schedule.sh remove           # stop it
```

This uses macOS launchd, so it runs on your Mac with no server. If the Mac is asleep at that time, the run happens when it next wakes. Each run logs to `logs/` and shows a macOS notification only if something fails. If one platform fails, the others are still merged.

If the log shows "Operation not permitted" for the Google Drive folder, give Python access: System Settings, then Privacy & Security, then Full Disk Access, and add the Python shown by `./schedule.sh install`.

### Staying in the platforms' good books

- Only official APIs, with your own registered apps and your own consent. No scraping, no automating the apps or websites.
- One run a day is about 15 TikTok requests, and for Instagram one request per recent post plus a few. The Instagram sync reads Meta's usage headers and stops at 75% of the limit; the next run carries on.
- Don't schedule it more than a few times a day; the numbers don't change meaningfully faster than that.
- Keep `settings.env` and `.tokens/` private (both are git-ignored).
- The TikTok app is in **Sandbox** mode, meant for testing with your own accounts. For long-term or client use, submit it for Production review (verify the URLs under **URL properties** first).
- If a saved login expires or you revoke it (TikTok app: Settings, Security, Apps and services), the run fails with a notification. Run `python3 tiktok/sync.py login` once.

## What gets written (in `STATS_DIR`)

| File | Contents |
|---|---|
| `TikTok/tiktok_videos.csv` | Every public video with its current lifetime stats |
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

## Notes on the numbers

- Formats: reels and videos are one format, `Reel`, on every platform.
- Engagement rate base (`er_base`): the larger of reach and views for Instagram and Facebook; follower count from the latest sync for TikTok.
- `earnings_usd`: Facebook content monetization plus Stars, from the Business Suite exports (lifetime per post as of the export).
- TikTok's API doesn't expose reach, saves or follows per video, so those columns stay empty for TikTok.
