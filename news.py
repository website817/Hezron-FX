"""Economic calendar filter. Load events from a CSV you maintain or a provider export.
CSV columns: time_utc, currency, impact (high|medium|low), title"""
import pandas as pd

HIGH_IMPACT_KEYWORDS = ("interest rate", "rate decision", "cpi", "inflation", "non-farm", "nfp",
                        "employment", "unemployment", "fomc", "ecb", "boe", "boj", "gdp", "central bank")

class NewsFilter:
    def __init__(self, events: pd.DataFrame | None = None, before_min=30, after_min=30):
        self.before = pd.Timedelta(minutes=before_min); self.after = pd.Timedelta(minutes=after_min)
        self.events = events if events is not None else pd.DataFrame(columns=["time_utc", "currency", "impact", "title"])
        if len(self.events):
            self.events = self.events.copy()
            self.events["time_utc"] = pd.to_datetime(self.events["time_utc"], utc=True)

    @staticmethod
    def from_csv(path, **kw): return NewsFilter(pd.read_csv(path), **kw)

    def is_high_risk(self, symbol, ts):
        if not len(self.events): return False, None
        ts = pd.Timestamp(ts); ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
        ccys = {symbol[:3], symbol[3:]} if symbol != "XAUUSD" else {"USD", "XAU"}
        e = self.events[self.events.currency.isin(ccys)]
        hit = e[(e.time_utc - self.before <= ts) & (ts <= e.time_utc + self.after) &
                ((e.impact.str.lower() == "high") | e.title.str.lower().apply(lambda t: any(k in t for k in HIGH_IMPACT_KEYWORDS)))]
        return (len(hit) > 0), (hit.iloc[0].title if len(hit) else None)
