// Cloudflare Worker that starts the "Update snow data and publish" GitHub workflow every hour.
// GitHub's own schedule on free accounts often runs only every 10-14 hours, so this nudges it.
//
// Setup (Cloudflare dashboard > Workers & Pages > Create > Worker):
//   1. Paste this file as the Worker code and deploy.
//   2. Settings > Variables and Secrets: add a Secret named GH_TOKEN. Make it at
//      github.com/settings/personal-access-tokens/new: "Only select repositories" =
//      sledbros-snow, Repository permissions > Actions = "Read and write". Nothing else.
//   3. Settings > Trigger Events > Cron Triggers: add  17 * * * *  (every hour at :17).
export default {
  async scheduled(event, env, ctx) {
    const r = await fetch(
      "https://api.github.com/repos/clarker555/sledbros-snow/actions/workflows/update.yml/dispatches",
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GH_TOKEN}`,
          Accept: "application/vnd.github+json",
          "User-Agent": "sledbros-hourly-trigger",
        },
        body: JSON.stringify({ ref: "main" }),
      },
    );
    if (r.status !== 204) console.log("dispatch failed", r.status, await r.text());
  },
};
