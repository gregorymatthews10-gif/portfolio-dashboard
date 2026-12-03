"""
Live portfolio terminal (Streamlit).
Holdings/cost basis from holdings.json; prices, history & fundamentals fetched live
from yfinance on load, with graceful fallback so the page always renders.
Dark terminal styling.
"""
import json, datetime, math, time
import numpy as np
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

st.set_page_config(page_title="Portfolio Terminal", page_icon="chart_with_upwards_trend", layout="wide", initial_sidebar_state="collapsed")

BG="#0d1117"; PANEL="#131a24"; GRID="#1e2733"; TXT="#d6dde6"; MUT="#7d8896"
GREEN="#16c784"; RED="#ea3943"; BLUE="#4d9fff"; PURPLE="#a371f7"; GOLD="#e3b341"
st.markdown(f"""<style>
.stApp {{ background:{BG}; color:{TXT}; }}
section[data-testid="stSidebar"] {{ display:none; }}
.block-container {{ padding-top:3rem; max-width:1450px; }}
h1,h2,h3,h4 {{ color:{TXT}; font-family:'Segoe UI',sans-serif; }}
[data-testid="stMetricLabel"] {{ color:{MUT}; font-size:.7rem; letter-spacing:.09em; text-transform:uppercase; }}
[data-testid="stMetricValue"] {{ font-size:1.55rem; font-weight:700; color:#ffffff; }}
[data-testid="stDataFrame"] {{ background:{PANEL}; }}
.stTabs [data-baseweb="tab-list"] {{ gap:8px; margin-top:.4rem; border-bottom:1px solid {GRID}; padding-bottom:2px; }}
.stTabs [data-baseweb="tab"] {{ background:{PANEL}; color:{MUT}; border-radius:7px; padding:10px 20px; font-weight:600; font-size:.9rem; }}
.stTabs [aria-selected="true"] {{ background:{BLUE}1f; color:{BLUE}; box-shadow:inset 0 -2px 0 {BLUE}; }}
.mono {{ font-family:'JetBrains Mono','Consolas',monospace; }}
table.term {{ width:100%; border-collapse:collapse; font-family:'JetBrains Mono','Consolas',monospace; font-size:.82rem; }}
table.term th {{ text-align:right; color:{MUT}; font-weight:600; padding:7px 10px; border-bottom:1px solid {GRID}; text-transform:uppercase; font-size:.68rem; letter-spacing:.05em; }}
table.term th:nth-child(-n+2), table.term td:nth-child(-n+2) {{ text-align:left; }}
table.term td {{ text-align:right; padding:7px 10px; border-bottom:1px solid {GRID}; }}
table.term tr:hover td {{ background:{GRID}; }}
table.term.act th:nth-child(3), table.term.act td:nth-child(3) {{ text-align:left; }}
.tk {{ color:{BLUE}; font-weight:700; }}
.pos {{ color:{GREEN}; }} .neg {{ color:{RED}; }}
.pill {{ padding:2px 9px; border-radius:4px; font-size:.72rem; font-weight:700; letter-spacing:.03em; }}
hr {{ border-color:{GRID}; margin:.6rem 0; }}
</style>""", unsafe_allow_html=True)
PLOT=dict(paper_bgcolor=PANEL, plot_bgcolor=PANEL, font=dict(color=TXT), margin=dict(t=30,b=10,l=10,r=10))
DASH="-"

@st.cache_data(ttl=120)
def load_holdings(): return json.load(open("holdings.json"))
@st.cache_data(ttl=300)
def load_trades():
    try: return json.load(open("trades.json"))
    except Exception: return []
@st.cache_data(ttl=300)
def load_cashflows():
    try: return json.load(open("cashflows.json"))
    except Exception: return {}
@st.cache_data(ttl=600)
def fetch_history(tickers):
    try:
        import yfinance as yf
        h=yf.download(tickers+["SPY","IWM"], period="1y", progress=False, auto_adjust=True, session=_yf_session())["Close"]
        if isinstance(h,pd.Series): h=h.to_frame(tickers[0])
        return h.dropna(how="all")
    except Exception: return pd.DataFrame()
@st.cache_data(ttl=600)
def fetch_volume(tickers):
    try:
        import yfinance as yf
        v=yf.download(tickers, period="6mo", progress=False, auto_adjust=True, session=_yf_session())["Volume"]
        if isinstance(v,pd.Series): v=v.to_frame(tickers[0])
        return v.dropna(how="all")
    except Exception: return pd.DataFrame()
def _yf_session():
    """Browser-impersonating session to dodge Yahoo rate-limiting on shared hosts."""
    try:
        from curl_cffi import requests as cffi
        return cffi.Session(impersonate="chrome")
    except Exception:
        return None

@st.cache_data(ttl=21600)
def fetch_info(tickers):
    out={}
    try:
        import yfinance as yf
        sess=_yf_session()
        for t in tickers:
            data={}
            for attempt in range(2):
                try:
                    tk=yf.Ticker(t, session=sess) if sess else yf.Ticker(t)
                    info=tk.get_info() if hasattr(tk,"get_info") else tk.info
                    if info and len(info)>5:
                        data=dict(info); break
                except Exception:
                    pass
                time.sleep(0.3)
            # fall back / supplement with fast_info (price, market cap)
            try:
                tk=yf.Ticker(t, session=sess) if sess else yf.Ticker(t)
                fi=getattr(tk,"fast_info",None)
                if fi:
                    for k,src_k in [("marketCap","market_cap"),("trailingPE","pe_ratio")]:
                        try:
                            v=fi.get(src_k) if hasattr(fi,"get") else getattr(fi,src_k,None)
                            if v and not data.get(k): data[k]=v
                        except Exception: pass
            except Exception: pass
            out[t]=data
    except Exception: pass
    return out

@st.cache_data(ttl=21600)
def fetch_finnhub(tickers, key):
    """Reliable fundamentals via Finnhub (works on shared hosts where Yahoo .info is blocked)."""
    import requests
    out={}
    for t in tickers:
        try:
            r=requests.get("https://finnhub.io/api/v1/stock/metric",
                           params={"symbol":t,"metric":"all","token":key}, timeout=12)
            met=(r.json() or {}).get("metric",{}) or {}
        except Exception:
            met={}
        def f(k):
            v=met.get(k); return v if isinstance(v,(int,float)) else None
        m={}
        mc=f("marketCapitalization"); m["marketCap"]=mc*1e6 if mc else None
        m["trailingPE"]=f("peTTM") or f("peBasicExclExtraTTM")
        m["forwardPE"]=f("forwardPE") or f("peNormalizedAnnual")
        m["priceToSalesTrailing12Months"]=f("psTTM")
        m["priceToBook"]=f("pbAnnual") or f("pbQuarterly")
        m["enterpriseToEbitda"]=f("currentEv/ebitdaTTM") or f("currentEv/ebitdaAnnual")
        for s,dkey in [("grossMarginTTM","grossMargins"),("operatingMarginTTM","operatingMargins"),
                       ("netProfitMarginTTM","profitMargins"),("roeTTM","returnOnEquity"),
                       ("roaTTM","returnOnAssets")]:
            v=f(s); m[dkey]=v/100 if v is not None else None
        rg=f("revenueGrowthTTMYoy"); m["revenueGrowth"]=rg/100 if rg is not None else None
        m["dividendRate"]=f("dividendPerShareAnnual")
        m["dividendYield"]=f("dividendYieldIndicatedAnnual")
        out[t]={k:v for k,v in m.items() if v is not None}
    return out

@st.cache_data(ttl=1800)
def fetch_news(tickers):
    items=[]
    try:
        import yfinance as yf
        for t in tickers:
            try: raw=yf.Ticker(t).news or []
            except Exception: raw=[]
            for n in raw[:5]:
                c=n.get("content") if isinstance(n.get("content"),dict) else n
                title=n.get("title") or c.get("title")
                pub=n.get("publisher") or (c.get("provider") or {}).get("displayName") or ""
                link=n.get("link") or (c.get("canonicalUrl") or {}).get("url") or (c.get("clickThroughUrl") or {}).get("url") or ""
                ts=n.get("providerPublishTime")
                when=None
                if isinstance(ts,(int,float)): when=datetime.datetime.utcfromtimestamp(ts)
                elif c.get("pubDate"):
                    try: when=datetime.datetime.fromisoformat(c["pubDate"].replace("Z","+00:00")).replace(tzinfo=None)
                    except Exception: when=None
                if title: items.append((t,title,pub,when,link))
    except Exception: pass
    return items

def gi(d,k):
    v=d.get(k) if d else None
    return v if isinstance(v,(int,float)) and not (isinstance(v,float) and np.isnan(v)) else None
def money(v,dec=0): return f"${v:,.{dec}f}" if isinstance(v,(int,float)) else DASH
def pctf(v,dec=1,signed=True):
    if not isinstance(v,(int,float)): return DASH
    return f"{v:+.{dec}%}" if signed else f"{v:.{dec}%}"
def numf(v,dec=2,suff=""): return f"{v:,.{dec}f}{suff}" if isinstance(v,(int,float)) else DASH
def bn(v):
    if not isinstance(v,(int,float)): return DASH
    return f"${v/1e9:.1f}B" if abs(v)>=1e9 else f"${v/1e6:.0f}M"
def cls(v): return "pos" if (isinstance(v,(int,float)) and v>=0) else "neg"

d=load_holdings(); hold=d["holdings"]; tickers=[h["ticker"] for h in hold]
hist=fetch_history(tickers); info=fetch_info(tickers); live_ok=not hist.empty
try:
    FINN_KEY=st.secrets.get("FINNHUB_KEY","")
except Exception:
    FINN_KEY=""
if not FINN_KEY:
    FINN_KEY="d8felvhr01qn4439jj8gd8felvhr01qn4439jj90"  # fallback so fundamentals work without Secrets setup
if FINN_KEY:
    try:
        for _t,_m in fetch_finnhub(tickers, FINN_KEY).items():
            info.setdefault(_t,{}).update(_m)
    except Exception: pass

@st.cache_data(ttl=60)
def fetch_live(tickers):
    """Intraday last prices (1-min bars) so NAV tracks the market during the session."""
    try:
        import yfinance as yf
        q=yf.download(tickers, period="1d", interval="1m", progress=False, auto_adjust=True, session=_yf_session())["Close"]
        if isinstance(q,pd.Series): q=q.to_frame(tickers[0])
        q=q.dropna(how="all").ffill()
        if not len(q): return {}
        return {t:float(q[t].iloc[-1]) for t in q.columns if q[t].dropna().size and not np.isnan(q[t].iloc[-1])}
    except Exception: return {}

live=fetch_live(tickers)
as_of=str(d.get("as_of",""))
hist_date=str(hist.index[-1].date()) if len(hist) else ""
_today=datetime.date.today()
def last_price(tk,fb):
    # priority: intraday quote -> daily close (only if at least as fresh as holdings.json) -> Schwab price from holdings.json
    if tk in live: return live[tk]
    if tk in hist.columns and hist[tk].dropna().size and hist_date>=as_of: return float(hist[tk].dropna().iloc[-1])
    return fb
def prev_price(tk,fb):
    # prior session close: if the daily history already has today's bar, step back one
    s=hist[tk].dropna() if tk in hist.columns else pd.Series(dtype=float)
    if not len(s): return fb
    if s.index[-1].date()>=_today and len(s)>=2: return float(s.iloc[-2])
    return float(s.iloc[-1])

rows=[]
for h in hold:
    tk=h["ticker"]; sh=h["shares"]; avg=h["avg_cost"]
    price=last_price(tk,h["last_price"]); prev=prev_price(tk,h["last_price"])
    rows.append(dict(Ticker=tk,Company=h["company"],Sector=h["sector"],Country=h["country"],
        beta_ref=h["beta"],Shares=sh,Avg_Cost=avg,Price=price,Prev=prev,
        Day=(price/prev-1) if prev else 0,Cost=avg*sh,MV=price*sh,PnL=(price-avg)*sh,
        PnL_pct=((price-avg)*sh/abs(avg*sh) if avg*sh else 0),Status=h.get("status",""),
        Thesis=h.get("thesis",""),Kill=h.get("kill","")))
df=pd.DataFrame(rows)
invested=df["MV"].sum(); cash=d["cash"]; nav=invested+cash
total_pnl=df["PnL"].sum(); total_ret=nav/d["starting_capital"]-1
df["Weight"]=df["MV"]/invested
day_pnl=(df["MV"]-df["Shares"]*df["Prev"]).sum()
total_inc=sum((gi(info.get(r.Ticker),"dividendRate") or 0)*r.Shares for r in df.itertuples() if r.Shares>0)

def port_returns():
    cols=[t for t in tickers if t in hist.columns]
    if not cols: return pd.Series(dtype=float)
    rets=hist[cols].pct_change().dropna()
    w=df.set_index("Ticker").loc[cols,"MV"]; w=w/w.sum()
    return (rets*w.values).sum(axis=1)
pr=port_returns()
ann_ret=pr.mean()*252 if len(pr) else None
ann_vol=pr.std()*np.sqrt(252) if len(pr) else None
sharpe=(ann_ret/ann_vol) if (ann_ret is not None and ann_vol) else None
downside=pr[pr<0]
sortino=(ann_ret/(downside.std()*np.sqrt(252))) if (ann_ret is not None and len(downside) and downside.std()) else None
def max_dd(s):
    if not len(s): return None
    cur=(1+s).cumprod(); return float((cur/cur.cummax()-1).min())
mdd=max_dd(pr)
def beta_vs(b):
    if b in hist.columns and len(pr):
        x=hist[b].pct_change().reindex(pr.index).dropna(); a=pr.reindex(x.index)
        if len(x)>2 and x.var(): return float(np.cov(a,x)[0,1]/x.var())
    return None
beta_spy=beta_vs("SPY"); beta_iwm=beta_vs("IWM")
var95=-np.percentile(pr,5) if len(pr) else None
var99=-np.percentile(pr,1) if len(pr) else None
cvar95=-pr[pr<=np.percentile(pr,5)].mean() if len(pr) else None
win_rate=(pr>0).mean() if len(pr) else None


# ---------------- liquidity (computed from Yahoo daily volume; no .info dependency) ----------------
@st.cache_data(ttl=600)
def fetch_ohlcv(tickers):
    try:
        import yfinance as yf
        raw=yf.download(tickers, period="1y", progress=False, auto_adjust=True, session=_yf_session())
        out={}
        for f in ["Open","Close","High","Low","Volume"]:
            x=raw[f]
            if isinstance(x,pd.Series): x=x.to_frame(tickers[0])
            out[f]=x.dropna(how="all")
        return out
    except Exception: return {}

@st.cache_data(ttl=600)
def fetch_market():
    """Closes for QQQ, RSP (equal-weight S&P), VIX and 3-month VIX."""
    try:
        import yfinance as yf
        m=yf.download(["QQQ","RSP","^VIX","^VIX3M"], period="1y", progress=False, auto_adjust=True, session=_yf_session())["Close"]
        return m.dropna(how="all")
    except Exception: return pd.DataFrame()

def liq_stats(t, ohlcv):
    """ADV, dollar ADV, volume trend, Amihud impact and Corwin-Schultz spread estimate for one ticker."""
    o=dict(adv20=None,dadv20=None,trend=None,amihud=None,spread=None)
    try:
        c=ohlcv["Close"][t].dropna(); v=ohlcv["Volume"][t].dropna()
        hi=ohlcv["High"][t].dropna(); lo=ohlcv["Low"][t].dropna()
    except Exception: return o
    if len(v)<5: return o
    dv=(c*v).dropna()
    o["adv20"]=float(v.tail(20).mean()); o["dadv20"]=float(dv.tail(20).mean())
    if len(v)>=60 and v.tail(60).mean(): o["trend"]=float(v.tail(20).mean()/v.tail(60).mean()-1)
    r=c.pct_change().abs(); a=(r/dv).replace([np.inf,-np.inf],np.nan).dropna().tail(20)
    if len(a): o["amihud"]=float(a.mean()*1e6)   # % price move per $1M traded
    try:  # Corwin-Schultz (2012) high-low spread estimator, 20d avg, negatives floored at 0
        b=(np.log(hi/lo)**2); b=b+b.shift(1)
        g=np.log(pd.concat([hi,hi.shift(1)],axis=1).max(axis=1)/pd.concat([lo,lo.shift(1)],axis=1).min(axis=1))**2
        k=3-2*np.sqrt(2); al=(np.sqrt(2*b)-np.sqrt(b))/k-np.sqrt(g/k)
        s=(2*(np.exp(al)-1)/(1+np.exp(al))).clip(lower=0).dropna().tail(20)
        if len(s): o["spread"]=float(s.mean())
    except Exception: pass
    return o

