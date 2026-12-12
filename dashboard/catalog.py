# author: Claude Opus 5.5, Claude Fable 5.2
# hypothesis: n/a (tooling) - index strategies, results, research notes and data for the dashboard
# version: 1.2.0

"""Discovery of project files and statistics for engine result JSON."""

import ast
from collections import OrderedDict
import json
import math
from pathlib import Path
import re
import threading

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_DIRS = ("strategies", "strategies/tests", "scripts")
DATA_DIRS = ("data", "dat", "examples")
RESULTS_DIR = "results"
RESEARCH_DIR = "trading-research-findings"
SKIP_STRATEGY_FILES = {"__init__.py", "base.py"}
HEADER_KEYS = ("author", "hypothesis", "version", "title", "updated by", "date")


class PathError(ValueError):
    pass


def resolve_project_path(relative, *, must_exist=True):
    """Resolve a user-supplied path and refuse anything outside the project."""
    if not relative or not isinstance(relative, str):
        raise PathError("Missing path.")
    path = (PROJECT_ROOT / relative).resolve()
    if path != PROJECT_ROOT and PROJECT_ROOT not in path.parents:
        raise PathError("Path is outside the project.")
    if must_exist and not path.exists():
        raise PathError(f"Not found: {relative}")
    return path


def rel(path):
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


def _finite(value):
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


# --------------------------------------------------------------------------- symbols

def normalize_symbol(raw):
    text = re.sub(r"[^A-Za-z0-9]", "", str(raw or "")).upper()
    return text or None


_SYMBOL_STOP = re.compile(r"^(binance|bybit|okx|spot|perp|m\d+|h\d+|d\d+|\d{4}.*|jan.*|ohlcv|test|sample)$", re.I)


def symbol_from_filename(path):
    stem = Path(path).stem
    parts = []
    for token in re.split(r"[_\-.]", stem):
        if not token or _SYMBOL_STOP.match(token):
            break
        parts.append(token)
    return normalize_symbol("".join(parts))


def symbol_from_csv(path):
    """Use a ``symbol`` column if present, else the filename."""
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            header = [h.strip().lower() for h in file.readline().split(",")]
            first = file.readline().strip().split(",")
        if "symbol" in header:
            index = header.index("symbol")
            if index < len(first) and first[index].strip():
                return normalize_symbol(first[index])
    except OSError:
        pass
    return symbol_from_filename(path)


def symbol_from_text(text):
    lowered = str(text).lower()
    for needle, symbol in (("btc", "BTCUSDT"), ("eth", "ETHUSDT"), ("nasdaq", "NASDAQFUTURES"),
                           ("nq", "NASDAQFUTURES")):
        if needle in lowered:
            return symbol
    return None


# --------------------------------------------------------------------------- data files

def list_data_files():
    files = []
    for directory in DATA_DIRS:
        base = PROJECT_ROOT / directory
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*.csv")):
            try:
                with open(path, encoding="utf-8", errors="replace") as file:
                    header = file.readline().strip().lower()
            except OSError:
                continue
            if "open" not in header or "close" not in header:
                continue
            files.append({"path": rel(path), "symbol": symbol_from_csv(path),
                          "sizeMb": round(path.stat().st_size / 1e6, 2)})
    return files


# --------------------------------------------------------------------------- strategies

def parse_header(source):
    header = {}
    for line in source.splitlines():
        stripped = line.strip()
        if stripped.startswith("#!") or not stripped:
            continue
        if not stripped.startswith("#"):
            break
        match = re.match(r"#\s*([A-Za-z ]+?)\s*:\s*(.+)$", stripped)
        if match and match.group(1).strip().lower() in HEADER_KEYS:
            header[match.group(1).strip().lower()] = match.group(2).strip()
    return header


def _literal(node):
    try:
        value = ast.literal_eval(node)
    except Exception:
        return ast.unparse(node)
    if isinstance(value, (set, frozenset, tuple)):
        return sorted(value, key=str) if isinstance(value, (set, frozenset)) else list(value)
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value


