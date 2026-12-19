#!/usr/bin/env python3
"""Access to Yandex Metrika and Yandex Direct for ООО «Аркобалено».

Only the Python standard library is used. Metrika is read-only (GET requests).
Direct is read through the "get" method of its services and the Reports
service. A small set of Direct write commands exists (minus phrases, shared
sets of minus phrases, excluded sites, keyword text and bids, suspend/resume,
daily budget). Every write command is a dry run by default: it prints what
would change and sends nothing. The change is sent only with --apply.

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

Write commands (dry run unless --apply):
  python3 tools/yandex_api.py direct neg-add --campaign 714677086 --phrases "аркобалено,arcobaleno"
  python3 tools/yandex_api.py direct sharedset-create --name "Конкуренты" --file minus.txt
  python3 tools/yandex_api.py direct sharedset-attach --set 123 --campaign 714677086 --campaign 714676095
  python3 tools/yandex_api.py direct sharedset-remove --set 123 --phrases "беременности"
  python3 tools/yandex_api.py direct excluded-sites-add --campaign 714677086 --file sites.txt
  python3 tools/yandex_api.py direct keyword-add --adgroup 789 --file keywords.txt
  python3 tools/yandex_api.py direct adgroup-add --campaign 714677086 --name "Имплантация" --like 789
  python3 tools/yandex_api.py direct write --service ads --method add --params-file ads.json
  python3 tools/yandex_api.py direct keyword-update --id 456 --text "стоматология сзао"
  python3 tools/yandex_api.py direct keyword-bid --id 456 --bid 350
  python3 tools/yandex_api.py direct suspend --campaign 713401018
  python3 tools/yandex_api.py direct daily-budget --campaign 714676095 --amount 700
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


def direct_call(service: str, method: str, params: dict, client_login: str) -> dict:
    body = json.dumps({"method": method, "params": params}).encode("utf-8")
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


def direct_get(service: str, params: dict, client_login: str) -> dict:
    return direct_call(service, "get", params, client_login)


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
    if args.action in WRITE_COMMANDS:
        WRITE_COMMANDS[args.action](args)
        return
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


# ---------------------------------------------------------- Direct writes ---
# Every command below prints the planned change and sends it only with --apply.

MICROS = 1_000_000
EXCLUDED_SITES_LIMIT = 1000


def _read_list(args) -> list[str]:
    items: list[str] = []
    if getattr(args, "phrases", None):
        items += [x.strip() for x in args.phrases.replace("\n", ",").split(",")]
    if getattr(args, "file", None):
        with open(args.file, encoding="utf-8") as f:
            items += [x.strip() for x in f.read().splitlines()]
    seen, out = set(), []
    for x in items:
        if x and x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    if not out:
        raise SystemExit("nothing to add: pass --phrases or --file")
    return out


def _get_campaigns(ids: list[int], login: str, extra: list[str] | None = None) -> list[dict]:
    params = {"SelectionCriteria": {"Ids": ids}, "FieldNames": ["Id", "Name", "Type"] + (extra or [])}
    camps = direct_get("campaigns", params, login).get("Campaigns", [])
    found = {c["Id"] for c in camps}
    missing = [i for i in ids if i not in found]
    if missing:
        raise ApiError(f"campaigns not returned by the API: {missing} "
                       "(Мастер кампаний / ЕПК are not available through API v5)")
    return camps


def _check_result(res: dict, key: str) -> None:
    for r in res.get(key, []):
        if r.get("Errors"):
            raise ApiError(f"Direct refused: {json.dumps(r['Errors'], ensure_ascii=False)}")
        if r.get("Warnings"):
            print(f"# warning: {json.dumps(r['Warnings'], ensure_ascii=False)}", file=sys.stderr)


def _send(args, service: str, method: str, params: dict, result_key: str) -> None:
    if not args.apply:
        print(f"DRY RUN: would call {service}.{method} with:")
        print(json.dumps(params, ensure_ascii=False, indent=2))
        print("Nothing was sent. Repeat with --apply to make the change.")
        return
    res = direct_call(service, method, params, args.client_login)
    _check_result(res, result_key)
    print(f"APPLIED: {service}.{method}")
    print(json.dumps(res, ensure_ascii=False, indent=2))


def cmd_neg_add(args) -> None:
    new = _read_list(args)
    for c in _get_campaigns(args.campaign, args.client_login, ["NegativeKeywords"]):
        cur = (c.get("NegativeKeywords") or {}).get("Items", []) or []
        low = {x.lower() for x in cur}
        add = [x for x in new if x.lower() not in low]
        print(f"Campaign {c['Id']} «{c['Name']}»: {len(cur)} minus phrases now, adding {len(add)}: {add}")
        if not add:
            continue
        _send(args, "campaigns", "update",
              {"Campaigns": [{"Id": c["Id"], "NegativeKeywords": {"Items": cur + add}}]}, "UpdateResults")


def cmd_sharedset_create(args) -> None:
    items = _read_list(args)
    print(f"New shared set «{args.name}» with {len(items)} minus phrases")
    _send(args, "negativekeywordsharedsets", "add",
          {"NegativeKeywordSharedSets": [{"Name": args.name, "NegativeKeywords": items}]}, "AddResults")


def cmd_sharedset_remove(args) -> None:
    drop = {x.lower() for x in _read_list(args)}
    res = direct_get("negativekeywordsharedsets", {"SelectionCriteria": {"Ids": [args.set]},
                                                    "FieldNames": ["Id", "Name", "NegativeKeywords"]}, args.client_login)
    sets = res.get("NegativeKeywordSharedSets", [])
    if not sets:
        raise ApiError(f"shared set {args.set} not found")
    st = sets[0]
    cur = st.get("NegativeKeywords") or []
    keep = [x for x in cur if x.lower() not in drop]
    gone = [x for x in cur if x.lower() in drop]
    missing = sorted(drop - {x.lower() for x in gone})
    print(f"Shared set {st['Id']} «{st['Name']}»: {len(cur)} phrases now, removing {len(gone)}: {gone}")
    if missing:
        print(f"# not in the set, ignored: {missing}")
    if not gone:
        return
    if not keep:
        raise ApiError("refusing to empty the set")
    _send(args, "negativekeywordsharedsets", "update",
          {"NegativeKeywordSharedSets": [{"Id": st["Id"], "NegativeKeywords": keep}]}, "UpdateResults")


def cmd_sharedset_attach(args) -> None:
    for c in _get_campaigns(args.campaign, args.client_login):
        if c["Type"] != "TEXT_CAMPAIGN":
            raise ApiError(f"campaign {c['Id']} has type {c['Type']}; only TEXT_CAMPAIGN is supported here")
    camps = direct_get("campaigns", {"SelectionCriteria": {"Ids": args.campaign}, "FieldNames": ["Id", "Name"],
                                     "TextCampaignFieldNames": ["NegativeKeywordSharedSetIds"]},
                       args.client_login)["Campaigns"]
    for c in camps:
        cur = ((c.get("TextCampaign") or {}).get("NegativeKeywordSharedSetIds") or {}).get("Items", []) or []
        if args.set in cur:
            print(f"Campaign {c['Id']} «{c['Name']}»: set {args.set} is already attached")
            continue
        print(f"Campaign {c['Id']} «{c['Name']}»: shared sets {cur} -> {cur + [args.set]}")
        _send(args, "campaigns", "update",
              {"Campaigns": [{"Id": c["Id"], "TextCampaign": {"NegativeKeywordSharedSetIds": {"Items": cur + [args.set]}}}]},
              "UpdateResults")


def cmd_excluded_sites_add(args) -> None:
    new = _read_list(args)
    for c in _get_campaigns(args.campaign, args.client_login, ["ExcludedSites"]):
        cur = (c.get("ExcludedSites") or {}).get("Items", []) or []
        low = {x.lower() for x in cur}
        add = [x for x in new if x.lower() not in low]
        total = cur + add
        print(f"Campaign {c['Id']} «{c['Name']}»: {len(cur)} excluded sites now, adding {len(add)}: {add}")
        if len(total) > EXCLUDED_SITES_LIMIT:
            raise ApiError(f"Direct allows at most {EXCLUDED_SITES_LIMIT} excluded sites per campaign")
        if not add:
            continue
        _send(args, "campaigns", "update",
              {"Campaigns": [{"Id": c["Id"], "ExcludedSites": {"Items": total}}]}, "UpdateResults")


def _get_keyword(kid: int, login: str) -> dict:
    res = direct_get("keywords", {"SelectionCriteria": {"Ids": [kid]},
                                  "FieldNames": ["Id", "Keyword", "CampaignId", "AdGroupId", "State", "Bid"]}, login)
    kws = res.get("Keywords", [])
    if not kws:
        raise ApiError(f"keyword {kid} not found")
    return kws[0]


def _get_adgroup(gid: int, login: str) -> dict:
    res = direct_get("adgroups", {"SelectionCriteria": {"Ids": [gid]},
                                  "FieldNames": ["Id", "Name", "CampaignId", "RegionIds", "Type"]}, login)
    groups = res.get("AdGroups", [])
    if not groups:
        raise ApiError(f"ad group {gid} not found")
    return groups[0]


def cmd_keyword_add(args) -> None:
    new = _read_list(args)
    g = _get_adgroup(args.adgroup, args.client_login)
    cur = direct_get("keywords", {"SelectionCriteria": {"AdGroupIds": [g["Id"]]},
                                  "FieldNames": ["Id", "Keyword"]}, args.client_login).get("Keywords", [])
    have = {k["Keyword"].split(" -")[0].strip().lower() for k in cur}
    add = [x for x in new if x.split(" -")[0].strip().lower() not in have]
    print(f"Ad group {g['Id']} «{g['Name']}» (campaign {g['CampaignId']}): "
          f"{len(cur)} keywords now, adding {len(add)}: {add}")
    if len(cur) + len(add) > 200:
        raise ApiError("an ad group holds at most 200 keywords; split the list")
    if not add:
        return
    _send(args, "keywords", "add",
          {"Keywords": [{"AdGroupId": g["Id"], "Keyword": x} for x in add]}, "AddResults")


def cmd_adgroup_add(args) -> None:
    like = _get_adgroup(args.like, args.client_login)
    camp = _get_campaigns([args.campaign], args.client_login)[0]
    print(f"New ad group «{args.name}» in campaign {camp['Id']} «{camp['Name']}», "
          f"regions copied from ad group {like['Id']}: {like['RegionIds']}")
    print("# note: a new ad group serves only after an ad is added to it")
    _send(args, "adgroups", "add",
          {"AdGroups": [{"Name": args.name, "CampaignId": camp["Id"], "RegionIds": like["RegionIds"]}]},
          "AddResults")


def cmd_write(args) -> None:
    """Any Direct API v5 write: service + method + params (owner's decision of 2026-12-19)."""
    params = json.loads(args.params) if args.params else {}
    if args.params_file:
        with open(args.params_file, encoding="utf-8") as f:
            params = json.load(f)
    if args.method == "get":
        raise SystemExit("use `direct get` for reads")
    keys = {"add": "AddResults", "update": "UpdateResults", "delete": "DeleteResults",
            "suspend": "SuspendResults", "resume": "ResumeResults", "archive": "ArchiveResults",
            "unarchive": "UnarchiveResults", "moderate": "ModerateResults", "set": "SetResults",
            "setAuto": "SetAutoResults", "toggle": "ToggleResults"}
    print(f"# {args.service}.{args.method}")
    _send(args, args.service, args.method, params, keys.get(args.method, "Results"))


def cmd_keyword_update(args) -> None:
    k = _get_keyword(args.id, args.client_login)
    print(f"Keyword {k['Id']} (campaign {k['CampaignId']}): «{k['Keyword']}» -> «{args.text}»")
    _send(args, "keywords", "update", {"Keywords": [{"Id": k["Id"], "Keyword": args.text}]}, "UpdateResults")


def cmd_keyword_bid(args) -> None:
    for kid in args.id:
        k = _get_keyword(kid, args.client_login)
        old = (k.get("Bid") or 0) / MICROS
        print(f"Keyword {k['Id']} «{k['Keyword']}» (campaign {k['CampaignId']}): search bid {old:g} -> {args.bid:g} RUB")
        _send(args, "keywordbids", "set",
              {"KeywordBids": [{"KeywordId": k["Id"], "SearchBid": int(round(args.bid * MICROS))}]}, "SetResults")


def cmd_suspend_resume(args) -> None:
    method = args.action  # "suspend" or "resume"
    if args.campaign:
        for c in _get_campaigns(args.campaign, args.client_login, ["State"]):
            print(f"Campaign {c['Id']} «{c['Name']}»: state {c['State']} -> {method}")
        _send(args, "campaigns", method, {"SelectionCriteria": {"Ids": args.campaign}}, f"{method.capitalize()}Results")
    if args.keyword:
        for kid in args.keyword:
            k = _get_keyword(kid, args.client_login)
            print(f"Keyword {k['Id']} «{k['Keyword']}» (campaign {k['CampaignId']}): state {k['State']} -> {method}")
        _send(args, "keywords", method, {"SelectionCriteria": {"Ids": args.keyword}}, f"{method.capitalize()}Results")
    if not args.campaign and not args.keyword:
        raise SystemExit("pass --campaign or --keyword")


def cmd_daily_budget(args) -> None:
    camps = direct_get("campaigns", {"SelectionCriteria": {"Ids": args.campaign}, "FieldNames": ["Id", "Name", "DailyBudget"],
                                     "TextCampaignFieldNames": ["BiddingStrategy"]}, args.client_login).get("Campaigns", [])
    for c in camps:
        st = ((c.get("TextCampaign") or {}).get("BiddingStrategy") or {}).get("Search", {}).get("BiddingStrategyType")
        if st and st not in ("HIGHEST_POSITION", "SERVING_OFF"):
            raise ApiError(f"campaign {c['Id']} uses strategy {st}: a daily budget works only with manual bidding; "
                           "change the weekly limit of the strategy instead")
    for c in _get_campaigns(args.campaign, args.client_login, ["DailyBudget"]):
        old = (c.get("DailyBudget") or {}).get("Amount")
        old_s = f"{old / MICROS:g}" if old else "not set"
        print(f"Campaign {c['Id']} «{c['Name']}»: daily budget {old_s} -> {args.amount:g} RUB")
        _send(args, "campaigns", "update",
              {"Campaigns": [{"Id": c["Id"], "DailyBudget": {"Amount": int(round(args.amount * MICROS)), "Mode": "STANDARD"}}]},
              "UpdateResults")


WRITE_COMMANDS = {
    "neg-add": cmd_neg_add,
    "sharedset-create": cmd_sharedset_create,
    "sharedset-attach": cmd_sharedset_attach,
    "sharedset-remove": cmd_sharedset_remove,
    "excluded-sites-add": cmd_excluded_sites_add,
    "keyword-add": cmd_keyword_add,
    "adgroup-add": cmd_adgroup_add,
    "keyword-update": cmd_keyword_update,
    "write": cmd_write,
    "keyword-bid": cmd_keyword_bid,
    "suspend": cmd_suspend_resume,
    "resume": cmd_suspend_resume,
    "daily-budget": cmd_daily_budget,
}


# ------------------------------------------------------------------- main ---

def main() -> None:
    p = argparse.ArgumentParser(description="Yandex Metrika (read-only) / Direct client; Direct writes need --apply")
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

    def w(name: str, help_: str):
        sp = dsub.add_parser(name, help=help_ + " (dry run unless --apply)")
        sp.add_argument("--apply", action="store_true", help="really send the change")
        return sp

    na = w("neg-add", "add minus phrases to campaigns, keeping the existing ones")
    na.add_argument("--campaign", type=int, action="append", required=True)
    na.add_argument("--phrases", help="comma or newline separated")
    na.add_argument("--file", help="one phrase per line")
    sc = w("sharedset-create", "create a shared set of minus phrases")
    sc.add_argument("--name", required=True)
    sc.add_argument("--phrases")
    sc.add_argument("--file")
    sa = w("sharedset-attach", "attach a shared set of minus phrases to text campaigns")
    sa.add_argument("--set", type=int, required=True)
    sa.add_argument("--campaign", type=int, action="append", required=True)
    sr_ = w("sharedset-remove", "remove phrases from a shared set of minus phrases")
    sr_.add_argument("--set", type=int, required=True)
    sr_.add_argument("--phrases", help="comma or newline separated")
    sr_.add_argument("--file", help="one phrase per line")
    es = w("excluded-sites-add", "add excluded sites/apps to campaigns, keeping the existing ones")
    es.add_argument("--campaign", type=int, action="append", required=True)
    es.add_argument("--phrases", help="comma or newline separated sites")
    es.add_argument("--file", help="one site per line")
    kadd = w("keyword-add", "add keywords to an ad group, skipping ones it already has")
    kadd.add_argument("--adgroup", type=int, required=True)
    kadd.add_argument("--phrases", help="comma or newline separated")
    kadd.add_argument("--file", help="one keyword per line")
    ga = w("adgroup-add", "create a text ad group (it needs an ad before it serves)")
    ga.add_argument("--campaign", type=int, required=True)
    ga.add_argument("--name", required=True)
    ga.add_argument("--like", type=int, required=True, help="ad group whose regions to copy")
    wr = w("write", "any Direct API v5 write method: --service ads --method add --params '{...}'")
    wr.add_argument("--service", required=True)
    wr.add_argument("--method", required=True)
    wr.add_argument("--params", help="JSON params of the method")
    wr.add_argument("--params-file", help="file with JSON params")
    ku = w("keyword-update", "change the text of a keyword")
    ku.add_argument("--id", type=int, required=True)
    ku.add_argument("--text", required=True)
    kb = w("keyword-bid", "set the search bid of keywords, RUB")
    kb.add_argument("--id", type=int, action="append", required=True)
    kb.add_argument("--bid", type=float, required=True)
    for name in ("suspend", "resume"):
        sr = w(name, f"{name} campaigns or keywords")
        sr.add_argument("--campaign", type=int, action="append", default=[])
        sr.add_argument("--keyword", type=int, action="append", default=[])
    db = w("daily-budget", "set the daily budget of campaigns, RUB")
    db.add_argument("--campaign", type=int, action="append", required=True)
    db.add_argument("--amount", type=float, required=True)
    d.set_defaults(func=cmd_direct)

    args = p.parse_args()
    try:
        args.func(args)
    except ApiError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