def exit_time(d):
    """Format days-to-exit; sub-day values shown as minutes of a 390-min session."""
    if d is None: return DASH
    if d<1: return f"{max(d*390,0.1):.1f} min" if d*390<10 else f"{d*390:.0f} min"
    return f"{d:.1f} d"

def liq_tier(dadv):
    if dadv is None: return ("N/A",MUT)
    if dadv>=500e6: return ("DEEP",GREEN)
    if dadv>=50e6: return ("HIGH",BLUE)
    if dadv>=5e6: return ("MEDIUM",GOLD)
    return ("THIN",RED)

# ---------------- vol / options helpers ----------------
def _ncdf(x): return 0.5*(1+math.erf(x/math.sqrt(2)))

def garch_vol(series, a=0.09, b=0.88):
    r=series.pct_change().dropna().values
    if len(r)<30: return None
    lr=float(np.var(r)); omega=lr*(1-a-b)
    s2=lr
    for x in r: s2=omega+a*x*x+b*s2
    fc=omega+a*r[-1]**2+b*s2
    return float(np.sqrt(max(fc,1e-12))*np.sqrt(252))

def hv20(series):
    r=series.pct_change().dropna()
    if len(r)<20: return None
    return float(r.tail(20).std()*np.sqrt(252))

def vol_regime(series):
    r=series.pct_change().dropna()
    if len(r)<40: return None
    roll=r.rolling(20).std().dropna()
    if not len(roll): return None
    pc=(roll.rank(pct=True)).iloc[-1]
    return "EXTREME" if pc>0.8 else "HIGH" if pc>0.6 else "NORMAL" if pc>0.4 else "LOW"

@st.cache_data(ttl=1800)
def fetch_options(tickers):
    """Nearest ~2wk expiry; pick call closest to 0.40 delta. Returns list of dicts."""
    out=[]
    try:
        import yfinance as yf
        today=datetime.date.today()
        for t in tickers:
            try:
                tk=yf.Ticker(t)
                spot=None
                h=tk.history(period="1d")
                if len(h): spot=float(h["Close"].iloc[-1])
                exps=tk.options or []
                if not exps or not spot: continue
                # choose expiry: DTE in [7,28] closest to 14
                cand=[]
                for e in exps:
                    try: dte=(datetime.date.fromisoformat(e)-today).days
                    except Exception: continue
                    if 5<=dte<=35: cand.append((abs(dte-14),e,dte))
                if not cand: continue
                _,exp,dte=sorted(cand)[0]
                calls=tk.option_chain(exp).calls
                if calls is None or not len(calls): continue
                T=max(dte,1)/365.0
                best=None
                for _,row in calls.iterrows():
                    K=float(row["strike"]); iv=float(row.get("impliedVolatility") or 0)
                    bid=float(row.get("bid") or 0); ask=float(row.get("ask") or 0)
                    mid=(bid+ask)/2 if (bid and ask) else float(row.get("lastPrice") or 0)
                    if iv<=0 or mid<=0 or K<=0: continue
                    d1=(math.log(spot/K)+0.5*iv*iv*T)/(iv*math.sqrt(T))
                    delta=_ncdf(d1)
                    diff=abs(delta-0.40)
                    if best is None or diff<best[0]:
                        d2=d1-iv*math.sqrt(T); pwin=_ncdf(d2)
                        spread=(ask-bid)/mid if (ask and bid and mid) else 1
                        vol=float(row.get("volume") or 0); oi=float(row.get("openInterest") or 0)
                        liq=("ILLIQUID" if (vol+oi)<50 else "WIDE" if spread>0.25 else "OK")
                        be=(K+mid)/spot-1
                        best=(diff,dict(Ticker=t,Expiry=exp,Strike=K,Mid=mid,DTE=dte,Delta=delta,
                                        BE=be,PWin=pwin,IV=iv,Liq=liq))
                if best:
                    out.append(best[1])
            except Exception: continue
    except Exception: pass
    return out

# ---------------- technicals engine (shared by Technicals, Playbook, Theses) ----------------
from plotly.subplots import make_subplots
ox=fetch_ohlcv(tickers)
mk=fetch_market()
def _ser(field,t):
    try: return ox[field][t].dropna()
    except Exception: return pd.Series(dtype=float)
def _close(t):
    s=_ser("Close",t)
    if len(s)<30 and t in hist.columns: s=hist[t].dropna()
    return s
def rsi_w(s,n=14):
    """RSI (Relative Strength Index), Wilder smoothing."""
    d_=s.diff(); up=d_.clip(lower=0).ewm(alpha=1/n,adjust=False).mean(); dn=(-d_.clip(upper=0)).ewm(alpha=1/n,adjust=False).mean()
    return 100-100/(1+up/dn.replace(0,np.nan))
iwm=hist["IWM"].dropna() if "IWM" in hist.columns else pd.Series(dtype=float)

def tech(t):
    s=_close(t); o=dict(t=t,ok=len(s)>=60)
    if not o["ok"]: return o
    px_=float(s.iloc[-1])
    ma={n:(float(s.rolling(n).mean().iloc[-1]) if len(s)>=n else None) for n in (5,10,20,21,50,150,200)}
    o["px"]=px_
    for n in (20,50,200): o[f"d{n}"]=(px_/ma[n]-1) if ma[n] else None
    # Stage analysis (Weinstein): 30-week (~150-day) average and its slope
    if len(s)>=170:
        m150=s.rolling(150).mean(); slope=float(m150.iloc[-1]/m150.iloc[-21]-1)
        above=px_>float(m150.iloc[-1])
        if above and slope>0.005: o["stage"]=2                      # advancing
        elif (not above) and slope<-0.005: o["stage"]=4             # declining
        elif above: o["stage"]=3 if px_>=float(s.tail(120).max())*0.9 else 1   # flat MA near highs = topping, else basing
        else: o["stage"]=3 if slope>0.005 else 1                    # losing a rising MA = topping, flat MA below = basing
    else: o["stage"]=None
    # Dip-buyer's checklist (Ryan): reclaim 5, 10, 21-day, then 5 > 10 > 21
    if ma[21]:
        chk=[px_>ma[5],px_>ma[10],px_>ma[21],(ma[5]>ma[10]>ma[21])]
        o["chk"]=sum(chk)
    else: o["chk"]=None
    # Golden / death cross (50 vs 200-day)
    if len(s)>=210:
        m50=s.rolling(50).mean(); m200=s.rolling(200).mean(); diff=(m50-m200).dropna()
        sgn=np.sign(diff); flips=sgn.ne(sgn.shift()).iloc[1:]
        last=flips[flips].index[-1] if flips.any() else None
        o["cross"]="GOLDEN" if diff.iloc[-1]>0 else "DEATH"
        o["cross_days"]=int((diff.index[-1]-last).days) if last is not None else None
        # Stretch: distance from 200-day as a z-score of its own 1y history
        dist=(s/m200-1).dropna()
        o["stretch_z"]=float((dist.iloc[-1]-dist.mean())/dist.std()) if len(dist)>20 and dist.std() else None
    else: o["cross"]=None; o["cross_days"]=None; o["stretch_z"]=None
    r=rsi_w(s); o["rsi"]=float(r.iloc[-1]) if not np.isnan(r.iloc[-1]) else None
    # Oversold vs sold out (Bob): oversold = price; sold out = price + time (low retested at least twice)
    lo30=float(s.tail(30).min()); near=s.tail(30)[s.tail(30)<=lo30*1.03]
    tests=0; lastd=None
    for dt_ in near.index:
        if lastd is None or (dt_-lastd).days>=5: tests+=1
        lastd=dt_
    o["oversold"]=o["rsi"] is not None and o["rsi"]<30
    o["soldout"]=o["oversold"] and tests>=2 or (o["rsi"] is not None and o["rsi"]<40 and tests>=3)
    o["roc63"]=float(s.iloc[-1]/s.iloc[-64]-1) if len(s)>64 else None
    o["roc126"]=float(s.iloc[-1]/s.iloc[-127]-1) if len(s)>127 else None
    macd=s.ewm(span=12,adjust=False).mean()-s.ewm(span=26,adjust=False).mean(); sig=macd.ewm(span=9,adjust=False).mean()
    h=macd-sig; o["macd_h"]=float(h.iloc[-1]); o["macd_turn"]=(h.iloc[-1]>0)!=(h.iloc[-4]>0) if len(h)>4 else False
    mid=s.rolling(20).mean(); sd=s.rolling(20).std()
    o["pctb"]=float((px_-(mid-2*sd).iloc[-1])/((4*sd).iloc[-1])) if sd.iloc[-1] else None
    bw=(4*sd/mid).dropna(); o["squeeze"]=bool(len(bw)>120 and bw.iloc[-1]<=bw.tail(126).quantile(0.1))
    # Relative strength vs IWM (iShares Russell 2000 ETF) - ratio chart, 3-month change
    if len(iwm):
        ratio=(s/iwm.reindex(s.index).ffill()).dropna()
        o["rs63"]=float(ratio.iloc[-1]/ratio.iloc[-64]-1) if len(ratio)>64 else None
        o["rs_up"]=bool(len(ratio)>50 and ratio.iloc[-1]>ratio.rolling(50).mean().iloc[-1])
    else: o["rs63"]=None; o["rs_up"]=None
    hi52=float(s.tail(252).max()); o["off_hi"]=px_/hi52-1
    o["sup"]=float(s.tail(20).min()); o["res"]=float(s.tail(20).max())
    o["at20lo"]=px_<=float(s.tail(20).min())*1.001
    o["day"]=float(s.iloc[-1]/s.iloc[-2]-1)
    # Volume: up/down volume (20d), capitulation, OBV (On-Balance Volume) slope
    v=_ser("Volume",t).reindex(s.index)
    o["udv"]=o["capit"]=o["obv_up"]=None
    if v.notna().sum()>=60:
        ch=s.diff(); upv=v.where(ch>0,0).tail(20).sum(); dnv=v.where(ch<0,0).tail(20).sum()
        o["udv"]=float(upv/dnv) if dnv else None
        v50=v.rolling(50).mean(); rets=s.pct_change()
        cap=((v>=2*v50)&(rets<=-0.03)).tail(10)
        o["capit"]=bool(cap.any())
        obv=(np.sign(ch).fillna(0)*v.fillna(0)).cumsum()
        o["obv_up"]=bool(obv.iloc[-1]>obv.iloc[-21])
    # Candles on the last session (needs open/high/low)
    op=_ser("Open",t); hi=_ser("High",t); lo=_ser("Low",t)
    o["candle"]=None
    if len(op) and len(hi) and len(lo) and op.index[-1]==s.index[-1]:
        O,H,Lw,C=float(op.iloc[-1]),float(hi.iloc[-1]),float(lo.iloc[-1]),px_
        rng_=H-Lw; body=abs(C-O)
        if rng_>0:
            lw=min(O,C)-Lw; uw=H-max(O,C); down5=len(s)>6 and C<float(s.iloc[-6])
            if body<=0.1*rng_: o["candle"]="DOJI"
            elif lw>=2*body and uw<=body and down5: o["candle"]="HAMMER"
            elif uw>=2*body and lw<=body and not down5: o["candle"]="SHOOTING STAR"
    # Setups straight from the study guide
    setups=[]
    if len(s)>=70:
        prior_lo=float(s.iloc[-70:-10].min())
        broke=s.tail(10)<prior_lo
        if broke.any() and px_>prior_lo: setups.append(("FALSE BREAKDOWN",GREEN,f"Broke {money(prior_lo,2)} support and reclaimed it; stop below {money(float(s.tail(10).min()),2)}."))
    if ma[200] and len(s)>=6:
        m200s=s.rolling(200).mean()
        big=((s.pct_change()>=0.04)&(s<m200s)).tail(5)
        if big.any(): setups.append(("BIG UP DAY BELOW 200",GOLD,"4%+ rally under the 200-day; these have weak follow-through. Don't chase the first rally."))
    if o["soldout"]: setups.append(("SOLD OUT",GREEN,"Oversold on price and time (low tested 2+ times). Bob: sold-out lows are the buyable ones."))
    elif o["oversold"]: setups.append(("OVERSOLD",BLUE,"RSI under 30. Bounce trade only; size small until the low is retested."))
    if o["rsi"] is not None and o["rsi"]>70: setups.append(("OVERBOUGHT",GOLD,"RSI over 70. Strong uptrends ignore it; weak ones fail here."))
    if o["stretch_z"] is not None and abs(o["stretch_z"])>=2:
        setups.append(("STRETCHED",RED if o["stretch_z"]>0 else BLUE,f"{o['stretch_z']:+.1f} sigma from its usual distance to the 200-day."))
    if o["capit"]: setups.append(("CAPITULATION VOL",PURPLE,"Down 3%+ on 2x normal volume in the last 2 weeks. Volume shows the fight was big, not who won."))
    if o["squeeze"]: setups.append(("BB SQUEEZE",BLUE,"Bollinger Band width in its bottom 10% of 6 months; a range break is coming."))
    if o["cross_days"] is not None and o["cross_days"]<=15: setups.append((f"NEW {o['cross']} CROSS",GREEN if o["cross"]=="GOLDEN" else RED,"50-day crossed the 200-day in the last 3 weeks. Crosses confirm, they lag."))
    if o["candle"]=="HAMMER": setups.append(("HAMMER",GREEN,"Long lower wick after a decline: sellers rejected. Needs confirmation."))
    if o["candle"]=="DOJI" and o["d20"] and o["d20"]>0: setups.append(("DOJI AFTER BOUNCE",GOLD,"Indecision after a rally; the bounce may be tiring."))
    o["setups"]=setups
    # ---- Composite rating: every technical on the sheet scored, summed, scaled to -100..+100 ----
    P=[]   # (group, signal, reading, points, max points)
    def add(g,nm,rd,pts,mx): P.append((g,nm,rd,pts,mx))
    stg=o["stage"]; add("Trend","Weinstein stage",f"Stage {stg}" if stg else DASH,{2:2,1:0,3:-1,4:-2}.get(stg,0),2)
    for n_ in (20,50,200):
        v=o.get(f"d{n_}")
        if v is not None: add("Trend",f"Price vs {n_}-day",pctf(v),1 if v>0 else -1,1)
    if o["cross"]: add("Trend","50/200 cross",o["cross"].title(),1 if o["cross"]=="GOLDEN" else -1,1)
    if o["chk"] is not None: add("Trend","Dip-buyer checklist",f"{o['chk']}/4",(o["chk"]-2)/2,1)
    r_=o["rsi"]
    if r_ is not None: add("Momentum","RSI 14",f"{r_:.0f}",1 if r_<30 else -1 if r_>70 else 0.5 if r_>=50 else -0.5,1)
    add("Momentum","Oversold vs sold out","sold out" if o["soldout"] else "oversold" if o["oversold"] else "neither",1 if o["soldout"] else 0,1)
    for k_,nm in (("roc63","ROC 3-month"),("roc126","ROC 6-month")):
        if o[k_] is not None: add("Momentum",nm,pctf(o[k_]),1 if o[k_]>0 else -1,1)
    add("Momentum","MACD histogram",("above zero" if o["macd_h"]>0 else "below zero")+(" (new)" if o["macd_turn"] else ""),1 if o["macd_h"]>0 else -1,1)
    if o["rs63"] is not None: add("Relative strength","RS vs IWM, 3-month",pctf(o["rs63"]),1 if o["rs63"]>0 else -1,1)
    if o["rs_up"] is not None: add("Relative strength","RS line vs its 50-day","above" if o["rs_up"] else "below",1 if o["rs_up"] else -1,1)
    if o["pctb"] is not None: add("Bands & stretch","Bollinger %B",f"{o['pctb']:.2f}",1 if o["pctb"]<0.05 else -1 if o["pctb"]>0.95 else 0,1)
    if o["stretch_z"] is not None: add("Bands & stretch","Stretch from 200-day",f"{o['stretch_z']:+.1f} sigma",1 if o["stretch_z"]<=-2 else -1 if o["stretch_z"]>=2 else 0,1)
    if o["udv"] is not None: add("Volume","Up/down volume, 20-day",f"{o['udv']:.2f}",1 if o["udv"]>1.2 else -1 if o["udv"]<0.8 else 0,1)
    if o["obv_up"] is not None: add("Volume","OBV trend, 1-month","rising" if o["obv_up"] else "falling",1 if o["obv_up"] else -1,1)
    if o["capit"] is not None: add("Volume","Capitulation volume","yes" if o["capit"] else "no",0.5 if o["capit"] else 0,0.5)
    cd=o["candle"]; add("Candles & setups","Last candle",cd.title() if cd else "none",
        1 if cd=="HAMMER" else -1 if cd=="SHOOTING STAR" else -0.5 if (cd=="DOJI" and (o["d20"] or 0)>0) else 0,1)
    names=[x[0] for x in setups]
    add("Candles & setups","False breakdown","yes" if "FALSE BREAKDOWN" in names else "no",1 if "FALSE BREAKDOWN" in names else 0,1)
    add("Candles & setups","Big up day below 200-day","yes" if "BIG UP DAY BELOW 200" in names else "no",-1 if "BIG UP DAY BELOW 200" in names else 0,1)
    mx=sum(p[4] for p in P) or 1; tot=sum(p[3] for p in P)
    o["pts"]=P; o["raw"]=tot; o["max"]=mx
    o["score"]=100*tot/mx
    o["rating"]="BUY" if o["score"]>=25 else "SELL" if o["score"]<=-25 else "HOLD"
    o["grp"]={}
    for g,_,_,p_,m_ in P:
        a_,b_=o["grp"].get(g,(0,0)); o["grp"][g]=(a_+p_,b_+m_)
    return o

