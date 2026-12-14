# Arcobaleno

Repository of ООО «Аркобалено» (dental clinics «Аркобалено» and «Албис»): XML/YML feeds of doctors and services for Yandex, plus photos.

## Yandex Metrika and Yandex Direct (read-only)

Use `tools/yandex_api.py` (Python stdlib only). It never changes anything: Metrika is read with GET, Direct only through `get` methods and the Reports service. Do not add write calls.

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
```

Docs: Metrika Reports API https://yandex.ru/dev/metrika/ru/stat/ , Direct API v5 https://yandex.ru/dev/direct/doc/ru/ .
