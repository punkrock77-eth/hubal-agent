"""Read-only public venue clients. No keys, no orders, ever.

Security posture:
- HTTPS only, fixed host allowlist (URLs are built here, never from input)
- response size cap, timeout, minimum interval between requests per host
  (polite rate limiting; these are free public endpoints)
- every numeric field is validated; malformed rows are skipped, not trusted
"""
import json
import math
import time
import urllib.parse
import urllib.request

from .models import Market

ALLOWED_HOSTS = {
    "gamma-api.polymarket.com",
    "api.elections.kalshi.com",
    "api-testnet.predict.fun",
}
MAX_RESPONSE_BYTES = 5_000_000
MIN_REQUEST_INTERVAL = 0.5  # seconds, per host
_last_request = {}


def _get(url, timeout=20):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise ValueError(f"refusing non-allowlisted URL: {parts.scheme}://{parts.hostname}")
    wait = MIN_REQUEST_INTERVAL - (time.monotonic() - _last_request.get(parts.hostname, 0.0))
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "hubal-agent/0.2 (paper-only; read-only)",
                 "Accept-Encoding": "identity"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(MAX_RESPONSE_BYTES + 1)
    finally:
        _last_request[parts.hostname] = time.monotonic()
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("response too large; refusing to parse")
    return json.loads(body.decode("utf-8", errors="strict"))


def _clamp_limit(limit):
    return max(1, min(200, int(limit)))


def _num(value, default=None):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def _parse_json_field(v, default=None):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception:
            return default
    return v if v is not None else default


def _rows(payload, key=None):
    rows = payload.get(key, []) if key else payload
    return rows if isinstance(rows, list) else []


def polymarket_live(limit=50):
    url = "https://gamma-api.polymarket.com/markets?" + urllib.parse.urlencode(
        {"active": "true", "closed": "false", "order": "volume24hr",
         "ascending": "false", "limit": _clamp_limit(limit)})
    out = []
    for m in _rows(_get(url)):
        if not isinstance(m, dict):
            continue
        prices = _parse_json_field(m.get("outcomePrices"), [])
        if not isinstance(prices, list) or len(prices) < 2:
            continue
        yes, no = _num(prices[0]), _num(prices[1])
        if yes is None or no is None or not (0 <= yes <= 1 and 0 <= no <= 1):
            continue
        # Correlation group: neg-risk basket id if present, else the
        # parent event. Submarkets of one event move together.
        group = str(m.get("negRiskMarketID") or "")
        if not group:
            events = m.get("events")
            if isinstance(events, list) and events and isinstance(events[0], dict):
                group = str(events[0].get("slug") or events[0].get("id") or "")
        try:
            out.append(Market(
                "polymarket", str(m.get("id", "")), m.get("question", ""), yes, no,
                volume=_num(m.get("volume"), 0.0), liquidity=_num(m.get("liquidity"), 0.0),
                spread=_num(m.get("spread")), price_change_24h=_num(m.get("oneDayPriceChange"), 0.0),
                end_date=m.get("endDate"), group=group))
        except ValueError:
            continue
    return out


def polymarket_resolved(limit=100):
    """Closed markets: outcomePrices settle to 1/0, so entry price is NOT
    recoverable from Gamma alone. We record resolution only; backtest
    treats entry as unavailable unless caller supplies history."""
    url = "https://gamma-api.polymarket.com/markets?" + urllib.parse.urlencode(
        {"closed": "true", "order": "volume", "ascending": "false",
         "limit": _clamp_limit(limit)})
    out = []
    for m in _rows(_get(url)):
        if not isinstance(m, dict):
            continue
        prices = _parse_json_field(m.get("outcomePrices"), [])
        if not isinstance(prices, list) or len(prices) < 2:
            continue
        yes = _num(prices[0])
        if yes not in (0.0, 1.0):
            continue
        try:
            out.append(Market(
                "polymarket", str(m.get("id", "")), m.get("question", ""),
                yes_price=yes, volume=_num(m.get("volume"), 0.0),
                liquidity=_num(m.get("liquidity"), 0.0), end_date=m.get("endDate"),
                resolved_yes=(yes == 1.0), entry_yes_price=None))
        except ValueError:
            continue
    return out


def _kalshi_px(m, *keys):
    for k in keys:
        v = _num(m.get(k))
        if v is None:
            continue
        return v / 100.0 if v > 1 else v  # cents (legacy) or dollars (newer)
    return None


def kalshi_live(limit=50):
    url = "https://api.elections.kalshi.com/trade-api/v2/markets?" + urllib.parse.urlencode(
        {"status": "open", "limit": _clamp_limit(limit), "mve_filter": "exclude"})
    out = []
    for m in _rows(_get(url), "markets"):
        if not isinstance(m, dict):
            continue
        ask = _kalshi_px(m, "yes_ask_dollars", "yes_ask")
        bid = _kalshi_px(m, "yes_bid_dollars", "yes_bid")
        last = _kalshi_px(m, "last_price_dollars", "last_price")
        if ask is not None and bid is not None and 0 < bid <= ask < 1:
            yes, spread = (ask + bid) / 2.0, ask - bid  # mid as implied
        elif last is not None and 0 < last < 1:
            yes, spread = last, None
        else:
            continue
        liq = (_num(m.get("yes_ask_size_fp"), 0.0) or 0.0) + (_num(m.get("yes_bid_size_fp"), 0.0) or 0.0)
        try:
            out.append(Market(
                "kalshi", m.get("ticker", ""), m.get("title", ""), round(yes, 4),
                volume=_num(m.get("volume_fp") or m.get("volume"), 0.0),
                liquidity=liq, spread=spread, end_date=m.get("close_time"),
                group=str(m.get("event_ticker") or "")))
        except ValueError:
            continue
    return out


def kalshi_historical(limit=100):
    """Settled markets from historical tier (public, no auth per Kalshi docs).
    Entry price is the near-close last trade: a proxy, labelled as such."""
    url = "https://api.elections.kalshi.com/trade-api/v2/historical/markets?" + urllib.parse.urlencode(
        {"limit": _clamp_limit(limit), "mve_filter": "exclude"})
    out = []
    for m in _rows(_get(url), "markets"):
        if not isinstance(m, dict):
            continue
        result = str(m.get("result") or "").lower()
        if result not in ("yes", "no"):
            continue
        entry = _kalshi_px(m, "last_price_dollars", "last_price")
        if entry is not None and not 0 < entry < 1:
            entry = None
        try:
            out.append(Market(
                "kalshi", m.get("ticker", ""), m.get("title", ""),
                yes_price=1.0 if result == "yes" else 0.0,
                volume=_num(m.get("volume"), 0.0), end_date=m.get("close_time"),
                resolved_yes=(result == "yes"), entry_yes_price=entry))
        except ValueError:
            continue
    return out


def predict_status():
    """predict.fun (BNB Chain): mainnet API (api.predict.fun) requires an
    API key from the developer console, so no keyless mainnet history is
    available to backtest. The testnet API is public without a key; we
    only probe it for reachability. Testnet prices are not real-money
    history and are never used as backtest data."""
    try:
        data = _get("https://api-testnet.predict.fun/v1/markets?first=1")
        markets = data.get("data") or []
        return {"venue": "predict.fun", "network": "bnb-testnet",
                "reachable": bool(markets),
                "mainnet_api_key_required": True}
    except Exception as e:
        return {"venue": "predict.fun", "error": str(e)}


# Backwards-compatible alias.
predicted_status = predict_status