T=[tech(t) for t in tickers]; TT=[x for x in T if x.get("ok")]

# ---------------- book rules, themes, catalysts ----------------
@st.cache_data(ttl=120)
def load_book():
    try: return json.load(open("book.json"))
    except Exception: return {}
BOOK=load_book(); RULES=BOOK.get("rules",{}); THEMES=BOOK.get("themes",{}); STOPS=BOOK.get("stops",{}) or {}
def theme_of(t):
    for k,v in THEMES.items():
        if t in v: return k
    return "Other"
df["Theme"]=df["Ticker"].map(theme_of)
df["W_nav"]=df["MV"]/nav if nav else 0
TECH={x["t"]:x for x in T}

@st.cache_data(ttl=43200)
def fetch_earnings(tickers, key):
    """Next earnings date per ticker: Finnhub calendar first, Yahoo calendar as fallback."""
    out={}; today=datetime.date.today(); to=today+datetime.timedelta(days=120)
    try:
        import requests
        for t in tickers:
            try:
                r=requests.get("https://finnhub.io/api/v1/calendar/earnings",
                               params={"from":today.isoformat(),"to":to.isoformat(),"symbol":t,"token":key},timeout=10)
                rows=(r.json() or {}).get("earningsCalendar") or []
                ds=sorted(x.get("date") for x in rows if x.get("date"))
                if ds: out[t]=ds[0]
            except Exception: pass
    except Exception: pass
    missing=[t for t in tickers if t not in out]
    if missing:
        try:
            import yfinance as yf
            for t in missing:
                try:
                    cal=yf.Ticker(t, session=_yf_session()).calendar
                    ed=(cal or {}).get("Earnings Date") if isinstance(cal,dict) else None
                    if ed:
                        d0=ed[0] if isinstance(ed,(list,tuple)) else ed
                        d0=d0 if isinstance(d0,datetime.date) else pd.Timestamp(d0).date()
                        if d0>=today: out[t]=d0.isoformat()
                except Exception: pass
        except Exception: pass
    return out
EARN=fetch_earnings(tickers, FINN_KEY) if FINN_KEY else {}

def pos_beta(t):
    """1-year realized beta vs SPY; falls back to the beta in holdings.json."""
    if t in hist.columns and "SPY" in hist.columns:
        r=hist[[t,"SPY"]].pct_change().dropna()
        if len(r)>60 and r["SPY"].var(): return float(np.cov(r[t],r["SPY"])[0,1]/r["SPY"].var())
    b=df.loc[df["Ticker"]==t,"beta_ref"]
    return float(b.iloc[0]) if len(b) and b.iloc[0]==b.iloc[0] else 1.0
df["Beta"]=[pos_beta(t) for t in df["Ticker"]]
gross_exp=df["MV"].abs().sum()/nav if nav else 0
net_exp=df["MV"].sum()/nav if nav else 0
beta_net=(df["MV"]*df["Beta"]).sum()/nav if nav else 0
top5=df["MV"].nlargest(5).sum()/nav if nav else 0
theme_w=df.groupby("Theme")["MV"].sum()/nav if nav else pd.Series(dtype=float)

@st.cache_data(ttl=1800)
def fetch_put_spread(under, l_otm, s_otm, target_dte=45):
    """Put spread quote on an ETF: live chain mid if available, else Black-Scholes from realized vol."""
    try:
        import yfinance as yf
        tk=yf.Ticker(under, session=_yf_session())
        h=tk.history(period="1y")["Close"].dropna()
        if not len(h): return None
        h.index=h.index.tz_localize(None) if getattr(h.index,"tz",None) is not None else h.index
        S=float(h.iloc[-1]); today=datetime.date.today()
        sig=float(h.pct_change().tail(20).std()*np.sqrt(252))*1.2
        out=dict(spot=S,hist=h,live=False)
        try:
            exps=tk.options or []
            cand=[(abs((datetime.date.fromisoformat(e)-today).days-target_dte),e) for e in exps if 20<=(datetime.date.fromisoformat(e)-today).days<=80]
            if cand:
                exp=sorted(cand)[0][1]; puts=tk.option_chain(exp).puts
                def mid(K):
                    row=puts.iloc[(puts["strike"]-K).abs().argsort()[:1]].iloc[0]
                    b,a=float(row.get("bid") or 0),float(row.get("ask") or 0)
                    return float(row["strike"]),((b+a)/2 if (b and a) else float(row.get("lastPrice") or 0))
                K1,p1=mid(S*(1-l_otm)); K2,p2=mid(S*(1-s_otm))
                if K1>K2 and p1>p2>0:
                    out.update(K1=K1,K2=K2,debit=p1-p2,exp=exp,dte=(datetime.date.fromisoformat(exp)-today).days,live=True)
                    return out
        except Exception: pass
        T_=target_dte/365
        def bsp(K):
            d1=(math.log(S/K)+0.5*sig*sig*T_)/(sig*math.sqrt(T_)); d2=d1-sig*math.sqrt(T_)
            return K*_ncdf(-d2)-S*_ncdf(-d1)
        K1=round(S*(1-l_otm)); K2=round(S*(1-s_otm))
        if K1<=K2: K2=K1-1
        out.update(K1=float(K1),K2=float(K2),debit=bsp(K1)-bsp(K2),exp=(today+datetime.timedelta(days=target_dte)).isoformat(),dte=target_dte)
        return out
    except Exception: return None

# ---------------- header ribbon ----------------
st.markdown(f"<div class='mono' style='color:{MUT}'>"
            f"<span style='color:{GREEN if live_ok else GOLD}'>&#9679; {'LIVE' if live_ok else 'SNAPSHOT'}</span>"
            f" &nbsp;|&nbsp; SMID-cap book &nbsp;|&nbsp; benchmarks SPY + IWM</div>", unsafe_allow_html=True)
k=st.columns(6)
k[0].metric("Portfolio Value", money(nav))
k[1].metric("Daily P&L", money(day_pnl), pctf(day_pnl/nav if nav else 0))
k[2].metric("Total Return", pctf(total_ret))
k[3].metric("Beta-Adj Net Exposure", pctf(beta_net,0,False), f"gross {gross_exp:.0%} · cash {cash/nav:.0%}" if nav else None, delta_color="off")
k[4].metric("Sharpe", numf(sharpe) if sharpe is not None else DASH)
k[5].metric("Max Drawdown", pctf(mdd) if mdd is not None else DASH)
st.markdown("<hr>", unsafe_allow_html=True)

tabs=st.tabs(["Overview","Playbook","Risk","Liquidity","Technicals","Volatility","Options","News","Income","Valuation","Profitability","Theses","Activity"])

def term_table(headers, rows_html, extra_cls=""):
    h="".join(f"<th>{x}</th>" for x in headers)
    return f"<table class='term {extra_cls}'><thead><tr>{h}</tr></thead><tbody>{''.join(rows_html)}</tbody></table>"

with tabs[0]:
    if len(pr):
        st.subheader("Growth of $100 - portfolio vs SPY vs IWM")
        cols=[t for t in tickers if t in hist.columns]
        w=df.set_index("Ticker").loc[cols,"MV"]; w=w/w.sum()
        prc=(hist[cols].pct_change().fillna(0)*w.values).sum(axis=1)
        idx=pd.DataFrame({"Portfolio":(1+prc).cumprod()*100})
        for b in ["SPY","IWM"]:
            if b in hist.columns: idx[b]=(1+hist[b].pct_change().fillna(0)).cumprod().reindex(idx.index)*100
        fig=go.Figure()
        fig.add_trace(go.Scatter(x=idx.index,y=idx["Portfolio"],name="Portfolio",
            line=dict(color=BLUE,width=2.4),fill="tozeroy",fillcolor="rgba(77,159,255,0.12)"))
        for b,c in [("SPY",GOLD),("IWM",PURPLE)]:
            if b in idx.columns:
                fig.add_trace(go.Scatter(x=idx.index,y=idx[b],name=b,line=dict(color=c,width=1.2,dash="dot")))
        ymin=float(idx.min().min()); fig.update_yaxes(range=[max(0,ymin-5),float(idx.max().max())+5])
        fig.update_layout(**PLOT,height=340,xaxis=dict(gridcolor=GRID),yaxis=dict(gridcolor=GRID),legend=dict(orientation="h"))
        st.plotly_chart(fig, width='stretch')
    if len(pr) and "IWM" in hist.columns:
                st.subheader("Alpha vs Russell 2000 (IWM)")
                bench=hist["IWM"].pct_change().reindex(pr.index).dropna()
                pa=pr.reindex(bench.index)
                cum_p=float((1+pa).prod()-1); cum_b=float((1+bench).prod()-1)
                excess=cum_p-cum_b
                b_ann=bench.mean()*252
                jensen=(ann_ret-(beta_iwm*b_ann)) if (ann_ret is not None and beta_iwm is not None) else None
                te=float((pa-bench).std()*np.sqrt(252)) if len(pa)>2 else None
                ir=((ann_ret-b_ann)/te) if (ann_ret is not None and te) else None
                m=st.columns(4)
                m[0].metric("Cumulative Excess (1Y)", pctf(excess))
                m[1].metric("Jensen's Alpha (ann.)", pctf(jensen) if jensen is not None else DASH)
                m[2].metric("Tracking Error (ann.)", pctf(te) if te is not None else DASH)
                m[3].metric("Information Ratio", numf(ir) if ir is not None else DASH)
                rel=((1+pa).cumprod()/(1+bench).cumprod()-1)*100
                figa=go.Figure()
                figa.add_trace(go.Scatter(x=rel.index,y=rel.values,name="Excess vs IWM",
                                                      line=dict(color=GREEN if excess>=0 else RED,width=2),fill="tozeroy",
                                                      fillcolor="rgba(22,199,132,0.10)" if excess>=0 else "rgba(234,57,67,0.10)"))
                figa.add_hline(y=0,line=dict(color=MUT,width=1,dash="dot"))
                figa.update_layout(**PLOT,height=220,xaxis=dict(gridcolor=GRID),yaxis=dict(gridcolor=GRID,ticksuffix="%"))
                st.plotly_chart(figa, width='stretch')
    rz_tr=load_trades()
    if len(rz_tr):
        st.subheader("Realized Performance (TWR) vs Russell 2000")
        @st.cache_data(ttl=3600)
        def _twr_series(n_trades):
            try:
                import yfinance as yf
                tr=pd.DataFrame(load_trades())
                tr=tr[tr["label"].isin(["Buy","Addition","Trim","Sell","Short","Cover"])].copy()
                tr["date"]=pd.to_datetime(tr["date"],format="%m/%d/%Y")
                tr["signed"]=np.where(tr["label"].isin(["Buy","Addition","Cover"]),tr["shares"],-tr["shares"])
                tks=sorted(tr["ticker"].unique().tolist())
                start=(tr["date"].min()-pd.Timedelta(days=5)).strftime("%Y-%m-%d")
                px_=yf.download(tks+["IWM"],start=start,progress=False,auto_adjust=True,session=_yf_session())["Close"]
                if isinstance(px_,pd.Series): px_=px_.to_frame(tks[0])
                px_=px_.dropna(how="all").ffill()
                sh=tr.pivot_table(index="date",columns="ticker",values="signed",aggfunc="sum").reindex(px_.index).fillna(0).cumsum()
                cols=[c for c in sh.columns if c in px_.columns]
                mv=(sh[cols]*px_[cols].fillna(0)).sum(axis=1)
                fl=tr.groupby("date")["amount"].sum().reindex(px_.index).fillna(0)*-1
                base=(mv.shift(1).fillna(0)+fl)
                r=((mv-mv.shift(1).fillna(0)-fl)/base.where(base.abs()>1.0)).fillna(0)
                r=r.replace([np.inf,-np.inf],0).clip(-0.6,0.6)
                r=r[mv.shift(1).fillna(0)+fl.cumsum().clip(lower=0)>0]
                bw=px_["IWM"].pct_change().reindex(r.index).fillna(0) if "IWM" in px_.columns else None
                return r,bw
            except Exception: return None,None
        rzd,bwr=_twr_series(len(rz_tr))
        if rzd is not None and len(rzd)>20 and bwr is not None:
            rz_cum=float((1+rzd).prod()-1); bw_cum=float((1+bwr).prod()-1)
            yrs=max(len(rzd)/252,1e-9)
            rz_ann=(1+rz_cum)**(1/yrs)-1; bw_ann=(1+bw_cum)**(1/yrs)-1
            rz_beta=float(np.cov(rzd,bwr)[0,1]/bwr.var()) if bwr.var() else None
            rz_alpha=(rz_ann-rz_beta*bw_ann) if rz_beta is not None else None
            n=st.columns(4)
            n[0].metric("TWR Since Inception", pctf(rz_cum))
            n[1].metric("TWR (ann.)", pctf(rz_ann))
            n[2].metric("IWM Same Period (ann.)", pctf(bw_ann))
            n[3].metric("Realized Alpha (ann.)", pctf(rz_alpha) if rz_alpha is not None else DASH)
            st.caption("Time-weighted return reconstructed from actual trade history (trades.json) - entries, exits and sizing included. Excludes dividends/reinvested shares and cash drag. This is the citable number; the section above reflects the current book backfilled 1Y.")
            gr=pd.DataFrame({"Portfolio (TWR)":(1+rzd).cumprod()*100,"IWM":(1+bwr).cumprod()*100})
            figr=go.Figure()
            figr.add_trace(go.Scatter(x=gr.index,y=gr["Portfolio (TWR)"],name="Portfolio (TWR)",line=dict(color=BLUE,width=2.2)))
            figr.add_trace(go.Scatter(x=gr.index,y=gr["IWM"],name="IWM",line=dict(color=PURPLE,width=1.2,dash="dot")))
            figr.update_layout(**PLOT,height=260,xaxis=dict(gridcolor=GRID),yaxis=dict(gridcolor=GRID),legend=dict(orientation="h"))
            st.plotly_chart(figr, width='stretch')
        else:
            st.caption("Realized TWR unavailable - price history could not be fetched for the full trade tape.")
    a,b=st.columns(2)
    with a:
        st.subheader("Sector exposure")
        sec=df.groupby("Sector")["MV"].sum().reset_index()
        f1=px.pie(sec,values="MV",names="Sector",hole=.55,color_discrete_sequence=px.colors.qualitative.Set2)
        f1.update_layout(**PLOT,height=300,legend=dict(font=dict(size=10))); f1.update_traces(textinfo="percent")
        st.plotly_chart(f1, width='stretch')
    with b:
        st.subheader("Geographic exposure")
        geo=df.groupby("Country")["MV"].sum().reset_index()
        f2=px.pie(geo,values="MV",names="Country",hole=.55,color_discrete_sequence=px.colors.qualitative.Pastel)
        f2.update_layout(**PLOT,height=300,legend=dict(font=dict(size=10))); f2.update_traces(textinfo="percent")
        st.plotly_chart(f2, width='stretch')
    st.subheader("Positions")
    show=df.sort_values("MV",ascending=False)
    rhtml=[]
    for _,r in show.iterrows():
        rhtml.append(
            f"<tr><td class='tk'>{r['Ticker']}</td><td>{r['Company']}</td>"
            f"<td>{r['Shares']:,.0f}</td><td>{money(r['Price'],2)}</td>"
            f"<td>{money(r['MV'])}</td>"
            f"<td class='{cls(r['PnL'])}'>{'+' if r['PnL']>=0 else ''}{money(r['PnL'])}</td>"
            f"<td class='{cls(r['PnL_pct'])}'>{pctf(r['PnL_pct'])}</td>"
            f"<td>{pctf(r['Weight'],1,False)}</td>"
            f"<td class='{cls(r['Day'])}'>{pctf(r['Day'],2)}</td></tr>")
    st.markdown(term_table(["Ticker","Company","Shares","Price","Mkt Val","P&L","P&L %","Weight","Day"],rhtml),
                unsafe_allow_html=True)
    def rsi(tk,n=14):
        if tk not in hist.columns: return None
        s=hist[tk].dropna()
        if len(s)<n+1: return None
        delta=s.diff(); up=delta.clip(lower=0).rolling(n).mean(); dn=(-delta.clip(upper=0)).rolling(n).mean()
        rs=up/dn.replace(0,np.nan)
        return float(100-100/(1+rs.iloc[-1])) if not np.isnan(rs.iloc[-1]) else None
    rsis={t:rsi(t) for t in tickers}
    bull=sum(1 for v in rsis.values() if v and v>55); bear=sum(1 for v in rsis.values() if v and v<45)
    neut=sum(1 for v in rsis.values() if v is not None)-bull-bear
    st.markdown(f"<div class='mono' style='color:{MUT};margin-top:8px'>"
                f"<span class='pos'>&#9650; BULLISH: {bull}</span> &nbsp; NEUTRAL: {neut} &nbsp; "
                f"<span class='neg'>&#9660; BEARISH: {bear}</span> &nbsp;(RSI-based)</div>", unsafe_allow_html=True)

