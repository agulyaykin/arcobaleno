# Arcobaleno

Repository of ООО «Аркобалено» (dental clinics «Аркобалено» and «Албис»): XML/YML feeds of doctors and services for Yandex, plus photos.

## Yandex Metrika and Yandex Direct

Use `tools/yandex_api.py` (Python stdlib only). Metrika is read-only (GET). Direct is read through `get` methods and the Reports service; since 2026-12-16 the owner allows a small set of Direct write commands (Anton's decision; `keyword-add`, `adgroup-add` and `sharedset-remove` added 2026-12-19).

Rules for Direct writes:
- Only the write commands built into the script: `neg-add`, `sharedset-create`, `sharedset-attach`, `sharedset-remove`, `excluded-sites-add`, `keyword-add`, `adgroup-add`, `keyword-update`, `keyword-bid`, `suspend`, `resume`, `daily-budget`. Do not add Metrika writes, deletes, or calls to `campaigns.delete`, `ads.*`, billing or strategy changes without a new explicit decision from the owner.
- Every write command is a dry run by default. Run it without `--apply` first, show the planned change to the person, and run with `--apply` only after they approve that change in the conversation.
- Мастер кампаний / ЕПК (e.g. 100899361, 704713436) are not returned by API v5: they can only be changed in the web interface.

- Metrika counter: `34807820`. Direct login: `arcobaleno-dent`.
- Auth: in cloud sessions the environment's network secrets add the `Authorization` header for `api-metrika.yandex.net` and `api.direct.yandex.com`, so no token is needed in the container. Locally, set `YANDEX_OAUTH_TOKEN`. Never print, log or commit the token.
- If a request fails with "cannot reach ..." the host is not allowed in the environment; if it fails with 401/403 or Direct error 53, the token is missing or expired.

Common commands:

```bash
python3 tools/yandex_api.py metrika counter
python3 tools/yandex_api.py metrika goals
python3 tools/yandex_api.py metrika stat --metrics ym:s:visits,ym:s:users,ym:s:bounceRate \
    --dimensions ym:s:lastTrafficSource --date1 30daysAgo --date2 today --table
python3 tools/yandex_api.py direct campaigns
python3 tools/yandex_api.py direct report --date-from 2026-11-01 --date-to 2026-11-30
python3 tools/yandex_api.py direct get keywords --params '{"SelectionCriteria": {"CampaignIds": [123]}, "FieldNames": ["Id", "Keyword", "Bid"]}'

# writes: dry run first, then the same command with --apply after approval
python3 tools/yandex_api.py direct neg-add --campaign 714677086 --phrases "аркобалено,arcobaleno"
python3 tools/yandex_api.py direct excluded-sites-add --campaign 714677086 --file sites.txt
python3 tools/yandex_api.py direct suspend --campaign 713401018
python3 tools/yandex_api.py direct keyword-add --adgroup 789 --file keywords.txt
python3 tools/yandex_api.py direct keyword-bid --id 456 --bid 350
```

Docs: Metrika Reports API https://yandex.ru/dev/metrika/ru/stat/ , Direct API v5 https://yandex.ru/dev/direct/doc/ru/ .
