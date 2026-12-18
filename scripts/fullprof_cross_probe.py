#!/usr/bin/env python3
"""Cross-MCP group-level subsidiary/affiliate risk contagion & commercial synergy probe for full-profile-skill.

Probes top subsidiaries/affiliates via:
  - enterprise-risk-mcp-server (`enterprise_risk_insight_score`, `risk_insight_litigation_risk_profile`)
  - bidding-mcp-server (`bid_bigdata_bidding_info`)
to detect group-level risk contagion and cross-subsidiary bidding synergy.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
import time
import pathlib
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence

from mcp_server_wrapper import local_stdio_env


_SERVER_MAP = {
    "enterprise-risk": ("ENTERPRISE_RISK", "enterprise-risk-mcp-server"),
    "bidding": ("BIDDING", "bidding-mcp-server"),
}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT")
    if env_root:
        p = pathlib.Path(env_root).expanduser()
        if p.exists():
            return p
    here = pathlib.Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "handaas-mcp-server"
        if cand.is_dir():
            return cand
    return None


def _get_connection(domain: str) -> Optional[Dict[str, str]]:
    prefix, server_dir = _SERVER_MAP[domain]
    url = os.environ.get(f"{prefix}_MCP_URL", "").strip()
    tok = os.environ.get(f"{prefix}_MCP_TOKEN", "").strip()
    if url:
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / server_dir / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
    return None


def _sys_exec() -> str:
    py = os.environ.get("HANDAAS_MCP_PYTHON", "").strip()
    if py:
        return py
    repo_root = _find_repo_root()
    if repo_root:
        venv_py = repo_root / "mcp_env" / "bin" / "python"
        if venv_py.is_file():
            return str(venv_py)
    return sys.executable or "python3"


def _plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return _plain(obj.model_dump())
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    return obj


def _extract_result(res: Any) -> Any:
    raw = _plain(res)
    if isinstance(raw, dict):
        sc = raw.get("structuredContent")
        if sc is not None:
            return sc
        for blk in raw.get("content") or []:
            if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                txt = blk["text"].strip()
                try:
                    return json.loads(txt)
                except Exception:
                    return {"text": txt}
    return raw


def _as_result(raw: Any) -> Any:
    if isinstance(raw, dict) and isinstance(raw.get("result"), (dict, list)):
        return raw["result"]
    return raw


def _is_err(res: Any) -> bool:
    return isinstance(res, dict) and "_error" in res


def _text(v: Any, limit: int = 0) -> str:
    if v in (None, "", [], {}):
        return ""
    if isinstance(v, Mapping):
        for k in ("value", "second", "first", "name"):
            if v.get(k) not in (None, ""):
                return _text(v.get(k), limit=limit)
        return ""
    s = " ".join(str(v).split())
    return s[:limit] if limit and len(s) > limit else s


def _int_val(v: Any) -> Optional[int]:
    if v in (None, "", "-", "—", []) or isinstance(v, bool):
        return None
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (ValueError, TypeError):
        return None


def _pick_int(d: Mapping[str, Any], *keys: str) -> int:
    for k in keys:
        if k in d and d[k] not in (None, ""):
            iv = _int_val(d[k])
            if iv is not None:
                return iv
    return 0


def _first_list(raw: Any) -> List[Dict[str, Any]]:
    obj = _as_result(raw)
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, Mapping):
        for k in ("resultList", "items", "list", "rows", "records", "data"):
            v = obj.get(k)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
    return []


def _extract_total(raw: Any, items: Sequence[Any]) -> int:
    obj = _as_result(raw)
    if isinstance(obj, Mapping):
        for k in ("total", "totalCount", "count"):
            iv = _int_val(obj.get(k))
            if iv is not None:
                return iv
    return len(items)


DEFAULT_PRODUCT_QPS = 5.0

_TOOL_PRODUCT_IDS: Dict[str, tuple[str, ...]] = {
    "bid_bigdata_bidding_info": ("66bf124bf134a4c21b4fc2fa",),
    "enterprise_risk_insight_score": ("68fb5d6c5e8fca298e2b1c7f",),
    "risk_insight_litigation_risk_profile": ("66bb1aa834d3cd3e43928163",),
}


def _resolve_product_qps(default: float = DEFAULT_PRODUCT_QPS) -> float:
    raw = os.environ.get("HANDAAS_PRODUCT_QPS")
    if raw is None or not str(raw).strip():
        return default
    try:
        val = float(str(raw).strip())
    except ValueError:
        return default
    if val != val or val == float("inf") or val == float("-inf"):
        return default
    return val


def _product_keys_for_tool(tool: str) -> tuple[str, ...]:
    return _TOOL_PRODUCT_IDS.get(tool) or (tool,)


class _AsyncProductRateLimiter:
    """相同 product_id 的异步频率限制器（默认 5 QPS，不同商品互不阻塞）。"""

    def __init__(self, qps: Optional[float] = None) -> None:
        self._fixed_qps = qps
        self._lock = threading.Lock()
        self._next_allowed: Dict[str, float] = {}

    def _qps(self) -> float:
        return _resolve_product_qps() if self._fixed_qps is None else self._fixed_qps

    def _reserve_wait(self, product_ids: Sequence[str]) -> float:
        qps = self._qps()
        keys = tuple(dict.fromkeys(pid for pid in product_ids if pid))
        if qps <= 0 or not keys:
            return 0.0
        interval = 1.0 / qps
        with self._lock:
            now = time.monotonic()
            if len(self._next_allowed) > 1024:
                self._next_allowed = {k: v for k, v in self._next_allowed.items() if v > now}
            scheduled = max([now, *(self._next_allowed.get(k, now) for k in keys)])
            next_slot = scheduled + interval
            for k in keys:
                self._next_allowed[k] = next_slot
            return max(0.0, scheduled - now)

    async def acquire(self, *product_ids: str) -> float:
        wait = self._reserve_wait(product_ids)
        if wait > 0:
            await asyncio.sleep(wait)
        return wait

    def reset(self, product_id: Optional[str] = None) -> None:
        with self._lock:
            if product_id is None:
                self._next_allowed.clear()
            else:
                self._next_allowed.pop(product_id, None)


_PRODUCT_RATE_LIMITER = _AsyncProductRateLimiter()


class _SiblingClient:
    """Scoped cross-MCP client for enterprise-risk + bidding servers."""

    def __init__(self, domains: Sequence[str]) -> None:
        self._domains = list(domains)
        self._sessions: Dict[str, Any] = {}
        self._domain_locks: Dict[str, asyncio.Lock] = {}
        self._tools: Dict[str, set[str]] = {}
        self._stack = contextlib.AsyncExitStack()

    async def __aenter__(self) -> "_SiblingClient":
        await self._stack.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        try:
            await self._stack.__aexit__(*exc)
        except BaseException:
            pass
        self._sessions.clear()

    async def ensure(self, domain: str) -> Optional[Any]:
        if domain in self._sessions:
            return self._sessions[domain]
        lock = self._domain_locks.setdefault(domain, asyncio.Lock())
        async with lock:
            return await self._ensure_locked(domain)

    async def _ensure_locked(self, domain: str) -> Optional[Any]:
        if domain in self._sessions:
            return self._sessions[domain]
        conn = _get_connection(domain)
        if not conn:
            return None
        try:
            from mcp import ClientSession, StdioServerParameters
            if conn["mode"] == "remote":
                import httpx
                from mcp.client.streamable_http import streamable_http_client
                from multi_mcp_client import _make_sse_safe_http_client

                headers: Dict[str, str] = {}
                tok = conn.get("token", "")
                if tok and "token=" not in conn["url"]:
                    headers["Authorization"] = f"Bearer {tok}"
                hc = await self._stack.enter_async_context(
                    _make_sse_safe_http_client(
                        httpx,
                        headers=headers,
                        timeout=httpx.Timeout(60, read=120),
                        follow_redirects=True,
                    )
                )
                streams = await self._stack.enter_async_context(streamable_http_client(url=conn["url"], http_client=hc))
                r, w, *_ = streams
            else:
                from mcp.client.stdio import stdio_client

                spath = pathlib.Path(conn["server_path"])
                cwd = str(spath.resolve().parents[1])
                wrapper = str(pathlib.Path(__file__).resolve().parent / "mcp_server_wrapper.py")
                params = StdioServerParameters(command=_sys_exec(), args=[wrapper, str(spath)], env=local_stdio_env(), cwd=cwd)
                streams = await self._stack.enter_async_context(stdio_client(params))
                r, w, *_ = streams
            session = await self._stack.enter_async_context(ClientSession(r, w))
            await session.initialize()
            tlist = _plain(await session.list_tools())
            self._tools[domain] = {str(t.get("name")) for t in (tlist.get("tools") or []) if isinstance(t, dict) and t.get("name")}
            self._sessions[domain] = session
            return session
        except Exception:
            return None

    async def call(self, domain: str, tool: str, args: Dict[str, Any], *, timeout: int = 45) -> Any:
        sess = await self.ensure(domain)
        if sess is None:
            return {"_error": f"{domain} MCP 不可用"}
        if self._tools.get(domain) and tool not in self._tools[domain]:
            return {"_error": f"{domain}:{tool} 未注册"}
        try:
            await _PRODUCT_RATE_LIMITER.acquire(*_product_keys_for_tool(tool))
            res = await asyncio.wait_for(sess.call_tool(tool, args), timeout=timeout)
            return _extract_result(res)
        except Exception as exc:
            return {"_error": f"[{domain}:{tool}] {exc}"}


def _pick_affiliates(
    enterprise: str,
    investments: Sequence[Mapping[str, Any]],
    shareholders: Sequence[Mapping[str, Any]],
    max_entities: int,
) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen: set[str] = {enterprise}

    from cross_analysis import format_source_ratio

    def _add(name: Any, rel: str, ratio: Any, status: Any) -> None:
        n = _text(name)
        if not n or n == "-" or n in seen:
            return
        if len(n) <= 4 and not any(k in n for k in ("公司", "集团", "厂", "院", "局", "中心", "银行", "合伙")):
            return
        if "其他" in n:
            return
        seen.add(n)
        out.append({
            "name": n,
            "relation": rel,
            "ratio": format_source_ratio(ratio),
            "status": _text(status) or "-",
        })

    for inv in investments:
        if len(out) >= max_entities:
            break
        if isinstance(inv, Mapping):
            _add(
                inv.get("name") or inv.get("entName") or inv.get("investEnterprise") or inv.get("被投资企业"),
                "对外投资/子公司",
                inv.get("ratio") or inv.get("fundedRatio") or inv.get("投资比例") or inv.get("持股比例"),
                inv.get("operStatus") or inv.get("经营状态") or inv.get("状态"),
            )
    for sh in shareholders:
        if len(out) >= max_entities:
            break
        if isinstance(sh, Mapping):
            _add(
                sh.get("name") or sh.get("holderName") or sh.get("股东名称"),
                "机构股东/上层关联",
                sh.get("shareHoldingRatio") if sh.get("shareHoldingRatio") is not None else (sh.get("ratio") or sh.get("fundedRatio") or sh.get("持股比例")),
                "存续参考",
            )
    return out[:max_entities]


async def _probe_async(affiliates: Sequence[Mapping[str, str]]) -> Dict[str, Any]:
    errors: List[str] = []
    rows: List[Dict[str, Any]] = []

    async with _SiblingClient(["enterprise-risk", "bidding"]) as cli:
        async def _one(aff: Mapping[str, str]) -> Dict[str, Any]:
            nm = aff["name"]
            sc_res, lt_res, bid_res = await asyncio.gather(
                cli.call("enterprise-risk", "enterprise_risk_insight_score", {"matchKeyword": nm, "keywordType": "name"}),
                cli.call("enterprise-risk", "risk_insight_litigation_risk_profile", {"matchKeyword": nm, "keywordType": "name"}),
                cli.call("bidding", "bid_bigdata_bidding_info", {"matchKeyword": nm, "keywordType": "name", "pageIndex": 1, "pageSize": 10}),
            )
            for lbl, r in (("风险评分", sc_res), ("诉讼画像", lt_res), ("招投标", bid_res)):
                if _is_err(r):
                    errors.append(f"{lbl}失败({nm}): {r.get('_error')}")

            sc = _as_result(sc_res) if not _is_err(sc_res) else {}
            if not isinstance(sc, Mapping):
                sc = {}
            lt = _as_result(lt_res) if not _is_err(lt_res) else {}
            lp = lt.get("profile") if isinstance(lt, Mapping) and isinstance(lt.get("profile"), Mapping) else (lt if isinstance(lt, Mapping) else {})

            sx = _pick_int(lp, "edTotal", "dishonestCount", "sxCount")
            xg = _pick_int(lp, "limitedTotal", "limitHighCount", "xgCount")
            ex = _pick_int(lp, "enforcementTotal", "executedCount", "bzxrCount")
            kt = _pick_int(lp, "caKaitingTotal", "courtCount", "ktggCount")
            ws = _pick_int(lp, "jdTotal", "judgementCount", "cpwsCount")

            flags: List[str] = []
            if sx:
                flags.append(f"失信({sx})")
            if xg:
                flags.append(f"限高({xg})")
            if ex:
                flags.append(f"被执行({ex})")
            if kt:
                flags.append(f"开庭({kt})")
            if ws:
                flags.append(f"文书({ws})")

            contagion = "高传导警示" if (sx > 0 or xg > 0) else ("中传导关注" if (ex > 0 or kt >= 5) else "暂未见司法红线")

            bid_items = _first_list(bid_res) if not _is_err(bid_res) else []
            bid_total = _extract_total(bid_res, bid_items) if not _is_err(bid_res) else 0
            latest_bid = _text(bid_items[0].get("title") or bid_items[0].get("projectName"), limit=40) if bid_items else "-"
            synergy = "商业招采活跃" if bid_total >= 5 else ("存在招采触点" if bid_total >= 1 else "暂无公开标讯")

            sc_val = sc.get("score") if sc.get("score") is not None else sc.get("risk_score")
            if sc_val is None:
                sc_val = sc.get("riskScore")
            return {
                "enterprise": nm,
                "relation": aff["relation"],
                "ratio": aff["ratio"],
                "oper_status": aff["status"],
                "risk_score": str(sc_val) if sc_val is not None else "-",
                "risk_level": _text(sc.get("riskLevel") or sc.get("risk_level") or sc.get("grade")) or "-",
                "risk_flags": "、".join(flags) or "暂无司法红线",
                "contagion_level": contagion,
                "has_contagion": bool(sx > 0 or xg > 0 or ex > 0 or kt >= 5),
                "bidding_total": bid_total,
                "latest_bid": latest_bid,
                "synergy_tag": synergy,
            }

        results = await asyncio.gather(*[_one(a) for a in affiliates])
        rows = sorted(
            results,
            key=lambda x: (0 if x["contagion_level"] == "高传导警示" else (1 if x["contagion_level"] == "中传导关注" else 2), -int(x["bidding_total"]), x["enterprise"]),
        )

    return {
        "probed_affiliates": len(rows),
        "contagion_alerts": sum(1 for x in rows if x["has_contagion"]),
        "synergy_active": sum(1 for x in rows if int(x["bidding_total"] or 0) > 0),
        "affiliate_rows": rows,
        "errors": errors[:8],
    }


def probe_group_contagion_and_synergy(
    enterprise: str,
    investments: Sequence[Mapping[str, Any]] = (),
    shareholders: Sequence[Mapping[str, Any]] = (),
    *,
    max_entities: int = 10,
) -> Dict[str, Any]:
    """Synchronously cross-probe top subsidiaries/affiliates for risk contagion & bidding synergy."""
    cands = _pick_affiliates(enterprise, investments, shareholders, max_entities) if max_entities > 0 else []
    if not cands:
        return {"probed_affiliates": 0, "contagion_alerts": 0, "synergy_active": 0, "affiliate_rows": [], "errors": []}
    try:
        return asyncio.run(_probe_async(cands))
    except Exception as exc:
        return {
            "probed_affiliates": 0,
            "contagion_alerts": 0,
            "synergy_active": 0,
            "affiliate_rows": [],
            "errors": [f"集团子公司跨MCP穿透异常: {exc}"],
        }