with tabs[1]:
    # ================= PLAYBOOK: the rules from "What the Selloff Taught Me About My Book" =================
    def chip(txt,col): return f"<span class='pill' style='background:{col}22;color:{col}'>{txt}</span>"
    STC={"PASS":GREEN,"WATCH":GOLD,"FLAG":RED,"BREACH":RED,"INFO":BLUE}
    st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                f"<b>EXPOSURE FIRST</b> &nbsp;<span style='color:{MUT}'>gross, net and beta-adjusted, before P&amp;L</span></div>", unsafe_allow_html=True)
    ai_w=float(theme_w.get("AI infrastructure",0))
    k=st.columns(6)
    k[0].metric("Gross exposure", pctf(gross_exp,0,False))
    k[1].metric("Net exposure", pctf(net_exp,0,False), "long only, no hedge", delta_color="off")
    k[2].metric("Beta-adjusted net", pctf(beta_net,0,False), "vs S&P 500, 1y realized", delta_color="off")
    k[3].metric("Cash", pctf(cash/nav,1,False) if nav else DASH, money(cash), delta_color="off")
    k[4].metric("Top 5 positions", pctf(top5,0,False))
    k[5].metric("AI theme", pctf(ai_w,0,False), f"cap {RULES.get('theme_cap',0.3):.0%}", delta_color="off")
    st.caption("Gross = (longs + shorts) / account value. Net = (longs - shorts) / account value. Beta-adjusted net = sum of each position x its 1-year beta to the S&P 500, "
               "/ account value: the share of a market move the book actually takes. A beta-adjusted net above 100% means a 10% market drop costs more than 10%.")

    # ---------- rule checks ----------
    st.markdown("<hr>", unsafe_allow_html=True)
    st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                f"<b>RULE CHECKS</b> &nbsp;<span style='color:{MUT}'>the five changes from the Nov 24 memo, checked live</span></div>", unsafe_allow_html=True)
    today=datetime.date.today(); win=int(RULES.get("earnings_window_days",21))
    sc_mcap=RULES.get("small_cap_max_mcap",2e9); sc_w=RULES.get("small_cap_max_weight_into_earnings",0.06)
    checks=[]
    # 1. size caps into earnings
    for r_ in df.itertuples():
        mc=gi(info.get(r_.Ticker),"marketCap")
        if mc and mc<sc_mcap and r_.W_nav>sc_w:
            ed=EARN.get(r_.Ticker); days=(datetime.date.fromisoformat(ed)-today).days if ed else None
            if days is not None and 0<=days<=win:
                checks.append(("Size caps",r_.Ticker,"FLAG",f"Small cap ({bn(mc)}) at {r_.W_nav:.1%} with earnings {ed} ({days}d). Rule: no small cap above {sc_w:.0%} into a print; trim {money(r_.MV-sc_w*nav)}."))
            else:
                checks.append(("Size caps",r_.Ticker,"WATCH",f"Small cap ({bn(mc)}) at {r_.W_nav:.1%}, above {sc_w:.0%}. Next print {ed or 'not found'}: trim to {sc_w:.0%} ({money(sc_w*nav)}) before it."))
    big=df[df["W_nav"]>RULES.get("single_name_soft_cap",0.10)]
    for r_ in big.itertuples(): checks.append(("Size caps",r_.Ticker,"WATCH",f"{r_.W_nav:.1%} of the book, above the {RULES.get('single_name_soft_cap',0.10):.0%} soft cap."))
    # 2. count bets, not tickers
    for th,w in theme_w.sort_values(ascending=False).items():
        if th=="Other": continue
        names=", ".join(df[df["Theme"]==th]["Ticker"])
        if w>RULES.get("theme_cap",0.3): checks.append(("Count bets, not tickers",th,"FLAG",f"{w:.0%} of the book in one theme ({names}); cap {RULES.get('theme_cap',0.3):.0%}. Trim {money((w-RULES.get('theme_cap',0.3))*nav)} or hedge it."))
        elif w>0.8*RULES.get("theme_cap",0.3): checks.append(("Count bets, not tickers",th,"WATCH",f"{w:.0%} of the book ({names}), near the {RULES.get('theme_cap',0.3):.0%} cap."))
    # 3. trim rule: written levels
    nost=[t for t in tickers if t not in STOPS]
    for t,lv in STOPS.items():
        x=TECH.get(t,{}); px_=x.get("px")
        if px_ and lv and px_<lv: checks.append(("Trim rule",t,"BREACH",f"Price {money(px_,2)} is below your written level {money(lv,2)}. The rule says cut."))
    if nost: checks.append(("Trim rule",f"{len(nost)} names","FLAG",f"No level written down for: {', '.join(nost)}. Suggested levels are in the table below; add yours to book.json > stops."))
    # 4. hedge that fits my size
    vx=float(mk["^VIX"].dropna().iloc[-1]) if (len(mk) and "^VIX" in mk.columns and mk["^VIX"].notna().any()) else None
    if ai_w>RULES.get("theme_cap",0.3): checks.append(("A hedge that fits my size","AI infrastructure","WATCH",f"AI cluster is {ai_w:.0%} of the book and unhedged. Sizing for a put spread is on the Options tab."))
    riskoff=(vx is not None and vx>=RULES.get("vix_grosses_down",30))
    if riskoff and cash/nav<RULES.get("min_cash_when_risk_off",0.1): checks.append(("Keep grosses down","Book","FLAG",f"VIX {vx:.0f} (fear zone) with cash at {cash/nav:.0%}. Raise cash to {RULES.get('min_cash_when_risk_off',0.1):.0%}."))
    else: checks.append(("Keep grosses down","Book","PASS",f"VIX {vx:.1f}, cash {cash/nav:.0%} of the book." if vx else f"Cash {cash/nav:.0%} of the book."))
    # 5. event risk
    for ev in BOOK.get("events",[]):
        if not ev.get("binary"): continue
        t=ev["ticker"]; mv_=float(df.loc[df["Ticker"]==t,"MV"].sum()); lf=ev.get("loss_if_fails",0.4)
        days=(datetime.date.fromisoformat(ev["date"])-today).days
        checks.append(("Event risk",t,"WATCH" if mv_*lf/nav>0.02 else "INFO",
                       f"{ev['event']} ({ev['date']}, {days}d). If it fails at -{lf:.0%}: {money(mv_*lf)} = {mv_*lf/nav:.1%} of the book (stock only; options extra). Decide the size you can live with first."))
    order={"BREACH":0,"FLAG":1,"WATCH":2,"INFO":3,"PASS":4}
    checks.sort(key=lambda c:order.get(c[2],9))
    k=st.columns(4)
    k[0].metric("Breaches", sum(1 for c in checks if c[2]=="BREACH")); k[1].metric("Flags", sum(1 for c in checks if c[2]=="FLAG"))
    k[2].metric("Watch", sum(1 for c in checks if c[2]=="WATCH")); k[3].metric("Pass", sum(1 for c in checks if c[2]=="PASS"))
    rh=[f"<tr><td style='text-align:left;color:{MUT}'>{a}</td><td class='tk'>{b}</td><td style='text-align:left'>{chip(c,STC.get(c,MUT))}</td><td style='text-align:left'>{d_}</td></tr>" for a,b,c,d_ in checks]
    st.markdown(term_table(["Rule","Name","Status","Detail"],rh,"act"), unsafe_allow_html=True)
    st.caption("Thresholds live in book.json > rules (small cap = market cap under $2B; theme cap, earnings window, VIX trigger). Edit that file to change them.")

    # ---------- themes ----------
    c1,c2=st.columns([3,2])
    with c1:
        st.subheader("Bets, not tickers")
        tw=theme_w.sort_values()
        fig=go.Figure(go.Bar(y=tw.index,x=tw.values*100,orientation="h",marker_color=[RED if v>RULES.get("theme_cap",0.3) else BLUE for v in tw.values],
                             text=[f"{v:.0%}" for v in tw.values],textposition="outside"))
        fig.add_vline(x=RULES.get("theme_cap",0.3)*100,line=dict(color=RED,dash="dot"),annotation_text="theme cap",annotation_font_color=RED)
        fig.update_layout(**PLOT,height=300,xaxis=dict(ticksuffix="%",gridcolor=GRID),yaxis=dict(gridcolor=GRID))
        st.plotly_chart(fig, width='stretch')
    with c2:
        st.subheader("Theme correlation")
        tr_=[]
        for th in theme_w.index:
            cols=[t for t in df[df["Theme"]==th]["Ticker"] if t in hist.columns]
            if cols:
                w=df.set_index("Ticker").loc[cols,"MV"]; w=w/w.sum()
                tr_.append(((hist[cols].pct_change().dropna()*w.values).sum(axis=1)).rename(th))
        if len(tr_)>=2:
            cm=pd.concat(tr_,axis=1).tail(63).corr()
            fig=px.imshow(cm,color_continuous_scale="RdBu_r",zmin=-1,zmax=1,aspect="auto",text_auto=".1f")
            fig.update_layout(**PLOT,height=300,coloraxis_showscale=False); st.plotly_chart(fig, width='stretch')
            st.caption("3-month correlation of theme baskets. Two themes near 1.0 are one bet.")

    # ---------- levels: trim rule ----------
    st.subheader("Levels written down in advance")
    rh=[]
    for r_ in df.sort_values("MV",ascending=False).itertuples():
        x=TECH.get(r_.Ticker,{}); px_=x.get("px",r_.Price)
        s_=_close(r_.Ticker)
        lo60=float(s_.tail(60).min()) if len(s_)>=60 else None
        m200=float(s_.rolling(200).mean().iloc[-1]) if len(s_)>=200 else None
        sug=lo60*0.98 if lo60 else None
        lv=STOPS.get(r_.Ticker)
        dist=(px_/lv-1) if lv else None
        stt=("BREACH" if (lv and px_<lv) else "SET" if lv else "MISSING")
        sc_=RED if stt=="BREACH" else GREEN if stt=="SET" else GOLD
        ed=EARN.get(r_.Ticker)
        rh.append(f"<tr><td class='tk'>{r_.Ticker}</td><td style='text-align:left;color:{MUT}'>{r_.Theme}</td><td>{pctf(r_.W_nav,1,False)}</td>"
                  f"<td>{money(px_,2)}</td><td>{money(lv,2) if lv else DASH}</td><td>{pctf(dist) if dist is not None else DASH}</td>"
                  f"<td style='text-align:left'>{chip(stt,sc_)}</td><td>{money(sug,2) if sug else DASH}</td><td>{money(m200,2) if m200 else DASH}</td>"
                  f"<td>{ed or DASH}</td></tr>")
    st.markdown(term_table(["Ticker","Theme","% Book","Price","My Level","Cushion","Status","Suggested (60D low -2%)","200-Day","Next Earnings"],rh,"act"), unsafe_allow_html=True)
    st.caption("'My Level' comes from book.json > stops, e.g. \"stops\": {\"GRPN\": 9.50}. A suggestion is only a starting point: the rule is that you write the level before the test, not after.")

    # ---------- catalysts ----------
    st.subheader("Catalyst calendar (next 60 days)")
    cal=[]
    for t,dd in EARN.items():
        try: d0=datetime.date.fromisoformat(dd)
        except Exception: continue
        if 0<=(d0-today).days<=60: cal.append((d0,t,"Earnings",False))
    for ev in BOOK.get("events",[]):
        try: d0=datetime.date.fromisoformat(ev["date"])
        except Exception: continue
        if 0<=(d0-today).days<=60: cal.append((d0,ev["ticker"],ev["event"],ev.get("binary",False)))
    cal.sort()
    if cal:
        rh=[]
        for d0,t,e_,b_ in cal:
            w_=float(df.loc[df["Ticker"]==t,"W_nav"].sum()) if t!="MACRO" else None
            rh.append(f"<tr><td>{d0:%a %b %d}</td><td class='tk'>{t}</td><td style='text-align:left'>{e_}{' '+chip('BINARY',RED) if b_ else ''}</td>"
                      f"<td>{(d0-today).days}d</td><td>{pctf(w_,1,False) if w_ else DASH}</td></tr>")
        st.markdown(term_table(["Date","Ticker","Event","In","% Book"],rh,"act"), unsafe_allow_html=True)
        st.caption("Earnings dates from Finnhub (Yahoo as fallback). Macro and binary events from book.json > events.")
    else: st.info("No catalysts found in the next 60 days.")

    # ---------- signal log: what the indicators said when I acted ----------
    st.markdown("<hr>", unsafe_allow_html=True)
    st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                f"<b>SIGNAL LOG</b> &nbsp;<span style='color:{MUT}'>what the indicators said, and what I did</span></div>", unsafe_allow_html=True)
    bh=[]
    for t in tickers:
        s_=_close(t)
        if len(s_)>=60: bh.append((s_>s_.rolling(50).mean()).where(s_.rolling(50).mean().notna()).rename(t))
    breadth=(pd.concat(bh,axis=1).mean(axis=1)*100) if bh else pd.Series(dtype=float)
    vixs=mk["^VIX"].dropna() if (len(mk) and "^VIX" in mk.columns) else pd.Series(dtype=float)
    spy_=hist["SPY"].dropna() if "SPY" in hist.columns else pd.Series(dtype=float)
    spy200=(spy_/spy_.rolling(200).mean()-1)*100 if len(spy_)>=200 else pd.Series(dtype=float)
    trd=pd.DataFrame(load_trades())
    if len(trd):
        trd["dt"]=pd.to_datetime(trd["date"],format="%m/%d/%Y",errors="coerce")
        trd=trd[trd["dt"]>=pd.Timestamp(today)-pd.Timedelta(days=183)]
    if len(vixs) or len(breadth):
        fig=make_subplots(specs=[[{"secondary_y":True}]])
        if len(breadth): fig.add_trace(go.Scatter(x=breadth.index[-126:],y=breadth.tail(126),name="% of my names above 50-day",line=dict(color=BLUE,width=1.8)),secondary_y=False)
        if len(vixs): fig.add_trace(go.Scatter(x=vixs.index[-126:],y=vixs.tail(126),name="VIX",line=dict(color=RED,width=1.4)),secondary_y=True)
        if len(trd) and len(breadth):
            for lab,col,sym in [("Buy",GREEN,"triangle-up"),("Addition",GREEN,"triangle-up"),("Trim",GOLD,"triangle-down"),("Sell",RED,"triangle-down")]:
                sub=trd[trd["label"]==lab]
                if len(sub):
                    yy=breadth.reindex(sub["dt"],method="ffill")
                    fig.add_trace(go.Scatter(x=sub["dt"],y=yy.values,mode="markers",name=lab,marker=dict(color=col,size=10,symbol=sym,line=dict(color=BG,width=1)),
                                             text=sub["ticker"],hovertemplate="%{text} "+lab+"<extra></extra>"),secondary_y=False)
        fig.add_hline(y=20,line=dict(color=GREEN,dash="dot",width=1),secondary_y=False)
        fig.update_layout(**PLOT,height=340,legend=dict(orientation="h",y=1.1))
        fig.update_yaxes(title_text="% above 50-day",range=[0,100],gridcolor=GRID,secondary_y=False); fig.update_yaxes(title_text="VIX",gridcolor=GRID,showgrid=False,secondary_y=True)
        st.plotly_chart(fig, width='stretch')
    if len(trd):
        rh=[]
        for r_ in trd.sort_values("dt",ascending=False).head(20).itertuples():
            def at(srs):
                if not len(srs): return None
                v_=srs[:r_.dt].dropna()
                return float(v_.iloc[-1]) if len(v_) else None
            v1,v2,v3=at(vixs),at(breadth),at(spy200)
            col={"Buy":GREEN,"Addition":GREEN,"Trim":GOLD,"Sell":RED,"Short":PURPLE,"Cover":BLUE}.get(r_.label,MUT)
            read=("fear" if (v1 or 0)>=30 else "complacent" if (v1 or 99)<21 else "elevated") if v1 else DASH
            rh.append(f"<tr><td>{r_.date}</td><td class='tk'>{r_.ticker}</td><td style='text-align:left'>{chip(r_.label,col)}</td><td>{money(r_.amount,0)}</td>"
                      f"<td>{numf(v1,1) if v1 else DASH} <span style='color:{MUT}'>{read}</span></td><td>{numf(v2,0,'%') if v2 is not None else DASH}</td>"
                      f"<td class='{cls(v3)}'>{numf(v3,1,'%') if v3 is not None else DASH}</td></tr>")
        st.markdown(term_table(["Date","Ticker","Action","Amount","VIX that day","My names > 50-day","S&P vs 200-day"],rh,"act"), unsafe_allow_html=True)
        st.caption("Each trade from the last six months next to the market read on that day: the hedge-log habit from the memo, filled in automatically from trades.json.")

