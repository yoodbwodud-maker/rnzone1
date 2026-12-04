"""
RN Zone 클라우드판 — GitHub Actions 에서 5분마다 실행 (PC 불필요)
설정: config.json  /  상태·알림기록: state.json (자동 커밋)
"""
import json, os, time, requests

HDR = {"User-Agent": "Mozilla/5.0"}
CFG = json.load(open("config.json", encoding="utf-8"))
STATE = json.load(open("state.json", encoding="utf-8")) if os.path.exists("state.json") else {"states": {}, "alerts": [], "universe": {}, "universe_day": ""}

def ladder(lo=1_000, hi=3_000_000):
    out, d = [], 1_000
    while d <= hi:
        out += [int(round(d*m)) for m in (1,1.5,2,3,5,7.5) if lo <= d*m <= hi]
        d *= 10
    return sorted(set(out))
L = ladder()

def neighbors(p):
    lo = up = None
    for lv in L:
        if lv <= p: lo = lv
        elif up is None: up = lv; break
    return lo, up

def lower_of(rn):
    i = L.index(rn); return L[i-1] if i > 0 else None

def in_zone(p, rn, lo, hi): return rn*(1-lo/100) <= p <= rn*(1+hi/100)

def fetch_universe(top_n):
    codes = {}
    for mk in ("KOSPI", "KOSDAQ"):
        got, page = 0, 1
        while got < top_n and page <= 50:
            js = requests.get(f"https://m.stock.naver.com/api/stocks/marketValue/{mk}?page={page}&pageSize=100", headers=HDR, timeout=10).json()
            rows = js.get("stocks", [])
            if not rows: break
            for s in rows:
                try: p = int(s["closePrice"].replace(",", ""))
                except (KeyError, ValueError): continue
                if p > 1_000 and s["itemCode"] not in codes:
                    codes[s["itemCode"]] = s["stockName"]; got += 1
                    if got >= top_n: break
            page += 1
    return codes

def fetch_prices(codes):
    out = {}
    for i in range(0, len(codes), 50):
        try: js = requests.get("https://polling.finance.naver.com/api/realtime/domestic/stock/" + ",".join(codes[i:i+50]), headers=HDR, timeout=8).json()
        except Exception: continue
        for d in js.get("datas", []):
            try: out[d["itemCode"]] = (d["stockName"], int(d["closePrice"].replace(",", "")))
            except (KeyError, ValueError): pass
    return out

def push(title, body):
    requests.post(f"https://ntfy.sh/{CFG['ntfy_topic']}", data=body.encode(), headers={"Title": title.encode(), "Priority": "high", "Tags": "chart_with_downwards_trend"}, timeout=8)

def on_price(code, name, p):
    if p <= 1_000: return
    st = STATE["states"].setdefault(code, {"s": "IDLE", "fired": []})
    if st["s"] == "IDLE":
        for rn in neighbors(p):
            if rn and lower_of(rn) and in_zone(p, rn, CFG["arm_lo"], CFG["arm_hi"]):
                st.update(s="ARMED", up=rn, lo=lower_of(rn), armed_p=p, armed_t=time.time(), name=name)
                print(f"ARM  {name} {p:,} -> {rn:,} / wait {lower_of(rn):,}"); return
    elif st["s"] == "ARMED":
        i = L.index(st["up"])
        if i+1 < len(L) and p >= L[i+1]:
            st["s"] = "IDLE"; return
        if in_zone(p, st["lo"], CFG["fire_lo"], CFG["fire_hi"]):
            pair = [st["up"], st["lo"]]; st["s"] = "IDLE"
            if pair in st["fired"]: return
            st["fired"].append(pair)
            STATE["alerts"].append({"t": time.time(), "code": code, "name": name, "p": p, "up": st["up"], "lo": st["lo"], "armed_p": st["armed_p"]})
            STATE["alerts"] = STATE["alerts"][-500:]
            title = f"RN Zone · {name} {p:,}원"
            body = f"{st['up']:,}원 도달 후 → {st['lo']:,}원 구간 최초 진입\n무장가 {st['armed_p']:,}원"
            print("FIRE", title); push(title, body)

if __name__ == "__main__":
    if os.environ.get("TEST_PUSH"):
        push("RN Zone 테스트", "클라우드 연결 성공"); raise SystemExit
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9*3600))
    if STATE["universe_day"] != today or not STATE["universe"]:
        STATE["universe"] = fetch_universe(CFG.get("top_n", 300)); STATE["universe_day"] = today
        for c in CFG.get("extra_codes", []): STATE["universe"].setdefault(c, c)
        print("universe", len(STATE["universe"]))
    prices = fetch_prices(list(STATE["universe"]))
    for code, (name, p) in prices.items(): on_price(code, name, p)
    print(f"checked {len(prices)} | armed {sum(1 for s in STATE['states'].values() if s['s']=='ARMED')}")
    json.dump(STATE, open("state.json", "w", encoding="utf-8"), ensure_ascii=False)
