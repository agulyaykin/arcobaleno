#!/usr/bin/env python3
"""Read-only access to Yandex Metrika and Yandex Direct for ООО «Аркобалено».

Only the Python standard library is used. Nothing here can change data:
Metrika is queried through GET requests only, and Direct only through the
"get" method of its services and the Reports service.

Authentication (one of the two):
  * Network secrets in the cloud environment: the proxy adds the
    Authorization header itself for api-metrika.yandex.net and
    api.direct.yandex.com. The token never reaches the container.
    In that case leave YANDEX_OAUTH_TOKEN unset.
  * Environment variable YANDEX_OAUTH_TOKEN (for local runs): the script adds
    "Authorization: OAuth <token>" for Metrika and "Bearer <token>" for Direct.

Defaults (can be overridden with env vars or flags):
  METRIKA_COUNTER_ID = 34807820
  DIRECT_CLIENT_LOGIN = arcobaleno-dent  (sent as Client-Login only if set
                        explicitly; not needed when the token belongs to it)

Examples:
  python3 tools/yandex_api.py metrika counter
  python3 tools/yandex_api.py metrika goals
  python3 tools/yandex_api.py metrika stat --metrics ym:s:visits,ym:s:users \
      --dimensions ym:s:lastTrafficSource --date1 30daysAgo --date2 today
  python3 tools/yandex_api.py direct campaigns
  python3 tools/yandex_api.py direct get ads --params '{"SelectionCriteria": {"CampaignIds": [123]}, "FieldNames": ["Id", "State"]}'
  python3 tools/yandex_api.py direct report --date-from 2026-11-01 --date-to 2026-11-30 \
      --fields Date,CampaignName,Impressions,Clicks,Cost,Conversions
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

METRIKA_BASE = "https://api-metrika.yandex.net"
DIRECT_BASE = "https://api.direct.yandex.com/json/v5"

DEFAULT_COUNTER = os.environ.get("METRIKA_COUNTER_ID", "34807820")
DEFAULT_CLIENT_LOGIN = os.environ.get("DIRECT_CLIENT_LOGIN", "")

TOKEN = os.environ.get("YANDEX_OAUTH_TOKEN", "").strip()


class ApiError(RuntimeError):
    pass


def _request(url: str, *, headers: dict, data: bytes | None = None, method: str = "GET"):
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        return e.code, dict(e.headers), body
    except urllib.error.URLError as e:
        raise ApiError(f"cannot reach {urllib.parse.urlsplit(url).hostname}: {e.reason} "
                       "(is the host allowed in the environment's network settings?)") from None


# ---------------------------------------------------------------- Metrika ---

def metrika_get(path: str, params: dict | None = None) -> dict:
    headers = {"Accept": "application/json"}
    if TOKEN:
        headers["Authorization"] = f"OAuth {TOKEN}"
    url = METRIKA_BASE + path
    if params:
        url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    status, _, body = _request(url, headers=headers)
    if status != 200:
        raise ApiError(f"Metrika HTTP {status}: {body[:2000]}")
    return json.loads(body)


def cmd_metrika(args) -> None:
    cid = args.counter
    if args.action == "counter":
        out = metrika_get(f"/management/v1/counter/{cid}")
    elif args.action == "goals":
        out = metrika_get(f"/management/v1/counter/{cid}/goals")
    elif args.action == "stat":
        out = metrika_get("/stat/v1/data", {
            "ids": cid,
            "metrics": args.metrics,
            "dimensions": args.dimensions,
            "date1": args.date1,
            "date2": args.date2,
            "filters": args.filters,
            "sort": args.sort,
            "limit": args.limit,
            "accuracy": "full",
            "lang": "ru",
        })
        if args.table:
            _print_metrika_table(out)
            return
    else:  # raw GET to any read endpoint
        if not args.path.startswith(("/stat/", "/management/")):
            raise SystemExit("path must start with /stat/ or /management/")
        params = dict(p.split("=", 1) for p in args.param)
        out = metrika_get(args.path, params)
    print(json.dumps(out, ensure_ascii=False, indent=2))


def _print_metrika_table(out: dict) -> None:
    q = out.get("query", {})
    cols = q.get("dimensions", []) + q.get("metrics", [])
    print("\t".join(cols))
    for row in out.get("data", []):
        dims = [d.get("name") or d.get("id") or "" for d in row.get("dimensions", [])]
        mets = [f"{m:.2f}".rstrip("0").rstrip(".") if isinstance(m, float) else str(m) for m in row.get("metrics", [])]
        print("\t".join(str(x) for x in dims + mets))
    totals = out.get("totals")
    if totals:
        print("ИТОГО\t" + "\t" * max(len(q.get("dimensions", [])) - 1, 0) + "\t".join(str(t) for t in totals))


# ----------------------------------------------------------------- Direct ---

def _direct_headers(client_login: str) -> dict:
    headers = {
        "Accept-Language": "ru",
        "Content-Type": "application/json; charset=utf-8",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    if client_login:
        headers["Client-Login"] = client_login
    return headers


def direct_get(service: str, params: dict, client_login: str) -> dict:
    body = json.dumps({"method": "get", "params": params}).encode("utf-8")
    status, headers, text = _request(
        f"{DIRECT_BASE}/{service}", headers=_direct_headers(client_login), data=body, method="POST"
    )
    if status != 200:
        raise ApiError(f"Direct HTTP {status}: {text[:2000]}")
    data = json.loads(text)
    if "error" in data:
        raise ApiError(f"Direct error: {json.dumps(data['error'], ensure_ascii=False)}")
    units = headers.get("Units") or headers.get("units")
    if units:
        print(f"# Units (spent/remaining/daily): {units}", file=sys.stderr)
    return data["result"]


def direct_report(params: dict, client_login: str, max_wait: int = 600) -> str:
    headers = _direct_headers(client_login)
    headers.update({
        "processingMode": "auto",
        "returnMoneyInMicros": "false",
        "skipReportHeader": "true",
        "skipReportSummary": "true",
    })
    body = json.dumps({"params": params}).encode("utf-8")
    waited = 0
    while True:
        status, rh, text = _request(f"{DIRECT_BASE}/reports", headers=headers, data=body, method="POST")
        if status == 200:
            return text
        if status in (201, 202):
            pause = int(rh.get("retryIn") or rh.get("Retryin") or 5)
            waited += pause
            if waited > max_wait:
                raise ApiError("Direct report is still not ready; try again later")
            print(f"# report is being built, retry in {pause}s", file=sys.stderr)
            time.sleep(pause)
            continue
        raise ApiError(f"Direct Reports HTTP {status}: {text[:2000]}")


def cmd_direct(args) -> None:
    login = args.client_login
    if args.action == "campaigns":
        res = direct_get("campaigns", {
            "SelectionCriteria": {},
            "FieldNames": ["Id", "Name", "Type", "State", "Status", "StartDate", "DailyBudget", "Statistics"],
        }, login)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.action == "get":
        params = json.loads(args.params)
        res = direct_get(args.service, params, login)
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.action == "report":
        name = args.name or f"claude-{args.report_type}-{args.date_from}-{args.date_to}-{int(time.time())}"
        params = {
            "SelectionCriteria": {"DateFrom": args.date_from, "DateTo": args.date_to},
            "FieldNames": args.fields.split(","),
            "ReportName": name,
            "ReportType": args.report_type,
            "DateRangeType": "CUSTOM_DATE",
            "Format": "TSV",
            "IncludeVAT": "YES" if args.vat else "NO",
        }
        if args.goals:
            params["Goals"] = args.goals.split(",")
            params["AttributionModels"] = [args.attribution]
        print(direct_report(params, login), end="")


# ------------------------------------------------------------------- main ---

def main() -> None:
    p = argparse.ArgumentParser(description="Read-only Yandex Metrika / Direct client")
    sub = p.add_subparsers(dest="api", required=True)

    m = sub.add_parser("metrika")
    m.add_argument("--counter", default=DEFAULT_COUNTER)
    msub = m.add_subparsers(dest="action", required=True)
    msub.add_parser("counter", help="counter settings")
    msub.add_parser("goals", help="list of goals")
    s = msub.add_parser("stat", help="Reports API /stat/v1/data")
    s.add_argument("--metrics", required=True, help="e.g. ym:s:visits,ym:s:users")
    s.add_argument("--dimensions", default="")
    s.add_argument("--date1", default="30daysAgo")
    s.add_argument("--date2", default="today")
    s.add_argument("--filters", default="")
    s.add_argument("--sort", default="")
    s.add_argument("--limit", default="100")
    s.add_argument("--table", action="store_true", help="print TSV instead of JSON")
    r = msub.add_parser("raw", help="GET any /stat/ or /management/ endpoint")
    r.add_argument("path")
    r.add_argument("--param", action="append", default=[], help="key=value, repeatable")
    m.set_defaults(func=cmd_metrika)

    d = sub.add_parser("direct")
    d.add_argument("--client-login", default=DEFAULT_CLIENT_LOGIN,
                   help="Client-Login header (only for agency/representative tokens)")
    dsub = d.add_subparsers(dest="action", required=True)
    dsub.add_parser("campaigns", help="list campaigns")
    g = dsub.add_parser("get", help="'get' method of any service (ads, adgroups, keywords, ...)")
    g.add_argument("service")
    g.add_argument("--params", required=True, help="JSON params of the get method")
    rep = dsub.add_parser("report", help="Reports service, TSV")
    rep.add_argument("--date-from", required=True)
    rep.add_argument("--date-to", required=True)
    rep.add_argument("--fields", default="Date,CampaignName,Impressions,Clicks,Ctr,Cost,AvgCpc,Conversions")
    rep.add_argument("--report-type", default="CAMPAIGN_PERFORMANCE_REPORT")
    rep.add_argument("--goals", default="", help="Metrika goal ids, comma separated")
    rep.add_argument("--attribution", default="AUTO")
    rep.add_argument("--vat", action="store_true", help="include VAT in money fields")
    rep.add_argument("--name", default="")
    d.set_defaults(func=cmd_direct)

    args = p.parse_args()
    try:
        args.func(args)
    except ApiError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