with tabs[2]:
    m1,m2=st.columns([1,2])
    with m1:
        st.subheader("Risk metrics")
        rm=[("Annualized Return",pctf(ann_ret) if ann_ret is not None else DASH),
            ("Annualized Volatility",pctf(ann_vol,1,False) if ann_vol is not None else DASH),
            ("Sharpe Ratio",numf(sharpe) if sharpe is not None else DASH),
            ("Sortino Ratio",numf(sortino) if sortino is not None else DASH),
            ("Max Drawdown",pctf(mdd) if mdd is not None else DASH),
            ("Beta (SPY)",numf(beta_spy) if beta_spy is not None else DASH),
            ("Beta (IWM)",numf(beta_iwm) if beta_iwm is not None else DASH),
            ("VaR 95% (daily)",pctf(-var95,2) if var95 is not None else DASH),
            ("VaR 99% (daily)",pctf(-var99,2) if var99 is not None else DASH),
            ("CVaR 95% (daily)",pctf(-cvar95,2) if cvar95 is not None else DASH),
            ("Win Rate",pctf(win_rate,1,False) if win_rate is not None else DASH)]
        st.dataframe(pd.DataFrame(rm,columns=["Metric","Value"]), width='stretch', hide_index=True, height=420)
    with m2:
        st.subheader("Correlation matrix")
        cols=[t for t in tickers if t in hist.columns]
        if len(cols)>=2:
            corr=hist[cols].pct_change().dropna().corr()
            fig=px.imshow(corr,color_continuous_scale="RdBu_r",zmin=-1,zmax=1,aspect="auto")
            fig.update_layout(**PLOT,height=420); st.plotly_chart(fig, width='stretch')
        else: st.info("Correlation needs live price history (deploy to populate).")
    st.subheader("Monte Carlo - loss distribution (Student-t, 10k sims)")
    if len(pr)>20:
        mu=pr.mean(); sd=pr.std(); dfree=6; sims={}
        for label,hd in [("1-Day",1),("1-Week",5),("1-Month",21),("3-Month",63)]:
            draws=np.random.standard_t(dfree,size=(10000,hd))*sd*np.sqrt((dfree-2)/dfree)+mu
            cum=(1+draws).prod(axis=1)-1
            sims[label]=dict(a=np.percentile(cum,5),b=np.percentile(cum,1),c=cum[cum<=np.percentile(cum,5)].mean(),
                             d=np.median(cum),e=cum.min(),f=cum.max(),g=(cum<=-.2).mean())
        mc=pd.DataFrame([dict(Horizon=k,**{"VaR 95%":pctf(v["a"],2),"VaR 99%":pctf(v["b"],2),"CVaR 95%":pctf(v["c"],2),
            "Median":pctf(v["d"],2),"Worst":pctf(v["e"],1),"Best":pctf(v["f"],1),"P(>20% loss)":pctf(v["g"],1,False)}) for k,v in sims.items()])
        st.dataframe(mc, width='stretch', hide_index=True)
    else: st.info("Monte Carlo needs live price history (deploy to populate).")
    st.subheader("Historical stress scenarios (beta-scaled)")
    pb=(df["MV"]*df["beta_ref"].fillna(1.0)).sum()/invested if invested else 1.0
    scen=[("COVID Crash (Feb-Mar 2020)",-.339),("2022 Rate Shock",-.252),("GFC 2008-09",-.565),
          ("Dot-Com Bust (2000-02)",-.491),("Black Monday (1987)",-.204),("Aug 2024 Yen Carry",-.084)]
    sr=pd.DataFrame([dict(Scenario=s,**{"Market Move":pctf(mv,1),"Portfolio Impact":pctf(mv*pb,1),
        "Stressed NAV":money(nav*(1+mv*pb)),"P&L":money(nav*mv*pb)}) for s,mv in scen])
    st.caption(f"Portfolio beta (bottom-up) ~ {pb:.2f}. Long-only book, no short hedge.")
    st.dataframe(sr, width='stretch', hide_index=True)
    c1,c2=st.columns(2)
    with c1:
        st.subheader("Tail risk")
        if len(pr)>5:
            sk=float(((pr-pr.mean())**3).mean()/pr.std()**3); ku=float(((pr-pr.mean())**4).mean()/pr.std()**4-3)
            tr=[("Daily Vol",pctf(pr.std(),2,False)),("Annualized Vol",pctf(ann_vol,1,False)),("Skewness",numf(sk,3)),
                ("Excess Kurtosis",numf(ku,2)),("Worst Day",pctf(pr.min(),2)),("Best Day",pctf(pr.max(),2))]
            st.dataframe(pd.DataFrame(tr,columns=["Metric","Value"]), width='stretch', hide_index=True)
        else: st.info("Needs live history.")
    with c2:
        st.subheader("Liquidity - days to exit (20% ADV)")
        lr=[]
        for _,r in df.iterrows():
            adv=gi(info.get(r["Ticker"]),"averageVolume") or liq_stats(r["Ticker"],fetch_ohlcv(tickers)).get("adv20"); days=(abs(r["Shares"])/(0.2*adv)) if adv else None
            lr.append(dict(Ticker=r["Ticker"],**{"Avg Daily Vol":f"{adv:,.0f}" if adv else DASH,
                "Days to Exit":numf(days,1) if days is not None else DASH,"Weight":pctf(r["Weight"],1,False)}))
        st.dataframe(pd.DataFrame(lr), width='stretch', hide_index=True, height=300)

with tabs[3]:
    # ================= personal liquidity: cash, margin, cash flows =================
    cf=load_cashflows(); ev=cf.get("events",[]) if cf else []
    st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                f"<b>CASH &amp; LIQUIDITY</b> &nbsp;<span style='color:{MUT}'>account ...460 &middot; cash, margin &amp; cash flows</span></div>",
                unsafe_allow_html=True)
    debit=-cash if cash<0 else 0.0
    equity=invested+cash
    bp_est=max(invested+2*cash,0)            # Reg T: 2 x (equity - 50% of long MV)
    lev=invested/equity if equity else None
    def _cf_sum(typ, days=None):
        tot=0.0; cut=(_today-datetime.timedelta(days=days)) if days else None
        for e in ev:
            if e.get("type")!=typ: continue
            try: dt=datetime.datetime.strptime(e["date"],"%m/%d/%Y").date()
            except Exception: continue
            if cut and dt<cut: continue
            tot+=e.get("amount") or 0
        return tot
    k=st.columns(6)
    k[0].metric("Cash Balance" if cash>=0 else "Margin Debit", money(abs(cash),2),
                (pctf(cash/nav,1,False)+" of NAV") if nav else None, delta_color="off")
    k[1].metric("Available Cash", money(max(cash,0),2))
    k[2].metric("Est. Buying Power", money(bp_est), "Reg T est.", delta_color="off")
    k[3].metric("Gross Leverage", f"{lev:.2f}x" if lev else DASH)
    k[4].metric("Deposits (since " + (ev[-1]["date"] if ev else DASH) + ")", money(_cf_sum("Deposit")))
    k[5].metric("Margin Interest Paid", money(-_cf_sum("Interest"),2), (money(-_cf_sum("Interest",90),2)+" last 90d") if ev else None, delta_color="off")
    if cash<0:
        st.markdown(f"<div class='mono' style='color:{RED}'>&#9888; Account is on margin: {money(debit,2)} borrowed. "
                    f"Selling {money(debit,0)} of stock or depositing it clears the debit.</div>", unsafe_allow_html=True)

    if ev:
        # rebuild daily cash balance by walking the ledger back from the ending balance
        bal=float(cf.get("ending_cash",cash)); pts=[]
        evs=sorted(ev,key=lambda e:datetime.datetime.strptime(e["date"],"%m/%d/%Y"),reverse=True)
        cur_date=None
        for e in evs:
            dt=datetime.datetime.strptime(e["date"],"%m/%d/%Y")
            if dt!=cur_date: pts.append((dt,bal)); cur_date=dt
            bal-=e["amount"]
        if evs: pts.append((datetime.datetime.strptime(evs[-1]["date"],"%m/%d/%Y")-datetime.timedelta(days=1),bal))
        cs=pd.Series({d:v for d,v in pts}).sort_index()
        cs=cs.reindex(pd.date_range(cs.index.min(),max(cs.index.max(),pd.Timestamp(_today)),freq="D")).ffill()
        # today's balance uses holdings.json if it is newer than the ledger
        cs.iloc[-1]=cash if str(d.get("as_of",""))>=str(cf.get("as_of","")) else cs.iloc[-1]
        c1,c2=st.columns([3,2])
        with c1:
            st.subheader("Cash balance over time")
            fig=go.Figure()
            fig.add_trace(go.Scatter(x=cs.index,y=cs.clip(lower=0),fill="tozeroy",mode="lines",line=dict(color=GREEN,width=1.5),name="Cash"))
            fig.add_trace(go.Scatter(x=cs.index,y=cs.clip(upper=0),fill="tozeroy",mode="lines",line=dict(color=RED,width=1.5),name="Margin debit"))
            fig.update_layout(**PLOT,height=340,showlegend=False,yaxis=dict(tickprefix="$",gridcolor=GRID),xaxis=dict(gridcolor=GRID))
            st.plotly_chart(fig, width='stretch')
            on_margin=(cs<0).mean()
            st.caption(f"Settled cash rebuilt from the Schwab ledger. Below zero = margin loan. "
                       f"On margin {on_margin:.0%} of days since {cs.index.min():%m/%d/%Y}; "
                       f"low {money(cs.min(),0)}, high {money(cs.max(),0)}.")
        with c2:
            st.subheader("Where cash came from / went")
            cats=[("Deposits","Deposit"),("Dividends","Dividend"),("Stock sales",None),("Stock buys",None),("Margin interest","Interest"),("Fees","Fee")]
            sells=sum(e["amount"] for e in ev if e["type"]=="Trade" and e["amount"]>0)
            buys=sum(e["amount"] for e in ev if e["type"]=="Trade" and e["amount"]<0)
            vals=[_cf_sum("Deposit"),_cf_sum("Dividend"),sells,buys,_cf_sum("Interest"),_cf_sum("Fee")]
            fig=go.Figure(go.Waterfall(x=[c[0] for c in cats]+["Net change"],y=vals+[None],
                measure=["relative"]*len(vals)+["total"],
                increasing=dict(marker=dict(color=GREEN)),decreasing=dict(marker=dict(color=RED)),totals=dict(marker=dict(color=BLUE)),
                text=[money(v,0) for v in vals]+[money(sum(vals),0)],textposition="outside",connector=dict(line=dict(color=GRID))))
            fig.update_layout(**PLOT,height=340,yaxis=dict(tickprefix="$",gridcolor=GRID))
            st.plotly_chart(fig, width='stretch')

        st.subheader("Cash ledger (non-trade)")
        TC={"Deposit":GREEN,"Dividend":BLUE,"Interest":RED,"Fee":GOLD,"Other":MUT}
        rh=[]
        for e in evs:
            if e["type"]=="Trade": continue
            col=TC.get(e["type"],MUT); a=e["amount"]
            rh.append(f"<tr><td>{e['date']}</td><td class='tk'>{e.get('ticker') or DASH}</td>"
                      f"<td style='text-align:left'><span class='pill' style='background:{col}22;color:{col}'>{e['type']}</span></td>"
                      f"<td style='text-align:left;color:{MUT}'>{e.get('description','')[:48]}</td>"
                      f"<td class='{cls(a)}'>{money(a,2)}</td></tr>")
        st.markdown(term_table(["Date","Ticker","Type","Description","Amount"],rh,"act"), unsafe_allow_html=True)
        st.caption(f"Source: {cf.get('source','Schwab export')} through {cf.get('as_of','')}. Buying power is an estimate "
                   "(Reg T: long market value + 2x cash); Schwab's live figure can differ for non-marginable names and house rules.")
    else:
        st.info("No cash ledger loaded (cashflows.json).")

    st.markdown("<hr>", unsafe_allow_html=True)
    st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                f"<b>MARKET LIQUIDITY OF HOLDINGS</b> &nbsp;<span style='color:{MUT}'>how fast positions can be sold</span></div>",
                unsafe_allow_html=True)
    ohlcv=fetch_ohlcv(tickers)
    L={t:liq_stats(t,ohlcv) for t in tickers} if ohlcv else {}
    PART=0.20
    lrows=[]
    for _,r in df.iterrows():
        t=r["Ticker"]; s=L.get(t,{}); adv=s.get("adv20"); dadv=s.get("dadv20")
        pos=abs(r["MV"])
        lrows.append(dict(t=t,mv=pos,w=pos/nav if nav else 0,adv=adv,dadv=dadv,
            pct_adv=(pos/dadv) if dadv else None,days=(pos/(PART*dadv)) if dadv else None,
            days_stress=(pos/(PART*0.5*dadv)) if dadv else None,trend=s.get("trend"),
            amihud=s.get("amihud"),spread=s.get("spread"),mcap=gi(info.get(t),"marketCap")))
    have=[x for x in lrows if x["dadv"]]
    if not have:
        st.info("Liquidity needs live volume history from Yahoo (try reloading in a minute).")
    else:
        # exit cost = half-spread + Amihud impact for the full position
        for x in lrows:
            hs=(x["spread"] or 0)/2; imp=(x["amihud"] or 0)/100*(x["mv"]/1e6)
            x["cost"]=(hs+imp) if (x["spread"] is not None or x["amihud"] is not None) else None
        thin=sum(x["mv"] for x in lrows if x["dadv"] is not None and x["dadv"]<5e6)
        wdadv=np.exp(sum(x["mv"]*np.log(x["dadv"]) for x in have)/sum(x["mv"] for x in have))
        maxd=max(have,key=lambda x:x["days"])
        exit_cost=sum(x["mv"]*x["cost"] for x in lrows if x["cost"] is not None)
        # liquidation ladder: share of NAV convertible to cash by day N at 20% participation (cash = day 0)
        horizons=[0,1,2,5,10]
        ladder=[]
        for hz in horizons:
            amt=cash if cash>0 else 0
            if hz>0: amt+=sum(min(x["mv"],PART*x["dadv"]*hz) for x in have)
            ladder.append(amt/nav if nav else 0)

        k=st.columns(5)
        k[0].metric("Liquid in 1 Day", pctf(ladder[1],1,False))
        k[1].metric("Slowest Exit", exit_time(maxd['days']), maxd["t"], delta_color="off")
        k[2].metric("Wtd $ADV (geo)", bn(wdadv))
        k[3].metric("Thin Names (<$5M ADV)", pctf(thin/nav,1,False) if nav else DASH)
        k[4].metric("Est. Full Exit Cost", money(exit_cost), pctf(exit_cost/invested,2,False)+" of book" if invested else None, delta_color="off")

        st.subheader("Position liquidity")
        lrows.sort(key=lambda x:(x["dadv"] is None, x["dadv"] or 0))
        rh=[]
        for x in lrows:
            tier,tc=liq_tier(x["dadv"])
            x['pct_adv_s']=f"{x['pct_adv']*1e4:.2f} bp" if x['pct_adv'] is not None else DASH
            rh.append(f"<tr><td class='tk'>{x['t']}</td>"
                f"<td style='text-align:left'><span class='pill' style='background:{tc}22;color:{tc}'>{tier}</span></td>"
                f"<td>{money(x['mv'])}</td><td>{pctf(x['w'],1,False)}</td>"
                f"<td>{numf(x['adv'],0) if x['adv'] else DASH}</td>"
                f"<td>{bn(x['dadv']) if x['dadv'] else DASH}</td>"
                f"<td>{x['pct_adv_s']}</td>"
                f"<td>{exit_time(x['days'])}</td>"
                f"<td>{exit_time(x['days_stress'])}</td>"
                f"<td class='{cls(x['trend'])}'>{pctf(x['trend'],0) if x['trend'] is not None else DASH}</td>"
                f"<td>{pctf(x['spread'],2,False) if x['spread'] is not None else DASH}</td>"
                f"<td>{numf(x['amihud'],4) if x['amihud'] is not None else DASH}</td>"
                f"<td>{bn(x['mcap']) if x['mcap'] else DASH}</td></tr>")
        st.markdown(term_table(["Ticker","Tier","Mkt Val","% NAV","ADV (sh)","$ADV","Pos % ADV","Exit @20%","Stress Exit",
                                "Vol Trend","Est. Spread","Amihud","Mkt Cap"],rh), unsafe_allow_html=True)
        st.caption("ADV = 20-day average volume. Pos % ADV in basis points of one day's dollar volume. Exit @20% = time to exit trading 20% of ADV (minutes of a 390-min session if under a day); "
                   "Stress Exit assumes volume halves. Vol Trend = 20d vs 60d ADV. Est. Spread = Corwin-Schultz high-low estimator (20d avg). "
                   "Amihud = avg % price move per $1M traded (20d). Tier by $ADV: DEEP >$500M, HIGH >$50M, MEDIUM >$5M, THIN <$5M.")

        c1,c2=st.columns(2)
        with c1:
            st.subheader("Liquidation ladder")
            lab=["Cash (T+0)"]+[f"Day {h}" for h in horizons[1:]]
            fig=go.Figure(go.Bar(x=lab,y=[v*100 for v in ladder],marker_color=[MUT]+[BLUE]*(len(lab)-1),
                                 text=[f"{v:.1%}" for v in ladder],textposition="outside"))
            fig.update_layout(**PLOT,height=320,yaxis=dict(title="% of NAV",range=[0,110],gridcolor=GRID),xaxis=dict(gridcolor=GRID))
            st.plotly_chart(fig, width='stretch')
            st.caption(f"Cumulative share of NAV convertible to cash, trading {int(PART*100)}% of each name's ADV per day.")
        with c2:
            st.subheader("Dollar ADV by holding")
            hv=sorted(have,key=lambda x:x["dadv"])
            fig=go.Figure(go.Bar(y=[x["t"] for x in hv],x=[x["dadv"] for x in hv],orientation="h",
                                 marker_color=[liq_tier(x["dadv"])[1] for x in hv]))
            fig.update_layout(**PLOT,height=max(320,22*len(hv)),xaxis=dict(type="log",title="$ADV (log)",gridcolor=GRID),yaxis=dict(gridcolor=GRID))
            st.plotly_chart(fig, width='stretch')

