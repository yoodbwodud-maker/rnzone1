"""
RN Zone KR (국내 주식 + ETF) 클라우드판 — GitHub Actions 에서 5분마다 실행 (PC 불필요)
설정: config.json  /  상태·알림기록: state.json (자동 커밋)
"""
from concurrent.futures import ThreadPoolExecutor
import json, os, re, time
from datetime import datetime
from zoneinfo import ZoneInfo
import requests

HDR = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Referer": "https://finance.naver.com/",
}
CFG = json.load(open("config.json", encoding="utf-8"))
STATE = (
    json.load(open("state.json", encoding="utf-8"))
    if os.path.exists("state.json")
    else {"states": {}, "alerts": [], "universe": {}, "universe_day": ""}
)
MAX_HIST_PER_RUN = 500
HIST_VER = 2


def ladder(lo=1_000, hi=10_000_000):
    out, d = [], 100
    while d <= hi:
        for m in (1, 1.5, 2, 3, 5, 7.5):
            val = int(round(d * m))
            if lo <= val <= hi:
                out.append(val)
        d *= 10
    return sorted(set(out))


L = ladder()


def fmt_rn(val):
    return f"{int(val):,}원"


def neighbors(p):
    lo = up = None
    for lv in L:
        if lv <= p:
            lo = lv
        elif up is None:
            up = lv
            break
    return lo, up


def lower_of(rn):
    i = L.index(rn)
    return L[i - 1] if i > 0 else None


def in_zone(p, rn, lo, hi):
    return rn * (1 - lo / 100) <= p <= rn * (1 + hi / 100)


def fetch_stock_universe(top_n):
    codes = {}
    if top_n <= 0:
        return codes

    per_market = max(top_n, 100)
    for market in ("KOSPI", "KOSDAQ"):
        page = 1
        while len(codes) < top_n * 2:
            try:
                url = f"https://m.stock.naver.com/api/stocks/marketValue/{market}?page={page}&pageSize=100"
                js = requests.get(url, headers=HDR, timeout=10).json()
                stocks = js.get("stocks") or []
                if not stocks:
                    break
                for s in stocks:
                    code = (s.get("itemCode") or "").strip()
                    if not re.fullmatch(r"\d{6}", code):
                        continue
                    try:
                        p = int(str(s.get("closePrice", "0")).replace(",", ""))
                    except ValueError:
                        continue
                    if p > 1000 and code not in codes:
                        codes[code] = (s.get("stockName") or code).strip()
                if len(stocks) < 100 or page * 100 >= per_market:
                    break
                page += 1
            except Exception as e:
                print(f"naver {market} p{page} error:", e)
                break

    return dict(list(codes.items())[:top_n])


def fetch_etf_universe(etf_n):
    etfs = {}
    if etf_n <= 0:
        return etfs
    try:
        url = "https://finance.naver.com/api/sise/etfItemList.nhn?etfType=0&targetColumn=market_sum&sortOrder=desc"
        js = requests.get(url, headers=HDR, timeout=10).json()
        items = js.get("result", {}).get("etfItemList") or []
        for it in items:
            code = (it.get("itemcode") or "").strip()
            if not re.fullmatch(r"\d{6}", code):
                continue
            try:
                p = int(it.get("nowVal") or 0)
            except (TypeError, ValueError):
                continue
            if p > 1000 and code not in etfs:
                name = (it.get("itemname") or code).strip()
                etfs[code] = f"[ETF] {name}"
                if len(etfs) >= etf_n:
                    break
    except Exception as e:
        print("naver etf error:", e)
    return etfs


def fetch_prices(universe):
    out = {}
    codes = list(universe.keys())
    for i in range(0, len(codes), 100):
        batch = codes[i : i + 100]
        try:
            url = f"https://polling.finance.naver.com/api/realtime?query=SERVICE_ITEM:{','.join(batch)}"
            js = requests.get(url, headers=HDR, timeout=10).json()
            areas = js.get("result", {}).get("areas") or []
            for area in areas:
                for d in area.get("datas") or []:
                    cd = (d.get("cd") or "").strip()
                    nv = d.get("nv")
                    if cd in universe and nv:
                        out[cd] = (universe[cd], int(nv))
        except Exception as e:
            print("realtime price error:", e)
    return out


def _fetch_one_hist(code):
    try:
        url = f"https://fchart.stock.naver.com/sise.nhn?symbol={code}&timeframe=day&count=130&requestType=0"
        txt = requests.get(url, headers=HDR, timeout=8).text
        highs, lows = [], []
        for row in re.findall(r'data="([^"]+)"', txt):
            parts = row.split("|")
            if len(parts) >= 5:
                h, l = int(parts[2]), int(parts[3])
                if h > 0 and l > 0:
                    highs.append(h)
                    lows.append(l)
        return code, highs, lows
    except Exception:
        return code, [], []


def seed_from_bars(st, code, name, highs, lows, p):
    st["hist_v"] = HIST_VER
    st.pop("hist_done", None)
    if st.get("s") != "IDLE" or not highs or not lows:
        return
    all_highs = list(highs) + [p]
    all_lows = list(lows) + [p]
    max_high = max(all_highs)
    idx_high = max(i for i, h in enumerate(all_highs) if h == max_high)
    min_after = min(all_lows[idx_high:])

    active_candidate = None
    for lv in reversed(L):
        lo_rn = lower_of(lv)
        if lo_rn is None:
            continue
        if max_high >= lv * (1 - CFG["arm_lo"] / 100) and min_after <= lv * (1 + CFG["arm_hi"] / 100):
            fire_upper = lo_rn * (1 + CFG["fire_hi"] / 100)
            if min_after <= fire_upper:
                pair = [lv, lo_rn]
                if pair not in st["fired"]:
                    st["fired"].append(pair)
            else:
                idx_up = L.index(lv)
                next_rn = L[idx_up + 1] if idx_up + 1 < len(L) else float("inf")
                if p < next_rn and active_candidate is None:
                    active_candidate = (lv, lo_rn)

    if active_candidate is not None:
        up_rn, lo_rn = active_candidate
        st.update(
            s="ARMED",
            up=up_rn,
            lo=lo_rn,
            armed_p=int(max_high),
            armed_t=time.time(),
            name=name,
        )
        print(f"HIST-ARM {code} ({name}) peak {max_high:,} -> {fmt_rn(up_rn)} / wait {fmt_rn(lo_rn)}")


