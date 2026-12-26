# Setup: always-on scanner page + alerts (free)

This runs the scan once a day after the close on GitHub Actions, publishes the results as a web page on
GitHub Pages (never sleeps), and sends you a Telegram message and/or an email when something changes.

## 1. Put the files on GitHub
1. Create a free GitHub account, then a **new public repository** (for example `turtle-scanner`).
2. Upload everything from this folder keeping the same layout, including the hidden `.github/workflows/scan.yml`:
   `turtle_core.py`, `run_scan.py`, `requirements-scan.txt`, `docs/index.html`, `.github/workflows/scan.yml`
   (`app.py` and `requirements.txt` are only for the optional Streamlit version).
   Tip: if the web uploader skips the hidden folder, click Add file > Create new file, type
   `.github/workflows/scan.yml` as the name, and paste the file contents.

## 2. Turn on the web page
Repository Settings > Pages > Source: **Deploy from a branch** > Branch `main`, folder `/docs` > Save.
Your page will be at `https://<your-username>.github.io/<repo-name>/`.

## 3. Alerts (set up one or both, both are optional)
Settings > Secrets and variables > Actions > **Secrets** > New repository secret.

**Telegram (easiest)**
1. In Telegram, message **@BotFather**, send `/newbot`, follow the prompts, and copy the token.
2. Send any message to your new bot.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and copy the number after `"chat":{"id":`.
4. Add secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.

**Email (Gmail)**
1. Turn on 2-step verification for your Google account, then create an **App password** (Google account > Security).
2. Add secrets `SMTP_USER` (your Gmail address), `SMTP_PASS` (the app password) and `EMAIL_TO` (where to send).
   For another provider also add `SMTP_HOST` as a secret/variable (port 465, SSL).

## 4. Optional settings (Settings > Secrets and variables > Actions > Variables)
- `SITE_URL`: your Pages link, added to every alert.
- `ACCOUNT` (default 100000) and `RISK_PCT` (default 0.25): used for the unit sizes in alerts.
  The public page does not use your real account size.
- `TIERS`: `robust` (19 assets, default), `robust,traded` (25) or `robust,traded,other` (all 48).
- `ALWAYS_DIGEST`: set to `1` to get a status summary every day, not only on changes.

## 5. First run
Actions tab > **Daily scan** > Run workflow. Check that the page appears and that the first run sends you a status
summary. To test alerts alone, run `python run_scan.py --test-alert` with the secrets set as environment variables.

## What you get
- **Breakout triggered:** the last daily bar broke above the 20-day high (you may already be in if you use buy-stop orders).
- **Near entry:** within 2% of the breakout level; place a buy-stop above the level, stop shown.
- **Exited:** a tracked trade is no longer open (stop hit).
- **Trailing stop updates:** the 10-day-low stop moved up; raise your stop order.

## Things to know
- It runs Tuesday to Saturday at 00:30 UTC, which is after the Monday to Friday US close and after the crypto day
  closes. It only uses completed daily bars.
- GitHub pauses scheduled workflows in a public repository after 60 days with no repository activity. The daily results
  commit should count as activity, but check the Actions tab now and then and re-enable the workflow if it was paused.
- Yahoo Finance data can be delayed or missing for a ticker; missing tickers are listed in `docs/scan.json`.
- Open trades are rebuilt by replaying the rules over two years, so compare them with your real fills.
