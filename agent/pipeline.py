"""One decision pipeline for a whole scan.

CLI and MCP both call run_pipeline; there is no second copy of the
stage order to drift. Per market: strategy.decide (price -> venue
calibration -> crowding -> fundamentals -> news state -> contrarian
-> model probability -> sizing -> guards). Per scan, afterwards:
correlation-group cap, basket cap, daily-loss cap, strongest edge
first. Paper only; execution/ledger stay with the caller.
"""
from .exits import take_profit_due, unrealised_profit_pct
from .fundamentals import news_decision_from_context
from .ledger import daily_loss_state
from .strategy import (apply_basket_cap, apply_correlation_cap,
                       apply_daily_loss_cap, decide)


def run_pipeline(markets, risk, modifier=None, orientation=0, crowd=None,
                 phase="none", surprise_sign=0, news_context=None,
                 news_now=None, ledger_path=None):
    """Decisions for `markets` under RiskLimits `risk`, sorted by edge.

    news_context (from fundamentals.news_context_from_inputs) makes
    the news state machine authoritative per market and supersedes
    the legacy crowd/phase contrarian assessment. The caller strips
    news_events from the modifier in that case so the news shift is
    counted once. ledger_path feeds the daily-loss cap; without it
    only this scan's stake counts.
    """
    decisions = []
    for m in markets:
        news_decision = None
        if news_context is not None:
            news_decision = news_decision_from_context(
                news_context, m.yes_price,
                price_change_24h=m.price_change_24h,
                orientation=orientation, now=news_now)
        decisions.append(decide(
            m, bankroll=risk.bankroll, min_edge=risk.min_edge,
            max_stake_pct=risk.max_stake_pct,
            min_liquidity=risk.min_liquidity, max_spread=risk.max_spread,
            min_probability=risk.min_probability,
            max_probability=risk.max_probability,
            fundamentals=modifier, orientation=orientation,
            crowd=crowd, phase=phase, surprise_sign=surprise_sign,
            news_decision=news_decision,
            active_mode=getattr(risk, 'active_mode', True)))
    decisions.sort(key=lambda d: d.edge, reverse=True)
    apply_correlation_cap(decisions, risk.bankroll,
                          risk.max_group_exposure_pct)
    apply_basket_cap(decisions, risk.bankroll,
                     risk.max_total_exposure_pct)
    realized_today, committed_today = (daily_loss_state(ledger_path)
                                       if ledger_path else (0.0, 0.0))
    apply_daily_loss_cap(decisions, risk.bankroll,
                         risk.max_daily_loss_pct,
                         realized_pnl_today=realized_today,
                         committed_stake_today=committed_today)
    return decisions


def check_take_profits(positions, prices, risk):
    """Paper take-profit exits for open positions at a scan boundary.

    positions: iterable of dicts with symbol/market_id, entry_price,
    stake. prices: {symbol: current_price}. Returns one dict per
    position due for exit at +risk.profit_target_pct of stake
    (user-set 5%), with unrealised profit fraction; positions with
    no valid current price are left open, never guessed closed.
    Paper only: the caller records the exit, nothing is ordered.
    """
    exits = []
    for pos in positions:
        symbol = pos.get("symbol") or pos.get("market_id")
        price = prices.get(symbol)
        if price is None:
            continue
        if take_profit_due(pos["entry_price"], price,
                           risk.profit_target_pct):
            exits.append({
                "symbol": symbol, "action": "PAPER_TAKE_PROFIT",
                "stake": pos.get("stake"), "entry_price": pos["entry_price"],
                "exit_price": price,
                "unrealised_profit_pct": round(
                    unrealised_profit_pct(pos["entry_price"], price), 6),
                "reason_codes": ["PROFIT_TARGET"]})
    return exits