def _class_params(node):
    params = OrderedDict()
    for statement in node.body:
        targets = []
        if isinstance(statement, ast.Assign):
            targets = [t.id for t in statement.targets if isinstance(t, ast.Name)]
            value = statement.value
        elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name) and statement.value:
            targets = [statement.target.id]
            value = statement.value
        for name in targets:
            if name.isupper():
                params[name] = _literal(value)
        if isinstance(statement, ast.Expr) and isinstance(getattr(statement, "value", None), ast.Call):
            continue
    return params


def _find_hypothesis_doc(text):
    if not text:
        return None
    match = re.search(r"([\w./\-]+\.md)", text)
    if not match:
        return None
    try:
        path = resolve_project_path(match.group(1))
    except PathError:
        return None
    return rel(path)


def parse_strategy_file(path):
    source = Path(path).read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(source)
    header = parse_header(source)
    classes = OrderedDict()
    alias = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = [ast.unparse(base) for base in node.bases]
            methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            classes[node.name] = {"name": node.name, "bases": bases, "doc": ast.get_docstring(node) or "",
                                  "ownParams": _class_params(node), "hasUpdate": "update" in methods,
                                  "line": node.lineno}
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "Strategy" and isinstance(node.value, ast.Name):
                    alias = node.value.id

    def is_strategy(name, seen=()):
        info = classes.get(name)
        if info is None:
            return name in ("BaseStrategy",)
        if info["hasUpdate"]:
            return True
        return any(is_strategy(base.split(".")[-1], seen + (name,)) for base in info["bases"]
                   if base.split(".")[-1] not in seen)

    def effective_params(name, seen=()):
        info = classes.get(name)
        if info is None:
            return OrderedDict()
        merged = OrderedDict()
        for base in reversed(info["bases"]):
            base_name = base.split(".")[-1]
            if base_name not in seen:
                merged.update(effective_params(base_name, seen + (name,)))
        merged.update(info["ownParams"])
        return merged

    strategy_classes = []
    for name, info in classes.items():
        if not is_strategy(name):
            continue
        strategy_classes.append({**info, "params": effective_params(name)})
    exported = alias or ("Strategy" if "Strategy" in classes else None)
    if not strategy_classes:
        return None
    hypothesis = header.get("hypothesis", "")
    return {
        "path": rel(path),
        "name": Path(path).stem,
        "header": header,
        "docstring": ast.get_docstring(tree) or "",
        "hypothesisDoc": _find_hypothesis_doc(hypothesis) or _find_hypothesis_doc(ast.get_docstring(tree) or ""),
        "exported": exported,
        "classes": strategy_classes,
        "source": source,
        "headerComplete": all(key in header for key in ("author", "hypothesis", "version")),
    }


def list_strategies():
    strategies = []
    for directory in STRATEGY_DIRS:
        base = PROJECT_ROOT / directory
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*.py")):
            if path.name in SKIP_STRATEGY_FILES or path.name.startswith("test_"):
                continue
            try:
                info = parse_strategy_file(path)
            except (SyntaxError, OSError, UnicodeDecodeError) as error:
                strategies.append({"path": rel(path), "name": path.stem, "error": str(error), "classes": []})
                continue
            if info:
                info["local"] = directory == "strategies/tests"
                strategies.append(info)
    return strategies


# --------------------------------------------------------------------------- research notes

