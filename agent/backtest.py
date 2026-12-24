"""Backtest on resolved markets with a known entry price.

Honesty rule: if entry price is unavailable (e.g. Polymarket Gamma closed
markets only show settled 1/0), the market is counted as unusable, never
backfilled with invented prices. Synthetic sample data is labelled as such.
"""
from .strategy import decide

def run_backtest(markets, bankroll=1000.0, **kw):
    equity=bankroll; peak=bankroll; max_dd=0.0
    trades=wins=0; pnl=0.0; usable=unusable=0
    calib=[]  # (fair, outcome) for Brier score
    curve=[equity]
    for m in markets:
        if m.resolved_yes is None or m.entry_yes_price is None or not (0<m.entry_yes_price<1):
            unusable+=1; continue
        usable+=1
        # Reconstruct market as it looked at entry (no outcome leakage)
        from .models import Market
        entry=Market(m.venue,m.market_id,m.question,m.entry_yes_price,
                     volume=max(m.volume,100000),liquidity=max(m.liquidity,100000),
                     spread=m.spread,price_change_24h=m.price_change_24h)
        d=decide(entry,bankroll=equity,**kw)
        outcome_yes=1.0 if m.resolved_yes else 0.0
        calib.append((d.fair if d.side=="YES" else 1-d.fair, outcome_yes))
        if d.action!="PAPER_BUY": continue
        won=(d.side=="YES")==m.resolved_yes
        shares=d.stake/d.implied if d.implied>0 else 0
        trade_pnl=(shares-d.stake) if won else -d.stake
        equity+=trade_pnl; pnl+=trade_pnl; trades+=1; wins+=int(won)
        peak=max(peak,equity); max_dd=max(max_dd,(peak-equity)/peak if peak else 0)
        curve.append(round(equity,2))
    brier=(sum((f-o)**2 for f,o in calib)/len(calib)) if calib else None
    return {"venue": markets[0].venue if markets else "none",
            "markets_seen":len(markets),"usable":usable,"unusable_no_entry_price":unusable,
            "trades":trades,"wins":wins,
            "win_rate":round(wins/trades,4) if trades else None,
            "pnl":round(pnl,2),"final_equity":round(equity,2),
            "max_drawdown_pct":round(max_dd*100,2),
            "brier_score":round(brier,4) if brier is not None else None,
            "equity_curve":curve}