with tabs[4]:
    # ================= TECHNICALS: desk-style read, tied to the Technicals Study Guide =================
    if not TT:
        st.info("Technicals need live price history from Yahoo (reload in a minute).")
    else:
        def chip(txt,col): return f"<span class='pill' style='background:{col}22;color:{col}'>{txt}</span>"
        def pc(v,dec=1): return f"<span class='{cls(v)}'>{pctf(v,dec)}</span>" if v is not None else DASH
        # ---------- 1. Market regime: Bob's desk read ----------
        st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                    f"<b>MARKET REGIME</b> &nbsp;<span style='color:{MUT}'>trend &middot; breadth proxy &middot; fear gauges</span></div>", unsafe_allow_html=True)
        def mser(t):
            if t in hist.columns: return hist[t].dropna()
            try: return mk[t].dropna()
            except Exception: return pd.Series(dtype=float)
        spy,iw,qqq,rsp,vix,vix3=[mser(x) for x in ["SPY","IWM","QQQ","RSP","^VIX","^VIX3M"]]
        def d200(s): return float(s.iloc[-1]/s.rolling(200).mean().iloc[-1]-1) if len(s)>=200 else None
        k=st.columns(6)
        for i,(nm,s) in enumerate([("S&P 500 (SPY) vs 200-day",spy),("Russell 2000 (IWM) vs 200-day",iw),("Nasdaq 100 (QQQ) vs 200-day",qqq)]):
            v=d200(s); r=rsi_w(s).iloc[-1] if len(s)>20 else None
            k[i].metric(nm, pctf(v) if v is not None else DASH, f"RSI {r:.0f}" if r is not None and not np.isnan(r) else None, delta_color="off")
        ew=None
        if len(rsp)>64 and len(spy)>64:
            rr=(rsp/spy.reindex(rsp.index)).dropna(); ew=float(rr.iloc[-1]/rr.iloc[-64]-1) if len(rr)>64 else None
        k[3].metric("Equal-wt vs Cap-wt (3m)", pctf(ew) if ew is not None else DASH, "avg stock leading" if (ew or 0)>0 else "megacaps leading", delta_color="off")
        vx=float(vix.iloc[-1]) if len(vix) else None
        vread=(None if vx is None else "complacent (<21)" if vx<21 else "elevated" if vx<30 else "fear" if vx<40 else "BUY-TRIGGER ZONE (40+)")
        k[4].metric("VIX (Cboe Volatility Index)", numf(vx,1) if vx else DASH, vread, delta_color="off")
        ts=float(vix.iloc[-1]/vix3.iloc[-1]) if (len(vix) and len(vix3)) else None
        k[5].metric("VIX / VIX3M term structure", numf(ts,2) if ts else DASH,
                    ("BACKWARDATION - panic now" if ts and ts>1 else "contango - normal") if ts else None, delta_color="off")
        st.caption("Bob's thresholds from the guide: a VIX of 21 is not real fear; 40 triggered his buy metrics. Spot VIX above the 3-month VIX "
                   "(backwardation, ratio > 1) means panic about right now and is a tactical bounce signal. Equal-weight (RSP) lagging cap-weight (SPY) "
                   "means a few megacaps are hiding damage in the average stock.")

        # ---------- 2. Breadth of the book ----------
        st.markdown("<hr>", unsafe_allow_html=True)
        st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                    f"<b>BREADTH OF MY BOOK</b> &nbsp;<span style='color:{MUT}'>Bob's breadth gauges, run on my {len(TT)} holdings</span></div>", unsafe_allow_html=True)
        n=len(TT)
        a50=sum(1 for x in TT if (x.get("d50") or 0)>0)/n
        a200=[x for x in TT if x.get("d200") is not None]; a200=(sum(1 for x in a200 if x["d200"]>0)/len(a200)) if a200 else None
        lows=sum(1 for x in TT if x.get("at20lo"))/n
        adv_=sum(1 for x in TT if x.get("day",0)>0); dec_=sum(1 for x in TT if x.get("day",0)<0)
        med_hi=float(np.median([x["off_hi"] for x in TT]))
        stg=[x.get("stage") for x in TT]; s2=stg.count(2); s4=stg.count(4)
        k=st.columns(6)
        k[0].metric("% above 50-day", pctf(a50,0,False), "WASHED OUT (<20%)" if a50<0.2 else "healthy" if a50>0.6 else "mixed", delta_color="off")
        k[1].metric("% above 200-day", pctf(a200,0,False) if a200 is not None else DASH,
                    ("DURABLE-BOTTOM ZONE (<30%)" if a200<0.3 else "healthy (>60%)" if a200>0.6 else "far from washout") if a200 is not None else None, delta_color="off")
        k[2].metric("% at 20-day lows", pctf(lows,0,False), "flush" if lows>=0.5 else None, delta_color="off")
        k[3].metric("Advancers / Decliners", f"{adv_} / {dec_}", f"A/D {adv_/dec_:.2f}" if dec_ else None, delta_color="off")
        k[4].metric("Median off 52-wk high", pctf(med_hi))
        k[5].metric("Stage 2 vs Stage 4", f"{s2} / {s4}", "advancing / declining", delta_color="off")
        # breadth history: % of holdings above their 50-day, last 6 months
        bh=[]
        for x in TT:
            s=_close(x["t"])
            if len(s)>=60: bh.append((s>s.rolling(50).mean()).where(s.rolling(50).mean().notna()).rename(x["t"]))
        if bh:
            B=pd.concat(bh,axis=1).dropna(how="all").tail(126); B=B.mean(axis=1)*100
            fig=go.Figure(go.Scatter(x=B.index,y=B,mode="lines",line=dict(color=BLUE,width=2),fill="tozeroy",fillcolor=BLUE+"22"))
            fig.add_hline(y=20,line=dict(color=GREEN,dash="dot"),annotation_text="washed out (20%)",annotation_font_color=GREEN)
            fig.add_hline(y=60,line=dict(color=MUT,dash="dot"),annotation_text="healthy (60%)",annotation_font_color=MUT)
            fig.update_layout(**PLOT,height=260,yaxis=dict(range=[0,100],ticksuffix="%",gridcolor=GRID),xaxis=dict(gridcolor=GRID),title=dict(text="% of my holdings above their 50-day",font=dict(size=13)))
            st.plotly_chart(fig, width='stretch')

        # ---------- 3. Composite rating ----------
        st.markdown("<hr>", unsafe_allow_html=True)
        st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                    f"<b>COMPOSITE TECHNICAL RATING</b> &nbsp;<span style='color:{MUT}'>every signal on this tab, scored and summed</span></div>", unsafe_allow_html=True)
        TT.sort(key=lambda x:-x["score"])
        RC={"BUY":GREEN,"HOLD":GOLD,"SELL":RED}
        nb=sum(1 for x in TT if x["rating"]=="BUY"); nh=sum(1 for x in TT if x["rating"]=="HOLD"); ns=sum(1 for x in TT if x["rating"]=="SELL")
        mvw={r_.Ticker:r_.MV for r_ in df.itertuples()}
        wsc=sum(x["score"]*mvw.get(x["t"],0) for x in TT)/max(sum(mvw.get(x["t"],0) for x in TT),1)
        brat="BUY" if wsc>=25 else "SELL" if wsc<=-25 else "HOLD"
        k=st.columns(5)
        k[0].metric("Book score (MV-weighted)", f"{wsc:+.0f}", brat, delta_color="off")
        k[1].metric("Buy", nb); k[2].metric("Hold", nh); k[3].metric("Sell", ns)
        top=TT[0]; bot=TT[-1]
        k[4].metric("Strongest / Weakest", f"{top['t']} / {bot['t']}", f"{top['score']:+.0f} / {bot['score']:+.0f}", delta_color="off")
        def sbar(v):
            mag=min(abs(v),100)/100*50; color=GREEN if v>=25 else RED if v<=-25 else GOLD; left=50 if v>=0 else 50-mag
            return (f"<span style='display:inline-block;width:120px;height:12px;background:{BG};border:1px solid {GRID};border-radius:2px;position:relative;vertical-align:middle;margin-right:8px'>"
                    f"<span style='position:absolute;left:25%;top:0;bottom:0;width:1px;background:{RED}55'></span>"
                    f"<span style='position:absolute;left:50%;top:0;bottom:0;width:1px;background:{GRID}'></span>"
                    f"<span style='position:absolute;left:75%;top:0;bottom:0;width:1px;background:{GREEN}55'></span>"
                    f"<span style='position:absolute;left:{left}%;width:{mag}%;top:1px;bottom:1px;background:{color};border-radius:1px'></span></span>")
        GRPS=["Trend","Momentum","Relative strength","Bands & stretch","Volume","Candles & setups"]
        def gcell(x,g):
            p_,m_=x["grp"].get(g,(0,0))
            if not m_: return "<td>"+DASH+"</td>"
            return f"<td class='{cls(p_) if p_ else ''}'>{p_:+.1f}<span style='color:{MUT}'>/{m_:g}</span></td>"
        rh=[]
        for x in TT:
            bulls=sum(1 for p in x["pts"] if p[3]>0); bears=sum(1 for p in x["pts"] if p[3]<0)
            rh.append(f"<tr><td class='tk'>{x['t']}</td>"
                f"<td style='text-align:left'>{chip(x['rating'],RC[x['rating']])}</td>"
                f"<td style='text-align:left'>{sbar(x['score'])}<span class='{cls(x['score'])}'>{x['score']:+.0f}</span></td>"
                + "".join(gcell(x,g) for g in GRPS) +
                f"<td><span class='pos'>{bulls}</span> / <span class='neg'>{bears}</span></td></tr>")
        st.markdown(term_table(["Ticker","Rating","Score (-100 to +100)"]+GRPS+["Bull / Bear signals"],rh,"act"), unsafe_allow_html=True)
        st.caption("Each signal scores +1 bullish, -1 bearish or 0 neutral (Weinstein stage counts double: Stage 2 +2, Stage 4 -2; capitulation volume +0.5). "
                   "Points are summed and divided by the maximum possible, so the score runs -100 to +100. BUY at +25 or higher, SELL at -25 or lower, HOLD in between. "
                   "Contrarian reads follow the study guide: RSI (Relative Strength Index) under 30, a sold-out low, price at the lower Bollinger Band or 2 sigma below its "
                   "usual 200-day distance score bullish; their mirror images score bearish. Book score weights each holding by market value. "
                   "A mechanical read of the tape, not investment advice; pair it with the fundamental thesis and kill criteria.")
        bpick=st.selectbox("Score breakdown", [x["t"] for x in TT], index=0, key="score_pick")
        bx=next(x for x in TT if x["t"]==bpick)
        rh=[f"<tr><td style='text-align:left;color:{MUT}'>{g}</td><td style='text-align:left'>{nm}</td><td>{rd}</td>"
            f"<td class='{cls(p_) if p_ else ''}'>{p_:+.1f}</td><td style='color:{MUT}'>&plusmn;{m_:g}</td></tr>" for g,nm,rd,p_,m_ in bx["pts"]]
        rh.append(f"<tr><td></td><td style='text-align:left'><b>Total</b></td><td>{chip(bx['rating'],RC[bx['rating']])}</td>"
                  f"<td class='{cls(bx['raw'])}'><b>{bx['raw']:+.1f}</b></td><td style='color:{MUT}'>&plusmn;{bx['max']:g} &rarr; {bx['score']:+.0f}</td></tr>")
        st.markdown(term_table(["Group","Signal","Reading","Points","Max"],rh,"act"), unsafe_allow_html=True)

        # ---------- 3. Scorecards ----------
        st.markdown("<hr>", unsafe_allow_html=True)
        st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                    f"<b>TREND &amp; STRUCTURE</b> &nbsp;<span style='color:{MUT}'>sorted by composite rating</span></div>", unsafe_allow_html=True)
        STG={1:("1 BASE",MUT),2:("2 ADVANCE",GREEN),3:("3 TOP",GOLD),4:("4 DECLINE",RED)}
        def comp_bar(c):
            mag=min(abs(c),2)/2*50; color=GREEN if c>0 else RED if c<0 else MUT; left=50 if c>=0 else 50-mag
            return (f"<span style='display:inline-block;width:90px;height:11px;background:{BG};border:1px solid {GRID};border-radius:2px;position:relative;vertical-align:middle;margin-right:6px'>"
                    f"<span style='position:absolute;left:50%;top:0;bottom:0;width:1px;background:{GRID}'></span>"
                    f"<span style='position:absolute;left:{left}%;width:{mag}%;top:1px;bottom:1px;background:{color};border-radius:1px'></span></span>")
        def checks(nv):
            if nv is None: return DASH
            return "".join(f"<span style='color:{GREEN if i<nv else '#3a4452'}'>&#9632;</span>" for i in range(4))+f" {nv}/4"
        rh=[]
        for x in TT:
            sl,sc_=STG.get(x["stage"],(DASH,MUT))
            cr=(chip(x["cross"],GREEN if x["cross"]=="GOLDEN" else RED)+(f" <span style='color:{MUT}'>{x['cross_days']}d</span>" if x["cross_days"] is not None else "")) if x["cross"] else DASH
            rh.append(f"<tr><td class='tk'>{x['t']}</td>"
                f"<td style='text-align:left'>{chip(x['rating'],RC[x['rating']])} <span class='{cls(x['score'])}'>{x['score']:+.0f}</span></td>"
                f"<td style='text-align:left'>{chip(sl,sc_)}</td>"
                f"<td>{pc(x['d20'])}</td><td>{pc(x['d50'])}</td><td>{pc(x['d200'])}</td>"
                f"<td style='text-align:left'>{checks(x['chk'])}</td><td style='text-align:left'>{cr}</td>"
                f"<td>{numf(x['stretch_z'],1) if x['stretch_z'] is not None else DASH}</td>"
                f"<td>{pc(x['rs63'])}</td><td>{pc(x['off_hi'])}</td>"
                f"<td>{money(x['sup'],2)} / {money(x['res'],2)}</td></tr>")
        st.markdown(term_table(["Ticker","Rating","Stage","vs 20D","vs 50D","vs 200D","Dip Checklist","50/200 Cross","Stretch &sigma;","RS vs IWM 3M","Off 52W High","20D Support / Resist"],rh,"act"), unsafe_allow_html=True)
        st.caption("DMA = day moving average (20D/50D/200D = % above or below it). Stage = Stan Weinstein stage analysis on the 30-week (150-day) average: "
                   "1 base, 2 advancing, 3 topping, 4 declining. Dip Checklist = Ryan's oversold-bounce test: price above the 5-, 10- and 21-day, then 5 > 10 > 21. "
                   "50/200 Cross = golden (50-day above 200-day) or death cross, with days since it flipped. Stretch sigma = how unusual today's distance from the "
                   "200-day is versus the past year (2+ = stretched). RS vs IWM = relative strength, the stock divided by the iShares Russell 2000 ETF, 3-month change.")

        st.markdown(f"<div class='mono' style='margin:14px 0 6px'><span style='color:{GREEN}'>&gt;</span> "
                    f"<b>MOMENTUM, VOLUME &amp; CANDLES</b></div>", unsafe_allow_html=True)
        rh=[]
        for x in TT:
            r=x["rsi"]; rc=GREEN if (r is not None and r<30) else RED if (r is not None and r>70) else TXT
            os_=chip("SOLD OUT",GREEN) if x["soldout"] else chip("OVERSOLD",BLUE) if x["oversold"] else chip("OVERBOUGHT",GOLD) if (r or 0)>70 else DASH
            mh=x["macd_h"]; mtxt=(f"<span class='{cls(mh)}'>{'&#9650;' if mh>0 else '&#9660;'}</span>"+(" <span style='color:"+GOLD+"'>new</span>" if x["macd_turn"] else ""))
            ud=x["udv"]; udc="pos" if (ud or 1)>1.2 else "neg" if (ud or 1)<0.8 else ""
            cd=x["candle"]; cdc={"HAMMER":GREEN,"DOJI":GOLD,"SHOOTING STAR":RED}.get(cd,MUT)
            rh.append(f"<tr><td class='tk'>{x['t']}</td>"
                f"<td style='color:{rc}'>{numf(r,0) if r is not None else DASH}</td><td style='text-align:left'>{os_}</td>"
                f"<td>{pc(x['roc63'])}</td><td>{pc(x['roc126'])}</td><td>{mtxt}</td>"
                f"<td>{numf(x['pctb'],2) if x['pctb'] is not None else DASH}{' '+chip('SQZ',BLUE) if x['squeeze'] else ''}</td>"
                f"<td class='{udc}'>{numf(ud,2) if ud is not None else DASH}</td>"
                f"<td>{('&#9650;' if x['obv_up'] else '&#9660;') if x['obv_up'] is not None else DASH}</td>"
                f"<td>{chip('YES',PURPLE) if x['capit'] else DASH}</td>"
                f"<td style='text-align:left'>{chip(cd,cdc) if cd else DASH}</td></tr>")
        st.markdown(term_table(["Ticker","RSI 14","Oversold / Sold Out","ROC 3M","ROC 6M","MACD","%B","Up/Down Vol","OBV 1M","Capitulation","Last Candle"],rh,"act"), unsafe_allow_html=True)
        st.caption("RSI = Relative Strength Index (14-day, Wilder): under 30 oversold, over 70 overbought. Oversold vs Sold Out = Bob's distinction: oversold is price; "
                   "sold out is price plus time (the low retested at least twice). ROC = Rate of Change. MACD = Moving Average Convergence Divergence, "
                   "arrow = histogram above/below zero, 'new' = flipped in the last 3 sessions. %B = Bollinger percent B (0 = lower band, 1 = upper band); "
                   "SQZ = Bollinger Band width in its bottom 10% of 6 months. Up/Down Vol = 20-day volume on up days / down days (>1.2 accumulation). "
                   "OBV = On-Balance Volume trend over a month. Capitulation = down 3%+ on 2x the 50-day average volume in the last 10 sessions. "
                   "Candles: hammer (long lower wick after a decline), doji (open ~ close), shooting star (long upper wick after a rise).")

        # ---------- 4. Setups flagged ----------
        st.markdown("<hr>", unsafe_allow_html=True)
        st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                    f"<b>SETUPS FLAGGED</b> &nbsp;<span style='color:{MUT}'>rules from the Technicals Study Guide, applied to today's tape</span></div>", unsafe_allow_html=True)
        flagged=[(x["t"],s_) for x in TT for s_ in x["setups"]]
        if flagged:
            rh=[f"<tr><td class='tk'>{t}</td><td style='text-align:left'>{chip(nm,col)}</td><td style='text-align:left;color:{MUT}'>{why}</td></tr>" for t,(nm,col,why) in flagged]
            st.markdown(term_table(["Ticker","Setup","What the guide says"],rh,"act"), unsafe_allow_html=True)
        else:
            st.markdown(f"<div class='mono' style='color:{MUT}'>No setups triggered today.</div>", unsafe_allow_html=True)

        # ---------- 5. Chart explorer ----------
        st.markdown("<hr>", unsafe_allow_html=True)
        st.subheader("Chart")
        pick=st.selectbox("Ticker", [x["t"] for x in TT], index=0, label_visibility="collapsed")
        s=_close(pick); op=_ser("Open",pick).reindex(s.index); hi=_ser("High",pick).reindex(s.index); lo=_ser("Low",pick).reindex(s.index); vv=_ser("Volume",pick).reindex(s.index)
        fig=make_subplots(rows=4,cols=1,shared_xaxes=True,row_heights=[0.52,0.14,0.17,0.17],vertical_spacing=0.025)
        if op.notna().sum()>20:
            fig.add_trace(go.Candlestick(x=s.index,open=op,high=hi,low=lo,close=s,name=pick,increasing_line_color=GREEN,decreasing_line_color=RED),row=1,col=1)
        else:
            fig.add_trace(go.Scatter(x=s.index,y=s,name=pick,line=dict(color=TXT,width=1.5)),row=1,col=1)
        for n_,c_ in [(20,GOLD),(50,BLUE),(200,PURPLE)]:
            if len(s)>=n_: fig.add_trace(go.Scatter(x=s.index,y=s.rolling(n_).mean(),name=f"{n_}-day",line=dict(color=c_,width=1.2)),row=1,col=1)
        mid=s.rolling(20).mean(); sd=s.rolling(20).std()
        fig.add_trace(go.Scatter(x=s.index,y=mid+2*sd,line=dict(color=MUT,width=0.6,dash="dot"),name="Bollinger",showlegend=False),row=1,col=1)
        fig.add_trace(go.Scatter(x=s.index,y=mid-2*sd,line=dict(color=MUT,width=0.6,dash="dot"),fill="tonexty",fillcolor=MUT+"11",showlegend=False),row=1,col=1)
        if vv.notna().sum():
            fig.add_trace(go.Bar(x=s.index,y=vv,marker_color=[GREEN if c>=0 else RED for c in s.diff().fillna(0)],name="Volume",showlegend=False),row=2,col=1)
        r=rsi_w(s)
        fig.add_trace(go.Scatter(x=s.index,y=r,line=dict(color=BLUE,width=1.2),name="RSI",showlegend=False),row=3,col=1)
        for lv,c_ in [(70,RED),(30,GREEN)]: fig.add_hline(y=lv,line=dict(color=c_,dash="dot",width=1),row=3,col=1)
        if len(iwm):
            ratio=(s/iwm.reindex(s.index).ffill()).dropna(); ratio=ratio/ratio.iloc[0]*100
            fig.add_trace(go.Scatter(x=ratio.index,y=ratio,line=dict(color=GOLD,width=1.2),name="RS vs IWM",showlegend=False),row=4,col=1)
            fig.add_trace(go.Scatter(x=ratio.index,y=ratio.rolling(50).mean(),line=dict(color=MUT,width=0.8,dash="dot"),showlegend=False),row=4,col=1)
        fig.update_layout(**PLOT,height=720,xaxis_rangeslider_visible=False,legend=dict(orientation="h",y=1.03,x=0))
        fig.update_yaxes(gridcolor=GRID); fig.update_xaxes(gridcolor=GRID)
        for i_,lab in enumerate(["Price","Volume","RSI 14","RS vs IWM"],start=1): fig.update_yaxes(title_text=lab,title_font=dict(size=10,color=MUT),row=i_,col=1)
        st.plotly_chart(fig, width='stretch')
        cur=next(x for x in TT if x["t"]==pick)
        st.caption(f"{pick}: {cur['rating']} ({cur['score']:+.0f}), stage {cur['stage'] or DASH}, {cur['chk'] if cur['chk'] is not None else DASH}/4 on the dip checklist, RSI {numf(cur['rsi'],0)}, "
                   f"20-day support {money(cur['sup'],2)} / resistance {money(cur['res'],2)}. Levels are zones, not exact prices: write the level down before the test.")