def bootstrap_history(prices):
    targets = []
    for code, (name, p) in prices.items():
        if p <= 1000:
            continue
        st = STATE["states"].setdefault(code, {"s": "IDLE", "fired": []})
        if st.get("hist_v") != HIST_VER:
            targets.append(code)
            if len(targets) >= MAX_HIST_PER_RUN:
                break

    if not targets:
        return

    print(f"bootstrapping 6m history for {len(targets)} tickers...")
    with ThreadPoolExecutor(max_workers=12) as ex:
        for code, highs, lows in ex.map(_fetch_one_hist, targets):
            name, p = prices[code]
            st = STATE["states"].setdefault(code, {"s": "IDLE", "fired": []})
            seed_from_bars(st, code, name, highs, lows, p)


def push(title, body):
    requests.post(
        "https://ntfy.sh",
        json={
            "topic": CFG["ntfy_topic"],
            "title": title,
            "message": body,
            "priority": 4,
            "tags": ["chart_with_downwards_trend"],
        },
        timeout=8,
    )


def on_price(code, name, p):
    if p <= 1000:
        return
    st = STATE["states"].setdefault(code, {"s": "IDLE", "fired": []})
    if st["s"] == "IDLE":
        for rn in neighbors(p):
            if rn and lower_of(rn) and in_zone(p, rn, CFG["arm_lo"], CFG["arm_hi"]):
                st.update(
                    s="ARMED",
                    up=rn,
                    lo=lower_of(rn),
                    armed_p=p,
                    armed_t=time.time(),
                    name=name,
                )
                print(f"ARM  {code} {name} ({p:,}) -> {fmt_rn(rn)} / wait {fmt_rn(lower_of(rn))}")
                return
    elif st["s"] == "ARMED":
        i = L.index(st["up"])
        if i + 1 < len(L) and p >= L[i + 1]:
            st["s"] = "IDLE"
            return
        if in_zone(p, st["lo"], CFG["fire_lo"], CFG["fire_hi"]):
            prev_up, prev_lo, prev_armed_p = st["up"], st["lo"], st["armed_p"]
            pair = [prev_up, prev_lo]
            st["s"] = "IDLE"
            if pair not in st["fired"]:
                st["fired"].append(pair)
                STATE["alerts"].append(
                    {
                        "t": time.time(),
                        "code": code,
                        "name": name,
                        "p": p,
                        "up": prev_up,
                        "lo": prev_lo,
                        "armed_p": prev_armed_p,
                    }
                )
                STATE["alerts"] = STATE["alerts"][-500:]
                title = f"RN Zone · {name} {p:,}원"
                body = (
                    f"{code} · {name}\n"
                    f"{fmt_rn(prev_up)} 도달 후 → {fmt_rn(prev_lo)} 구간 최초 진입\n"
                    f"무장가 {prev_armed_p:,}원"
                )
                print("FIRE", title)
                push(title, body)

            # 목표 기준선(prev_lo)에 실제 도달·이탈했으면 다음 하위 구간도 연속 감시 등록
            next_lo = lower_of(prev_lo)
            if (
                next_lo is not None
                and p <= prev_lo * (1 + CFG["arm_hi"] / 100)
                and [prev_lo, next_lo] not in st["fired"]
            ):
                st.update(
                    s="ARMED",
                    up=prev_lo,
                    lo=next_lo,
                    armed_p=p,
                    armed_t=time.time(),
                    name=name,
                )
                print(f"CHAIN-ARM {code} {name} ({p:,}) -> {fmt_rn(prev_lo)} / wait {fmt_rn(next_lo)}")


if __name__ == "__main__":
    if os.environ.get("TEST_PUSH"):
        push("RN Zone KR 테스트", "한국 주식+ETF 클라우드 알림 연결 성공")
        raise SystemExit

    today = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")
    top_n = CFG.get("top_n", 500)
    top_etf_n = CFG.get("top_etf_n", 100)
    universe_sig = f"{today}:{top_n}:{top_etf_n}"

    if STATE.get("universe_day") != universe_sig or not STATE.get("universe"):
        stocks = fetch_stock_universe(top_n)
        etfs = fetch_etf_universe(top_etf_n)
        merged = {**stocks, **etfs}
        STATE["universe"] = merged
        STATE["universe_day"] = universe_sig
        print(f"universe stocks={len(stocks)} etfs={len(etfs)} total={len(merged)}")

    for c in CFG.get("extra_codes", []):
        sym = c.strip()
        if sym:
            STATE["universe"].setdefault(sym, sym)

    prices = fetch_prices(STATE["universe"])
    bootstrap_history(prices)
    for code, (name, p) in prices.items():
        on_price(code, name, p)

    print(
        f"checked {len(prices)} | armed {sum(1 for s in STATE['states'].values() if s['s'] == 'ARMED')}"
    )
    json.dump(STATE, open("state.json", "w", encoding="utf-8"), ensure_ascii=False)
