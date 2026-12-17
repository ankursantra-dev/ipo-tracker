# IPO GMP Tracker, auto-updating

`index.html` is the app. It loads `data.json` every time it opens, every 5 minutes while open, and when you switch back to it.
`update_data.py` reads ipowatch.in and rewrites `data.json`. GitHub runs it every 30 minutes for free.

## One-time setup (about 5 minutes)

1. Create a new **public** repository on GitHub, for example `ipo-tracker`.
2. Upload everything in this folder to it, including the hidden `.github` folder.
   On the GitHub website: Add file, Upload files, then drag the whole folder in.
3. In the repository: Settings, Pages, set Source to "Deploy from a branch", branch `main`, folder `/ (root)`, Save.
4. In the repository: Settings, Actions, General, Workflow permissions, choose "Read and write permissions", Save.
5. Open the Actions tab, pick "Update IPO data", press "Run workflow" once to check it works (green tick = fine).
6. Your app is at `https://YOUR-USERNAME.github.io/ipo-tracker/`. Open it on your phone and add it to the Home Screen.

After that nothing needs doing. If a run fails (for example the site changes its layout or blocks GitHub), `data.json`
stays as it was, and the app shows "· old" next to the update time once the data is a day old.

## Notes

- Data comes from ipowatch.in. Check their terms before sharing the app publicly. It is meant for personal use.
- Times are approximate: GitHub may start a scheduled run a few minutes late.
- To change how often it runs, edit the `cron` line in `.github/workflows/update-ipo-data.yml`.