with tabs[5]:
    st.subheader("Volatility - realized vs GARCH(1,1) forecast")
    vrows=[]; exps=[]
    for t in tickers:
        s=hist[t].dropna() if t in hist.columns else pd.Series(dtype=float)
        hv=hv20(s); gv=garch_vol(s); reg=vol_regime(s)
        exp=(gv/hv-1) if (gv and hv) else None
        if exp is not None: exps.append(exp)
        vrows.append((exp if exp is not None else 0, t, hv, gv, exp, reg))
    vrows.sort(key=lambda x:-x[0])
    if any(r[2] for r in vrows):
        avg_exp=np.mean(exps) if exps else None
        st.markdown(f"<div class='mono' style='color:{MUT}'>AVG EXPANSION: "
                    f"<span class='{cls(avg_exp)}'>{pctf(avg_exp,0)}</span> &nbsp; (GARCH vol vs 20d realized)</div>",
                    unsafe_allow_html=True)
        REGC={"EXTREME":RED,"HIGH":GOLD,"NORMAL":MUT,"LOW":GREEN}
        rhtml=[]
        for _,t,hv,gv,exp,reg in vrows:
            rc=REGC.get(reg,MUT)
            rhtml.append(f"<tr><td class='tk'>{t}</td>"
                f"<td>{pctf(hv,0,False) if hv else DASH}</td>"
                f"<td>{pctf(gv,0,False) if gv else DASH}</td>"
                f"<td class='{cls(exp)}'>{pctf(exp,0) if exp is not None else DASH}</td>"
                f"<td style='text-align:left'><span class='pill' style='background:{rc}22;color:{rc}'>{reg or DASH}</span></td></tr>")
        st.markdown(term_table(["Ticker","HV 20D","GARCH","Expansion","Regime"],rhtml), unsafe_allow_html=True)
        st.caption("GARCH(1,1) a=0.09 b=0.88, 1-step-ahead, annualized. Expansion = GARCH/HV20 - 1. Regime = percentile of 20d realized vol.")
    else:
        st.info("Volatility needs live price history (deploy to populate).")

with tabs[6]:
    st.subheader("Best short-term calls (~2-week expiry, ~0.40 delta)")
    opts=fetch_options(tickers)
    if not opts:
        st.info("Option chains load live from yfinance on deploy (none available here).")
    else:
        gvmap={t:garch_vol(hist[t].dropna()) if t in hist.columns else None for t in tickers}
        opts.sort(key=lambda o:-(((gvmap.get(o["Ticker"]) or 0)-o["IV"])/o["IV"] if o["IV"] else -9))
        rhtml=[]
        for o in opts:
            gv=gvmap.get(o["Ticker"]); edge=((gv-o["IV"])/o["IV"]) if (gv and o["IV"]) else None
            lc={"OK":GREEN,"WIDE":GOLD,"ILLIQUID":RED}.get(o["Liq"],MUT)
            rhtml.append(f"<tr><td class='tk'>{o['Ticker']}</td><td>{o['Expiry']}</td>"
                f"<td>${o['Strike']:,.1f}C</td><td>${o['Mid']:,.2f}</td><td>{o['DTE']}d</td>"
                f"<td>{o['Delta']:.2f}</td><td class='{cls(o['BE'])}'>{pctf(o['BE'],1)}</td>"
                f"<td>{pctf(o['PWin'],0,False)}</td>"
                f"<td class='{cls(edge)}'>{pctf(edge,0) if edge is not None else DASH}</td>"
                f"<td style='text-align:left'><span class='pill' style='background:{lc}22;color:{lc}'>{o['Liq']}</span></td></tr>")
        st.markdown(term_table(["Ticker","Expiry","Strike","Mid","DTE","Delta","B/E","P(win)","Edge","Liq"],rhtml), unsafe_allow_html=True)
        st.caption("Edge = (GARCH vol - market IV)/IV. BS delta/P(win), r=0. Educational only, not a recommendation.")

    # ================= HEDGE SIZER: a put spread that fits the book =================
    st.markdown("<hr>", unsafe_allow_html=True)
    st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                f"<b>HEDGE SIZER</b> &nbsp;<span style='color:{MUT}'>put spread against the AI cluster</span></div>", unsafe_allow_html=True)
    hc=st.columns(4)
    under=hc[0].selectbox("Hedge with", ["SMH","QQQ","IWM","SPY"], index=0)
    l_otm=hc[1].slider("Long put % below spot", 0, 15, 5)
    s_otm=hc[2].slider("Short put % below spot", 5, 30, 15)
    shock=hc[3].slider("Stress move in the hedge ETF (%)", 5, 30, 15)
    ai_cols=[t for t in df[df["Theme"]=="AI infrastructure"]["Ticker"] if t in hist.columns]
    ai_mv=float(df[df["Theme"]=="AI infrastructure"]["MV"].sum())
    ps=fetch_put_spread(under, l_otm/100, s_otm/100)
    hser=ps.get("hist") if ps else None
    if not ps or not ai_mv:
        st.info("Hedge sizing needs live option or price data for the hedge ETF.")
    else:
        beta_h=None
        if ai_cols and hser is not None and len(hser)>60:
            w=df.set_index("Ticker").loc[ai_cols,"MV"]; w=w/w.sum()
            cr=(hist[ai_cols].pct_change()*w.values).sum(axis=1)
            hr=hser.pct_change().reindex(cr.index)
            j=pd.concat([cr,hr],axis=1).dropna()
            if len(j)>60 and j.iloc[:,1].var(): beta_h=float(np.cov(j.iloc[:,0],j.iloc[:,1])[0,1]/j.iloc[:,1].var())
        beta_h=beta_h if (beta_h and beta_h>0) else 1.0
        S=ps["spot"]; K1=ps["K1"]; K2=ps["K2"]; debit=ps["debit"]
        S2=S*(1-shock/100)
        pay=max(K1-S2,0)-max(K2-S2,0)-debit
        loss=ai_mv*beta_h*shock/100
        n_=loss/(pay*100) if pay>0 else None
        k=st.columns(6)
        k[0].metric("AI cluster", money(ai_mv), pctf(ai_mv/nav,0,False)+" of book", delta_color="off")
        k[1].metric(f"Beta to {under}", numf(beta_h,2))
        k[2].metric(f"Cluster loss if {under} -{shock}%", money(-loss))
        k[3].metric("Spread", f"{K1:g} / {K2:g}", f"{ps['exp']} ({ps['dte']}d)", delta_color="off")
        k[4].metric("Cost per contract", money(debit*100), ("live chain" if ps["live"] else "model price"), delta_color="off")
        k[5].metric(f"Contracts to offset", numf(n_,2) if n_ else DASH, (f"1 contract = {1/n_:.0%} of the loss" if n_ else None), delta_color="off")
        st.caption(f"Buy the {K1:g} put, sell the {K2:g} put on {under} ({money(S,2)}). Max loss = debit ({money(debit*100)} per contract); max gain = width - debit "
                   f"({money((K1-K2-debit)*100)}). Payoff per contract at a {shock}% drop: {money(pay*100)}. "
                   "If one contract over-hedges the cluster, use a narrower spread, a cheaper ETF or cash: the memo's point that one index put is bigger than the whole account. "
                   + ("Prices from the live option chain (mid)." if ps["live"] else "Option chain unavailable, so prices are Black-Scholes estimates from 20-day realized vol x 1.2."))
        xs=np.linspace(S*0.65,S*1.05,80)
        hedge_pl=[(max(K1-x,0)-max(K2-x,0)-debit)*100*(n_ or 1) for x in xs]
        clus_pl=[ai_mv*beta_h*(x/S-1) for x in xs]
        fig=go.Figure()
        fig.add_trace(go.Scatter(x=(xs/S-1)*100,y=clus_pl,name="AI cluster P&L",line=dict(color=RED,width=1.5,dash="dot")))
        fig.add_trace(go.Scatter(x=(xs/S-1)*100,y=hedge_pl,name=f"Put spread x{numf(n_ or 1,2)}",line=dict(color=GREEN,width=1.5,dash="dot")))
        fig.add_trace(go.Scatter(x=(xs/S-1)*100,y=np.array(clus_pl)+np.array(hedge_pl),name="Hedged",line=dict(color=BLUE,width=2.4)))
        fig.add_hline(y=0,line=dict(color=MUT,width=1))
        fig.update_layout(**PLOT,height=300,xaxis=dict(title=f"{under} move (%)",gridcolor=GRID),yaxis=dict(tickprefix="$",gridcolor=GRID),legend=dict(orientation="h"))
        st.plotly_chart(fig, width='stretch')