def list_research():
    base = PROJECT_ROOT / RESEARCH_DIR
    notes = []
    if not base.is_dir():
        return notes
    for path in sorted(base.rglob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        title = next((line.lstrip("# ").strip() for line in text.splitlines() if line.startswith("#")), path.stem)
        relative = path.relative_to(base)
        group = relative.parts[0] if len(relative.parts) > 1 else "General"
        notes.append({"path": rel(path), "title": title, "group": group})
    return notes


def search_research(query, snippet_radius=70):
    """Notes containing every whitespace-separated term, best match first.

    Matching is case-insensitive over the title, the file path and the body.
    """
    terms = [term for term in (query or "").lower().split() if term][:8]
    if not terms:
        return []
    hits = []
    for note in list_research():
        text = (PROJECT_ROOT / note["path"]).read_text(encoding="utf-8", errors="replace")
        body, heading = text.lower(), f'{note["title"]} {note["path"]}'.lower()
        if not all(term in body or term in heading for term in terms):
            continue
        positions = [body.find(term) for term in terms if term in body]
        snippet = ""
        if positions:
            at = min(positions)
            start, end = max(0, at - snippet_radius), min(len(text), at + snippet_radius)
            snippet = ("…" if start else "") + " ".join(text[start:end].split()) + ("…" if end < len(text) else "")
        hits.append({**note, "count": sum(body.count(term) for term in terms), "snippet": snippet,
                     "inTitle": all(term in heading for term in terms)})
    hits.sort(key=lambda hit: (not hit["inTitle"], -hit["count"], hit["path"]))
    return hits


# --------------------------------------------------------------------------- results

def _is_engine_result(data):
    return (isinstance(data, dict) and isinstance(data.get("backtest"), dict)
            and "report" in data["backtest"] and isinstance(data.get("trade"), dict))


_result_cache = {}
_cache_lock = threading.Lock()


def load_result(path):
    path = Path(path)
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    with _cache_lock:
        cached = _result_cache.get(str(path))
        if cached and cached[0] == key:
            return cached[1]
    with path.open(encoding="utf-8") as file:
        data = json.load(file)
    with _cache_lock:
        _result_cache[str(path)] = (key, data)
    return data


def result_symbol(path, metadata):
    if metadata.get("symbol"):
        return normalize_symbol(metadata["symbol"])
    data_path = metadata.get("data")
    if data_path:
        candidate = Path(data_path)
        if not candidate.is_absolute():
            candidate = PROJECT_ROOT / candidate
        if candidate.is_file():
            return symbol_from_csv(candidate)
        return symbol_from_filename(candidate) or "UNKNOWN"
    return symbol_from_text(rel(path)) or "UNKNOWN"


def _summary(path, data):
    backtest = data["backtest"]
    metadata = backtest.get("metadata") or {}
    report = backtest.get("report") or {}
    curve = backtest.get("equityCurve") or []
    strategy = metadata.get("strategy")
    strategy_class = metadata.get("strategyClass")
    label = Path(strategy).stem if strategy else Path(path).stem
    if strategy_class:
        label = f"{label}:{strategy_class}"
    config = metadata.get("config") or {}
    return {
        "path": rel(path),
        "name": Path(path).stem,
        "label": label,
        "symbol": result_symbol(path, metadata),
        "strategy": strategy,
        "strategyClass": strategy_class,
        "timeframe": metadata.get("timeframe"),
        "data": metadata.get("data"),
        "start": curve[0]["time"] if curve else None,
        "end": curve[-1]["time"] if curve else None,
        "commission": config.get("commission"),
        "slippage": config.get("slippage"),
        "sizing": config.get("entry_equity_fraction"),
        "hasMetadata": bool(metadata),
        "modified": Path(path).stat().st_mtime,
        "report": report,
    }


def list_results():
    base = PROJECT_ROOT / RESULTS_DIR
    engine_results, other = [], []
    if not base.is_dir():
        return {"results": engine_results, "other": other}
    for path in sorted(base.rglob("*.json")):
        try:
            data = load_result(path)
        except (OSError, ValueError):
            other.append({"path": rel(path), "name": path.stem, "error": "unreadable"})
            continue
        if _is_engine_result(data):
            engine_results.append(_summary(path, data))
        else:
            keys = list(data.keys())[:8] if isinstance(data, dict) else [f"list[{len(data)}]"]
            other.append({"path": rel(path), "name": path.stem, "keys": keys})
    return {"results": engine_results, "other": other}


def downsample(times, values, target=1500):
    """Keep the min and max of each bucket so drawdowns and peaks survive."""
    n = len(times)
    if n <= target:
        return [[int(t), _finite(v)] for t, v in zip(times, values)]
    bucket = math.ceil(n / (target / 2))
    out = []
    for start in range(0, n, bucket):
        stop = min(start + bucket, n)
        chunk = values[start:stop]
        low = start + min(range(stop - start), key=chunk.__getitem__)
        high = start + max(range(stop - start), key=chunk.__getitem__)
        for index in sorted({low, high}):
            out.append([int(times[index]), _finite(values[index])])
    if out[-1][0] != int(times[-1]):
        out.append([int(times[-1]), _finite(values[-1])])
    return out


def _max_streak(flags, wanted):
    best = current = 0
    for flag in flags:
        current = current + 1 if flag == wanted else 0
        best = max(best, current)
    return best


def compute_stats(data):
    """Derived statistics from an engine result (report fields are kept as-is)."""
    backtest, trade = data["backtest"], data["trade"]
    report = dict(backtest.get("report") or {})
    initial = float(report.get("initial_balance") or trade.get("initialBalance") or 0.0)
    positions = trade.get("finishedPositions") or []
    fills = trade.get("tradeHistory") or []
    curve = backtest.get("equityCurve") or []
    stats = {}

    pnls = [float(p.get("pnl", 0.0)) for p in positions]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    gross_win, gross_loss = sum(wins), -sum(losses)
    holds = [(p["closeTime"] - p["openTime"]) for p in positions if p.get("closeTime") and p.get("openTime")]
    win_holds = [(p["closeTime"] - p["openTime"]) for p in positions
                 if p.get("closeTime") and p.get("openTime") and float(p.get("pnl", 0.0)) > 0]
    loss_holds = [(p["closeTime"] - p["openTime"]) for p in positions
                  if p.get("closeTime") and p.get("openTime") and float(p.get("pnl", 0.0)) < 0]
    stats["trades"] = {
        "count": len(pnls),
        "netPnl": sum(pnls),
        "grossProfit": gross_win,
        "grossLoss": gross_loss,
        "profitFactor": gross_win / gross_loss if gross_loss else (None if not gross_win else "inf"),
        "avgTrade": sum(pnls) / len(pnls) if pnls else None,
        "avgWin": gross_win / len(wins) if wins else None,
        "avgLoss": -gross_loss / len(losses) if losses else None,
        "payoffRatio": (gross_win / len(wins)) / (gross_loss / len(losses)) if wins and losses else None,
        "largestWin": max(pnls) if pnls else None,
        "largestLoss": min(pnls) if pnls else None,
        "maxConsecutiveWins": _max_streak([p > 0 for p in pnls], True),
        "maxConsecutiveLosses": _max_streak([p < 0 for p in pnls], True),
        "avgHoldSeconds": sum(holds) / len(holds) if holds else None,
        "avgWinHoldSeconds": sum(win_holds) / len(win_holds) if win_holds else None,
        "avgLossHoldSeconds": sum(loss_holds) / len(loss_holds) if loss_holds else None,
        "longs": sum(1 for p in positions if p.get("type") == "long"),
        "shorts": sum(1 for p in positions if p.get("type") == "short"),
        "longPnl": sum(float(p.get("pnl", 0)) for p in positions if p.get("type") == "long"),
        "shortPnl": sum(float(p.get("pnl", 0)) for p in positions if p.get("type") == "short"),
        "totalFees": sum(float(f.get("fee") or 0.0) for f in fills),
        "grossPnl": sum(float(p.get("grossPnl", 0.0)) for p in positions),
        "exitReasons": {},
    }
    for p in positions:
        reason = p.get("exitReason") or "signal"
        stats["trades"]["exitReasons"][reason] = stats["trades"]["exitReasons"].get(reason, 0) + 1

    series_out = {"equity": [], "drawdown": [], "pnlHistogram": [], "cumulativePnl": []}
    monthly = []
    if curve:
        times = [int(point["time"]) for point in curve]
        equity = [float(point["equity"]) for point in curve]
        peak, drawdowns = initial or equity[0], []
        longest, current_start = 0, None
        for t, value in zip(times, equity):
            if value >= peak:
                peak = value
                if current_start is not None:
                    longest = max(longest, t - current_start)
                current_start = None
            elif current_start is None:
                current_start = t
            drawdowns.append(-(peak - value) / peak * 100 if peak else 0.0)
        if current_start is not None:
            longest = max(longest, times[-1] - current_start)
        series_out["equity"] = downsample(times, equity)
        series_out["drawdown"] = downsample(times, drawdowns)

        index = pd.to_datetime(pd.Series(times), unit="s", utc=True)
        eq = pd.Series(equity, index=index)
        daily = eq.resample("1D").last().dropna()
        start_equity = initial or equity[0]
        daily_returns = pd.concat([pd.Series([start_equity], index=[daily.index[0] - pd.Timedelta(days=1)]),
                                   daily]).pct_change().dropna()
        days = max((times[-1] - times[0]) / 86400.0, 1e-9)
        final = equity[-1]
        years = days / 365.25
        cagr = (final / start_equity) ** (1 / years) - 1 if start_equity > 0 and final > 0 and years > 0 else None
        std = daily_returns.std()
        downside = daily_returns[daily_returns < 0].std()
        mean = daily_returns.mean()
        # Crypto trades every day; use 365. The choice is shown in the UI.
        sharpe = mean / std * math.sqrt(365) if std and std > 0 else None
        sortino = mean / downside * math.sqrt(365) if downside and downside > 0 else None
        max_dd = report.get("max_drawdown_percent")
        exposure_seconds = sum(holds)
        stats["equity"] = {
            "start": times[0], "end": times[-1], "days": days,
            "cagrPercent": cagr * 100 if cagr is not None else None,
            "annualVolPercent": std * math.sqrt(365) * 100 if std == std else None,
            "sharpe": sharpe, "sortino": sortino,
            "calmar": (cagr * 100 / max_dd) if cagr is not None and max_dd else None,
            "longestDrawdownDays": longest / 86400.0,
            "exposurePercent": exposure_seconds / (times[-1] - times[0]) * 100 if times[-1] > times[0] else None,
            "bestDayPercent": daily_returns.max() * 100 if len(daily_returns) else None,
            "worstDayPercent": daily_returns.min() * 100 if len(daily_returns) else None,
            "positiveDaysPercent": (daily_returns > 0).mean() * 100 if len(daily_returns) else None,
        }
        # "trades" counts closes in the month (sums to the total); "activeTrades" counts
        # positions open at any moment of the month (a long trade counts in every month it spans).
        closed_by_month, active_by_month, active_by_year = {}, {}, {}
        for p in positions:
            if not (p.get("openTime") and p.get("closeTime")):
                continue
            opened = pd.Timestamp(int(p["openTime"]), unit="s", tz="UTC")
            closed = pd.Timestamp(int(p["closeTime"]), unit="s", tz="UTC")
            key = closed.strftime("%Y-%m")
            closed_by_month[key] = closed_by_month.get(key, 0) + 1
            for period in pd.period_range(opened.tz_localize(None).to_period("M"),
                                          closed.tz_localize(None).to_period("M"), freq="M"):
                active_by_month[str(period)] = active_by_month.get(str(period), 0) + 1
            for year in range(opened.year, closed.year + 1):
                active_by_year[str(year)] = active_by_year.get(str(year), 0) + 1
        month_end = eq.resample("ME").last().dropna()
        previous = start_equity
        for stamp, value in month_end.items():
            key = stamp.strftime("%Y-%m")
            monthly.append({"month": key, "returnPercent": (value / previous - 1) * 100,
                            "pnl": value - previous,
                            "trades": closed_by_month.get(key, 0),
                            "activeTrades": active_by_month.get(key, 0)})
            previous = value
        stats["activeTradesByYear"] = active_by_year

    cumulative, running = [], 0.0
    for p in positions:
        running += float(p.get("pnl", 0.0))
        cumulative.append([int(p.get("closeTime") or 0), running])
    series_out["cumulativePnl"] = cumulative
    series_out["tradePnls"] = pnls

    return {"report": report, "stats": _clean(stats), "monthly": _clean(monthly), "series": _clean(series_out)}


def _clean(value):
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if hasattr(value, "item"):
        return _clean(value.item())
    return value


def result_detail(path):
    data = load_result(path)
    if not _is_engine_result(data):
        raise PathError("Not an engine result JSON.")
    detail = compute_stats(data)
    detail["summary"] = _summary(path, data)
    detail["metadata"] = data["backtest"].get("metadata") or {}
    detail["positions"] = data["trade"].get("finishedPositions") or []
    detail["fills"] = (data["trade"].get("tradeHistory") or [])[:5000]
    detail["fillCount"] = len(data["trade"].get("tradeHistory") or [])
    detail["rejected"] = data["trade"].get("rejectedOrders") or []
    return detail


# --------------------------------------------------------------------------- benchmarks

SP500_DAILY = "data/spx_daily_yahoo.csv"
_sp500_cache = {}


def _sp500_daily():
    """Daily S&P 500 closes as (times, price close, total-return close)."""
    path = PROJECT_ROOT / SP500_DAILY
    key = path.stat().st_mtime_ns
    if _sp500_cache.get("key") != key:
        frame = pd.read_csv(path, parse_dates=["date"]).dropna(subset=["close"]).sort_values("date")
        times = frame["date"].dt.tz_localize("UTC").astype("datetime64[s, UTC]").astype("int64")  # 00:00 UTC of each session
        total = frame["total_return_close"] if "total_return_close" in frame else pd.Series(float("nan"), index=frame.index)
        _sp500_cache.update(key=key, value=(times.to_numpy(), frame["close"].to_numpy(float), total.to_numpy(float)))
    return _sp500_cache["value"]


def _benchmark(name, base, times, closes, strategy_return, strategy_drawdown, note=None):
    """Buy-and-hold statistics for one unlevered unit bought at ``base`` and marked at ``closes``."""
    peak, max_dd, drawdowns = base, 0.0, []
    for value in closes:
        peak = max(peak, value)
        drawdowns.append(-(peak - value) / peak * 100)
        max_dd = max(max_dd, (peak - value) / peak * 100)
    total = (closes[-1] / base - 1) * 100
    index = pd.to_datetime(pd.Series(times), unit="s", utc=True)
    # Shift by one second so a bar stamped exactly at midnight belongs to the month it closes.
    month_end = pd.Series(closes, index=index - pd.Timedelta(seconds=1)).resample("ME").last().dropna()
    monthly, previous = {}, base
    for stamp, value in month_end.items():
        monthly[stamp.strftime("%Y-%m")] = (value / previous - 1) * 100
        previous = value
    return _clean({
        "name": name, "note": note, "start": int(times[0]), "end": int(times[-1]),
        "returnPercent": total, "maxDrawdownPercent": max_dd,
        "returnDiff": strategy_return - total if strategy_return is not None else None,
        "drawdownDiff": strategy_drawdown - max_dd if strategy_drawdown is not None else None,
        "monthly": monthly,
        "equityIndex": downsample(times, [value / base for value in closes]),
    })


def result_benchmarks(path):
    """S&P 500 and asset buy-and-hold over the span of a result, for reference next to the strategy."""
    import numpy as np

    data = load_result(path)
    if not _is_engine_result(data):
        raise PathError("Not an engine result JSON.")
    backtest = data["backtest"]
    curve = backtest.get("equityCurve") or []
    out = {"sp500": None, "buyHold": None, "errors": {}}
    if len(curve) < 2:
        return out
    start, end = int(curve[0]["time"]), int(curve[-1]["time"])
    report = backtest.get("report") or {}
    strategy_return = _finite(report.get("total_return_percent"))
    strategy_drawdown = _finite(report.get("max_drawdown_percent"))
    metadata = backtest.get("metadata") or {}

    try:
        times, close, total = _sp500_daily()
        # Matched by calendar day: entry at the last close before the backtest's first day, exit at the
        # close of its last day.
        lo = int(np.searchsorted(times, start - start % 86400, "left")) - 1
        hi = int(np.searchsorted(times, end, "right"))
        if lo < 0 or hi - lo < 2:
            raise ValueError("No S&P 500 data for this period.")
        use_total = bool(np.isfinite(total[lo:hi]).all())
        values = (total if use_total else close)[lo:hi]
        note = "total return (dividends reinvested)" if use_total else "price index (no dividends)"
        if end - times[hi - 1] > 5 * 86400:
            note += f"; data ends {pd.Timestamp(int(times[hi - 1]), unit='s').date()}"
        # Sessions are stamped 20:00 UTC, about the New York close.
        out["sp500"] = _benchmark("S&P 500", float(values[0]), [int(t) + 72000 for t in times[lo + 1:hi]],
                                  [float(v) for v in values[1:]], strategy_return, strategy_drawdown, note)
    except (OSError, ValueError, KeyError) as error:
        out["errors"]["sp500"] = str(error)

    try:
        if not metadata.get("data"):
            raise ValueError("Result has no data file in its metadata.")
        config = metadata.get("config") or {}
        times, values = load_candles(metadata["data"], metadata.get("timeframe") or None,
                                     source_timeframe=config.get("source_timeframe") or None,
                                     timestamp_unit=metadata.get("timestampUnit") or config.get("timestamp_unit") or None)
        lo = int(np.searchsorted(times, start, "left"))
        hi = int(np.searchsorted(times, end, "right"))
        if hi - lo < 2:
            raise ValueError("The data file does not cover this result.")
        # Bought at the first bar's open, marked at every close, no costs and no leverage.
        bar = int(times[lo + 1] - times[lo])
        out["buyHold"] = _benchmark(f"Buy & hold {result_symbol(path, metadata)}", float(values[lo, 0]),
                                    [int(t) + bar for t in times[lo:hi]], [float(v) for v in values[lo:hi, 3]],
                                    strategy_return, strategy_drawdown, "1x, no costs")
    except Exception as error:  # a missing or unreadable data file must not break the result page
        out["errors"]["buyHold"] = str(error)
    return out


# --------------------------------------------------------------------------- candles

_candle_cache = OrderedDict()
_candle_lock = threading.Lock()


def load_candles(data_path, timeframe=None, source_timeframe=None, timestamp_unit=None):
    from engine.data_loader import DataLoader

    path = resolve_project_path(data_path)
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, timeframe or "", source_timeframe or "", timestamp_unit or "")
    with _candle_lock:
        if key in _candle_cache:
            _candle_cache.move_to_end(key)
            return _candle_cache[key]
    loader = DataLoader(str(path), timeframe or None, source_timeframe=source_timeframe,
                        timestamp_unit=timestamp_unit)
    frame = loader.data[["open", "high", "low", "close", "volume"]]
    times = (frame.index.as_unit("ns").asi8 // 10**9).astype("int64")
    with _candle_lock:
        _candle_cache[key] = (times, frame.to_numpy())
        while len(_candle_cache) > 3:
            _candle_cache.popitem(last=False)
    return _candle_cache[key]


def candle_window(data_path, timeframe=None, start=None, end=None, max_bars=1200, **kwargs):
    import numpy as np

    times, values = load_candles(data_path, timeframe, **kwargs)
    lo = int(np.searchsorted(times, start, "left")) if start is not None else 0
    hi = int(np.searchsorted(times, end, "right")) if end is not None else len(times)
    times, values = times[lo:hi], values[lo:hi]
    n = len(times)
    step = max(1, math.ceil(n / max_bars))
    bars = []
    for i in range(0, n, step):
        chunk = values[i:i + step]
        bars.append([int(times[i]), float(chunk[0, 0]), float(chunk[:, 1].max()), float(chunk[:, 2].min()),
                     float(chunk[-1, 3]), float(chunk[:, 4].sum())])
    return {"bars": bars, "step": step, "total": n}
