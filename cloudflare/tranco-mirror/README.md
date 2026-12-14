# tranco-mirror

A Cloudflare Worker that keeps a copy of the daily [Tranco](https://tranco-list.eu)
top-1M list in R2. The Blog Writer checks outbound links against this list, so it keeps
working when tranco-list.eu is down.

The Worker never parses the list. It stores the zip byte-for-byte, so each run uses only
a few milliseconds of CPU and fits the Workers free plan. The desktop app downloads the
zip about once a week and builds its own SQLite index (`backend/app/services/tranco.py`).

| Route | What it returns |
| --- | --- |
| `GET /v1/meta` | `listId`, `fetchedAt`, `checkedAt`, `bytes`, `citation` |
| `GET /v1/top-1m.csv.zip` | The latest list: a zip holding a `rank,domain` CSV (~8 MB) |
| `GET /v1/lists/<ID>/top-1m.csv.zip` | One of the last 8 stored lists, by its Tranco ID |
| `POST /v1/refresh` | Refreshes now if the copy is more than 20 hours old; a fresh copy is left alone |

An hourly cron does the refresh. It only downloads when the stored copy is 20 or more
hours old, so in practice that's once a day, with an automatic retry if a day's fetch
fails. A download that isn't a real zip of at least 1 MB never replaces the last good
copy.

## Deploy your own

```bash
npx wrangler r2 bucket create tranco-list
```

```bash
npx wrangler deploy
```

Then set `TRANCO_MIRROR_URL=https://tranco-mirror.<your-subdomain>.workers.dev` for the
backend.

Tranco: Le Pochat et al., "Tranco: A Research-Oriented Top Sites Ranking Hardened Against
Manipulation", NDSS 2019. Cite the list ID you used (`/v1/meta` → `citation`).