with tabs[7]:
    st.subheader("News - portfolio holdings")
    news=fetch_news(tickers)
    if not news:
        st.info("Headlines load live from yfinance on deploy (none available here).")
    else:
        news.sort(key=lambda x: x[3] or datetime.datetime.min, reverse=True)
        out=[]
        for tk,title,pub,when,link in news[:40]:
            ago=""
            if when:
                hrs=(datetime.datetime.utcnow()-when).total_seconds()/3600
                ago = f"{int(hrs)}h ago" if hrs<48 else when.strftime("%b %d")
            t_html=f"<a href='{link}' target='_blank' style='color:{TXT};text-decoration:none'>{title}</a>" if link else title
            out.append(f"<div style='padding:9px 0;border-bottom:1px solid {GRID}'>"
                       f"<span class='pill' style='background:{BLUE}22;color:{BLUE};margin-right:8px'>{tk}</span>"
                       f"<span style='font-size:.92rem'>{t_html}</span>"
                       f"<div class='mono' style='color:{MUT};font-size:.72rem;margin-top:3px'>{pub} &nbsp; {ago}</div></div>")
        st.markdown("".join(out), unsafe_allow_html=True)

with tabs[8]:
    st.subheader("Income & dividends")
    ic=st.columns(3)
    ic[0].metric("Total Annual Income", money(total_inc))
    ic[1].metric("Portfolio Yield", pctf(total_inc/invested if invested else 0,2,False))
    payers=[r for r in df.itertuples() if (gi(info.get(r.Ticker),"dividendRate") or 0)>0]
    ic[2].metric("Positions Paying", f"{len(payers)}")
    irows=[]
    for _,r in df.iterrows():
        i=info.get(r["Ticker"]); rate=gi(i,"dividendRate"); yld=gi(i,"dividendYield")
        anninc=(rate*r["Shares"]) if (rate and r["Shares"]>0) else None
        irows.append(dict(Ticker=r["Ticker"],**{"Div Yield":pctf((yld/100 if yld>1 else yld),2,False) if yld else DASH,
            "Div Rate":money(rate,2) if rate else DASH,"Shares":f"{r['Shares']:,.0f}",
            "Annual Income":money(anninc) if anninc else DASH,
            "Yld on Cost":pctf(rate/r["Avg_Cost"],2,False) if (rate and r["Avg_Cost"]) else DASH}))
    st.dataframe(pd.DataFrame(irows), width='stretch', hide_index=True, height=480)

with tabs[9]:
    st.subheader("Valuation")
    v=pd.DataFrame({"Ticker":df["Ticker"],"Mkt Cap":[bn(gi(info.get(t),"marketCap")) for t in df["Ticker"]],
        "P/E":[numf(gi(info.get(t),"trailingPE"),1) for t in df["Ticker"]],
        "Fwd P/E":[numf(gi(info.get(t),"forwardPE"),1) for t in df["Ticker"]],
        "P/S":[numf(gi(info.get(t),"priceToSalesTrailing12Months"),2) for t in df["Ticker"]],
        "P/B":[numf(gi(info.get(t),"priceToBook"),2) for t in df["Ticker"]],
        "EV/EBITDA":[numf(gi(info.get(t),"enterpriseToEbitda"),1) for t in df["Ticker"]]})
    st.dataframe(v, width='stretch', hide_index=True, height=560)

with tabs[10]:
    st.subheader("Profitability")
    p=pd.DataFrame({"Ticker":df["Ticker"],
        "Gross Margin":[pctf(gi(info.get(t),"grossMargins"),1,False) for t in df["Ticker"]],
        "Op Margin":[pctf(gi(info.get(t),"operatingMargins"),1,False) for t in df["Ticker"]],
        "Net Margin":[pctf(gi(info.get(t),"profitMargins"),1,False) for t in df["Ticker"]],
        "ROE":[pctf(gi(info.get(t),"returnOnEquity"),1,False) for t in df["Ticker"]],
        "ROA":[pctf(gi(info.get(t),"returnOnAssets"),1,False) for t in df["Ticker"]],
        "Rev Growth":[pctf(gi(info.get(t),"revenueGrowth"),1) for t in df["Ticker"]]})
    st.dataframe(p, width='stretch', hide_index=True, height=560)

with tabs[11]:
    def chip(txt,col): return f"<span class='pill' style='background:{col}22;color:{col}'>{txt}</span>"
    st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                f"<b>THESIS BOOK</b> &nbsp;<span style='color:{MUT}'>why I own it, what kills it, and what the tape says</span></div>", unsafe_allow_html=True)
    n_th=int((df["Thesis"].astype(str).str.len()>0).sum()); n_k=int((df["Kill"].astype(str).str.len()>0).sum())
    k=st.columns(4)
    k[0].metric("Theses written", f"{n_th} / {len(df)}"); k[1].metric("Kill criteria written", f"{n_k} / {len(df)}")
    k[2].metric("Levels written", f"{sum(1 for t in tickers if t in STOPS)} / {len(df)}")
    disagree=[r_.Ticker for r_ in df.itertuples() if TECH.get(r_.Ticker,{}).get("rating")=="SELL"]
    k[3].metric("Tape disagrees (SELL)", len(disagree), ", ".join(disagree[:4])+("..." if len(disagree)>4 else ""), delta_color="off")
    RC={"BUY":GREEN,"HOLD":GOLD,"SELL":RED}
    rh=[]
    for r_ in df.sort_values(["Theme","MV"],ascending=[True,False]).itertuples():
        x=TECH.get(r_.Ticker,{}); rt=x.get("rating")
        th=str(r_.Thesis or ""); kl=str(r_.Kill or "")
        lv=STOPS.get(r_.Ticker); ed=EARN.get(r_.Ticker)
        gaps=[g for g,ok in (("thesis",th),("kill",kl),("level",lv)) if not ok]
        rh.append(f"<tr><td class='tk'>{r_.Ticker}</td><td style='text-align:left;color:{MUT}'>{r_.Theme}</td>"
                  f"<td>{pctf(r_.W_nav,1,False)}</td><td class='{cls(r_.PnL_pct)}'>{pctf(r_.PnL_pct)}</td>"
                  f"<td style='text-align:left;max-width:340px;white-space:normal'>{th or chip('WRITE IT',GOLD)}</td>"
                  f"<td style='text-align:left;max-width:240px;white-space:normal'>{kl or chip('WRITE IT',GOLD)}</td>"
                  f"<td>{money(lv,2) if lv else DASH}</td><td>{ed or DASH}</td>"
                  f"<td style='text-align:left'>{chip(rt,RC[rt]) if rt else DASH} <span class='{cls(x.get('score'))}'>{x.get('score',0):+.0f}</span></td></tr>")
    st.markdown(term_table(["Ticker","Theme","% Book","P&L","Thesis","Kill criteria","Level","Next Earnings","Tape"],rh,"act"), unsafe_allow_html=True)
    st.caption("Thesis and kill criteria come from holdings.json (thesis / kill fields); levels from book.json > stops; Tape = the composite technical rating. "
               "Where the thesis says own it and the tape says SELL, that is the conversation to have with yourself before the next print: "
               "decide in advance which one gets the last word on sizing.")


with tabs[12]:
    trades=load_trades()
    if not trades:
        st.info("No trade history loaded.")
    else:
        # ---------------- track record: realized P&L from matched round trips ----------------
        st.markdown(f"<div class='mono' style='margin-bottom:6px'><span style='color:{GREEN}'>&gt;</span> "
                    f"<b>TRACK RECORD</b> &nbsp;<span style='color:{MUT}'>closed trades &middot; realized P&amp;L</span></div>",
                    unsafe_allow_html=True)
        def _pdate(t):
            try: return datetime.datetime.strptime(t["date"],"%m/%d/%Y")
            except Exception: return datetime.datetime.min
        seq=sorted(reversed(trades), key=_pdate)   # oldest first; stable within same day
        book={}   # ticker -> [signed shares, avg price]
        closed=[]
        for t in seq:
            tk=t["ticker"]; q=float(t.get("shares") or 0); p=float(t.get("price") or 0)
            amt=t.get("amount") or 0; lab=t.get("label","")
            if q<=0 or p<=0: continue
            sh,avg=book.get(tk,[0.0,0.0])
            if amt<0:  # cash out = buying shares
                if sh<0:  # covering a short
                    m=min(q,-sh); pnl=(avg-p)*m
                    t["_entry"],t["_pnl"],t["_ret"]=avg,pnl,(pnl/(avg*m) if avg*m else 0)
                    closed.append(dict(Date=t["date"],Ticker=tk,Type="Short cover",Shares=m,Entry=avg,Exit=p,PnL=pnl))
                    sh+=m; rem=q-m
                    if rem>0: sh,avg=rem,p
                else:
                    avg=(sh*avg+q*p)/(sh+q) if (sh+q)>0 else p; sh+=q
            elif amt>0:  # cash in = selling shares
                if lab=="Short" and sh<=0:  # opening/adding a short
                    tot=abs(sh)*avg+q*p; sh-=q; avg=tot/abs(sh) if sh else 0.0
                elif sh>0:
                    m=min(q,sh); pnl=(p-avg)*m
                    t["_entry"],t["_pnl"],t["_ret"]=avg,pnl,(pnl/(avg*m) if avg*m else 0)
                    closed.append(dict(Date=t["date"],Ticker=tk,Type="Long "+("exit" if m>=sh else "trim"),Shares=m,Entry=avg,Exit=p,PnL=pnl))
                    sh-=m
                # sells with no logged basis (position pre-dates the log) are skipped
            book[tk]=[sh,avg]
        if closed:
            wins=[c for c in closed if c["PnL"]>0]; losses=[c for c in closed if c["PnL"]<=0]
            gw=sum(c["PnL"] for c in wins); gl=-sum(c["PnL"] for c in losses)
            pfac=(gw/gl) if gl>0 else None
            big_w=max(closed,key=lambda c:c["PnL"]); big_l=min(closed,key=lambda c:c["PnL"])
            tm=st.columns(5)
            tm[0].metric("Realized P&L", money(sum(c["PnL"] for c in closed),0))
            tm[1].metric("Hit Rate", pctf(len(wins)/len(closed),0,False), f"{len(wins)}W / {len(losses)}L")
            tm[2].metric("Profit Factor", numf(pfac) if pfac is not None else DASH)
            tm[3].metric("Avg Winner", money(gw/len(wins),0) if wins else DASH)
            tm[4].metric("Avg Loser", money(-gl/len(losses),0) if losses else DASH)
            st.markdown(f"<div class='mono' style='color:{MUT};font-size:.78rem;margin:2px 0 10px'>"
                        f"Largest win: <span class='pos'>{money(big_w['PnL'],0)} ({big_w['Ticker']})</span> &nbsp;&middot;&nbsp; "
                        f"Largest loss: <span class='neg'>{money(big_l['PnL'],0)} ({big_l['Ticker']})</span> &nbsp;&middot;&nbsp; "
                        f"{len(closed)} closed trades</div>", unsafe_allow_html=True)
        else:
            st.info("No matched round trips in the trade log yet.")
        st.markdown("<hr>", unsafe_allow_html=True)
        LAB={"Buy":GREEN,"Addition":BLUE,"Trim":GOLD,"Sell":RED,"Short":PURPLE,"Cover":PURPLE}
        from collections import Counter
        cnt=Counter(t["label"] for t in trades)
        chips=" &nbsp; ".join(f"<span class='pill' style='background:{LAB.get(k,MUT)}22;color:{LAB.get(k,MUT)}'>{k}: {v}</span>" for k,v in cnt.most_common())
        st.markdown(f"<div style='margin-bottom:8px'>{chips}</div>", unsafe_allow_html=True)
        rh=[]
        for t in trades:
            col=LAB.get(t["label"],MUT)
            amt=t.get("amount"); ac=cls(amt) if isinstance(amt,(int,float)) else ""
            pnl=t.get("_pnl"); entry=t.get("_entry"); ret=t.get("_ret")
            rh.append("<tr>"
                f"<td>{t['date']}</td><td class='tk'>{t['ticker']}</td>"
                f"<td style='text-align:left'><span class='pill' style='background:{col}22;color:{col}'>{t['label']}</span></td>"
                f"<td>{t['shares']:,.4f}</td>"
                f"<td>{money(t['price'],2) if isinstance(t.get('price'),(int,float)) else DASH}</td>"
                f"<td class='{ac}'>{money(amt,2) if isinstance(amt,(int,float)) else DASH}</td>"
                f"<td>{money(entry,2) if entry is not None else DASH}</td>"
                f"<td class='{cls(pnl) if pnl is not None else ''}'>{money(pnl,2) if pnl is not None else DASH}</td>"
                f"<td class='{cls(ret) if ret is not None else ''}'>{pctf(ret) if ret is not None else DASH}</td></tr>")
        st.markdown(term_table(["Date","Ticker","Action","Shares","Price","Amount","Cost Basis","P&L ($)","P&L %"],rh,"act"), unsafe_allow_html=True)
        st.caption("One line per trade, newest first; cost basis and realized P&L shown on closing trades "
                   "(avg-cost matching over the full log, account inception Jan 2024; reinvest fractions excluded, gross of fees). "
                   "Buy = new position - Addition = added to existing - Trim = partial sell - Sell = full exit - Short = short sale - Cover = short buyback.")

st.markdown(f"<hr><div class='mono' style='color:{MUT};text-align:center'>&gt; session.active &nbsp;.&nbsp; PORTFOLIO TERMINAL &nbsp;.&nbsp; {datetime.date.today().isoformat()} &nbsp;|&nbsp; not financial advice</div>", unsafe_allow_html=True)
