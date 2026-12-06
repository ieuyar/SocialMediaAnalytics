# TiktokAnalytics

Pulls statistics for Etem Visuals' social accounts into CSV files for the analytics dashboard.

- `tiktok_sync.py`: every TikTok video with lifetime views, likes, comments and shares, plus a follower snapshot, via TikTok's official API (Login Kit, `video.list`).
- `build_dashboard_data.py`: merges the TikTok data with the Instagram and Facebook exports from Meta Business Suite into one `dashboard_data.csv`.

Standard library only. Needs Python 3.9 or newer (`python3 --version`).

## One-time setup

1. Clone the repo to your Mac, outside Google Drive:
   ```sh
   git clone https://github.com/ieuyar/TiktokAnalytics.git ~/Developer/TiktokAnalytics
   cd ~/Developer/TiktokAnalytics
   cp settings.example.env settings.env
   ```
2. Open `settings.env` and fill in:
   - `TIKTOK_CLIENT_KEY` and `TIKTOK_CLIENT_SECRET`: from TikTok for Developers, then your app, then **Sandbox**, then **Credentials**.
   - `TIKTOK_REDIRECT_URI`: exactly the Redirect URI registered under Login Kit (currently `https://etemvisuals.com/`).
   - `STATS_DIR`: your Social Media Statistics folder (already set to the Google Drive path).

   `settings.env` is git-ignored. Never commit it or share the secret.
3. Log in once:
   ```sh
   python3 tiktok_sync.py login
   ```
   Your browser opens TikTok. Approve, and TikTok sends you to etemvisuals.com with `?code=...` in the address bar. Copy that **whole address** and paste it into Terminal. The login is saved in `.tokens/tiktok.json` (git-ignored) and renews itself.

## Every time you want fresh numbers

```sh
cd ~/Developer/TiktokAnalytics
python3 tiktok_sync.py            # TikTok videos and follower snapshot
python3 build_dashboard_data.py   # rebuild dashboard_data.csv with all platforms
```

For Instagram and Facebook, first drop new Meta Business Suite exports into `Instagram/Posts`, `Instagram/Stories` and `Facebook/Posts` in your stats folder.

## What gets written (in `STATS_DIR`)

| File | Contents |
|---|---|
| `TikTok/tiktok_videos.csv` | Every public video with its current lifetime stats |
| `TikTok/tiktok_profile_history.csv` | One row per sync: followers, following, total likes, video count |
| `TikTok/history/videos_YYYY-MM-DD.csv` | Dated copy of each sync, so you can track how videos grow |
| `dashboard_data.csv` | Instagram, Facebook and TikTok combined, one row per post or story |

## Troubleshooting

- **"Not logged in yet" / "login has expired"**: run `python3 tiktok_sync.py login` again.
- **`scope_not_authorized`**: a scope is missing from the app (Sandbox, then Scopes) or wasn't approved at login. Fix it, then log in again.
- **Login fails right away**: in Sandbox mode only accounts listed under **Sandbox settings, then Target users** can log in. Make sure @ieuyar is there; it can take up to an hour to activate.
- **Fewer videos than your profile shows**: the API only returns public videos.

## Notes

- The app runs in TikTok's **Sandbox** mode, which needs no review and only works for your own (target-user) accounts. To offer this to clients, switch to Production, verify the URLs under **URL properties**, and submit the app for review.
- TikTok's API doesn't expose reach or saves per video, so those columns stay empty for TikTok. Engagement rate uses `er_base`: the larger of reach and views for Instagram and Facebook, follower count (from the latest sync) for TikTok.
