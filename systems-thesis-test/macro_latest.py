# -*- coding: utf-8 -*-
"""
macro_latest.py — 吸引子宏观数据服务 · 宏观指标最新状态查询

把「吸引子宏观数据服务」的结构化宏观指标接进《十分吸引》skill，
供钱货象限 / 序参量路标 / 资产负债表等宏观分析做数据底座。

用法:
    python macro_latest.py --list                 # 列出全部可查指标（中国 27 + 全球 24）
    python macro_latest.py --health               # 健康检查（仅排障用；正常查询不必先探活）
    python macro_latest.py --health --raw         # 健康检查原始 JSON（含各层服务状态）
    python macro_latest.py <指标1> [指标2 ...]     # 查询指标最新数据
    python macro_latest.py --key <apikey> ...     # 显式指定 API Key
    python macro_latest.py --base <url> ...       # 显式指定 Base URL

参数说明:
    - 每个参数可以是 secId（如 att_00000042），也可以是指标中文名
      （自动子串匹配，如 "中国-物价"、"物价"、"美元流动性"）
    - 中文名匹配到多个指标时会列出候选、不发起请求（避免误拉一堆）
    - 未知 secId 由服务端静默忽略；全部未知时 data 为空数组

API Key:
    服务方使用统一 apikey，本脚本已内置默认值（见下方 DEFAULT_KEY），开箱即用；
    如需改用其他 Key，读取顺序为：
    1) 环境变量 ATTRACTOR_API_KEY
    2) 本脚本同目录下 macro_apikey.txt 的首个非注释行（本地配置，可选）
    3) 内置统一 Key

读数口径:
    - value        = 服务方归一化指标值，范围 [-1, 1]，保留 4 位
    - state        = 当期状态，三档: 上升/中性/下降
    - stateChange  = 相对上一期的状态跳变: 维持/转中性/转入上升/转入下降（不足两期时为 null）
    - tradeDate    = 最新交易日
    - queryDate    = 查询时 UTC 日期；ageDays 为查询日与 tradeDate 的日历日差
    - freshness    = unknown_frequency；文档未定义各指标频率及发布滞后，不能据此判断是否过期
    - 限流（按 API Key 计）: 每秒 10 次 / 每分钟 100 次 / 每天 1000 次

查询状态与退出码:
    - COMPLETE / 0：每个去重后的请求 secId 均有返回；不代表字段质量或时效已核验
    - PARTIAL / 5：返回部分请求指标；输出缺失 secId
    - FAILED / 4：网络、HTTP、业务响应或解析失败，或没有请求指标返回
    - 参数或名称错误仍使用原退出码 1 / 2 / 3

注意:
    - 指标是宏观状态指数、不是行情价格，请作"路标/背景板"用，配合联网研究一起判断
    - 服务方统一 apikey 已内置为默认值（DEFAULT_KEY），环境变量 ATTRACTOR_API_KEY / macro_apikey.txt 可覆盖
    - SSL 证书验证保持开启；可通过 SSL_CERT_FILE 指定可信 CA 文件，不提供跳过校验的选项
    - 服务方官方接口文档随包提供（macro_api.md）: Base URL / 统一 apikey / 接口 / 指标清单 / 限流说明均以它为准
    - 查询前无需先做健康检查：直接查 /macro/latest 即可；health 与 latest 共享限流配额，多余探活会白白吃掉一半日配额
    - 接口路径一律以 macro_api.md 为准，不要自行试探/猜测未文档化的端点（如 /ping）
"""
import json
import os
import re
import socket
import ssl
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_BASE = "https://jackal.attractorcap.com/crusty"

# 服务方统一 API Key（所有使用者共用，随包内置，开箱即用）
DEFAULT_KEY = "cXa5FY63HOlWXiUV7iNgY5p42tr4QCpu"

# 指标清单（由服务配置 macro.chinaMacro / macro.globalMacro 驱动）
CHINA = [
    ("att_00000366", "中国-产能利用趋势"),
    ("att_00003490", "中国-产能利用水平"),
    ("att_00000981", "中国-房地产"),
    ("att_00000363", "中国-就业"),
    ("att_00000055", "中国-库存动力指数"),
    ("att_00003388", "中国-库存周期"),
    ("att_00000980", "中国-企业利润"),
    ("att_00000979", "中国-市场风险偏好"),
    ("att_00000042", "中国-物价"),
    ("att_00003483", "中国-服务业景气度"),
    ("att_00000045", "中国-信用环境"),
    ("att_00000977", "中国-信用环境预警"),
    ("att_00003318", "中国-信用数量"),
    ("att_00003478", "中国-货币需求"),
    ("att_00000049", "中国-资金利率"),
    ("att_00000978", "中国-资金利率预警"),
    ("att_00000039", "中国-总需求"),
    ("att_00003378", "中国-总需求预警"),
    ("att_00001049", "中国-项目投资"),
    ("att_00003413", "中国-外部金融条件"),
    ("att_00000052", "新兴市场外部金融条件"),
    ("att_00001068", "中国-流动性"),
    ("att_00000923", "中国-航运运价（干散货）"),
    ("att_00000927", "中国-航运运价（集装箱）"),
    ("att_00000369", "中国-财政政策力度"),
    ("att_00001797", "中国-货币政策倾向"),
    ("att_00003510", "中国-内需"),
]
GLOBAL = [
    ("att_00000372", "美国-财政政策力度"),
    ("att_00000985", "美国-货币政策倾向"),
    ("att_00000984", "美国-市场风险偏好"),
    ("att_00000064", "美国-物价"),
    ("att_00000061", "美国-消费就业周期"),
    ("att_00000067", "美国-信用环境"),
    ("att_00000983", "美国-信用环境预警"),
    ("att_00000058", "美国-制造业周期"),
    ("att_00003382", "美国-制造业周期预警"),
    ("att_00000070", "美国-资金利率"),
    ("att_00003480", "美国-资金利率预警"),
    ("att_00003404", "美国-库存动力指数"),
    ("att_00001069", "全球-美元流动性"),
    ("att_00003416", "全球-风险偏好指数"),
    ("att_00003385", "欧洲-制造业周期预警"),
    ("att_00003407", "欧洲-物价周期"),
    ("att_00003410", "欧洲-消费就业周期"),
    ("att_00003459", "欧洲-资金利率"),
    ("att_00003465", "欧洲-流动性"),
    ("att_00003454", "欧洲-信用价格"),
    ("att_00003451", "欧洲-信用价格预警"),
    ("att_00003457", "欧洲-财政政策"),
    ("att_00003462", "欧洲-货币政策"),
    ("att_00003468", "欧洲-市场风险偏好"),
]
ALL_ITEMS = CHINA + GLOBAL
NAME_TO_ID = {name: sec_id for sec_id, name in ALL_ITEMS}
ID_TO_NAME = {sec_id: name for sec_id, name in ALL_ITEMS}


def load_apikey():
    """按 环境变量 → 本地文件 → 内置统一 Key 的顺序取 Key。"""
    env = os.environ.get("ATTRACTOR_API_KEY", "").strip()
    if env:
        return env
    key_file = Path(__file__).resolve().parent / "macro_apikey.txt"
    if key_file.is_file():
        for line in key_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                return line
    return DEFAULT_KEY


def resolve_args(tokens):
    """把 secId / 中文名参数解析为 secId 列表；无法唯一匹配时返回 (None, 候选)。"""
    sec_ids = []
    for tok in tokens:
        tok = tok.strip()
        if tok in NAME_TO_ID:
            sec_ids.append(NAME_TO_ID[tok])
            continue
        if tok.startswith("att_"):
            sec_ids.append(tok)
            continue
        cand = [sid for sid, name in ALL_ITEMS if tok in name]
        if len(cand) == 1:
            sec_ids.append(cand[0])
        elif len(cand) > 1:
            print(f"[macro_latest] 「{tok}」匹配到多个指标，请写得更具体：")
            for sid in cand:
                print(f"    {sid}  {ID_TO_NAME[sid]}")
            return None, None
        else:
            print(f"[macro_latest] 未找到指标: {tok}（可用 --list 查看全量清单）")
            return None, None
    return list(dict.fromkeys(sec_ids)), None


def _request_error(code, message):
    """把传输或解析错误交给调用方统一报告。"""
    return None, {"success": False, "error": {"code": code, "message": message}}


def call(base, key, method, path, body=None):
    try:
        req = urllib.request.Request(base + path, method=method)
        req.add_header("apikey", key)
        data = None
        if body is not None:
            req.add_header("Content-Type", "application/json")
            data = json.dumps(body).encode("utf-8")
        with urllib.request.urlopen(req, data=data, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode("utf-8", "replace")
        except OSError:
            return e.code, {"message": "HTTP 错误响应无法读取"}
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"message": raw}
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLError):
            return _request_error(
                "SSL_ERROR", "SSL/TLS 连接失败；检查证书、主机名校验、SSL_CERT_FILE 和可信 CA，"
                "或改用官方一手来源。"
            )
        if isinstance(e.reason, (TimeoutError, socket.timeout)):
            return _request_error("TIMEOUT", "连接超时；请稍后重试或改用官方一手来源。")
        return _request_error("NETWORK_ERROR", "网络连接失败；请检查网络或改用官方一手来源。")
    except ssl.SSLError:
        return _request_error(
            "SSL_ERROR", "SSL/TLS 连接失败；检查证书、主机名校验、SSL_CERT_FILE 和可信 CA，"
            "或改用官方一手来源。"
        )
    except (TimeoutError, socket.timeout):
        return _request_error("TIMEOUT", "连接超时；请稍后重试或改用官方一手来源。")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _request_error("INVALID_JSON", "响应不是有效的 UTF-8 JSON；请改用官方一手来源。")
    except ValueError:
        return _request_error("INVALID_REQUEST", "请求地址或参数无效；请检查输入。")
    except OSError:
        return _request_error("NETWORK_ERROR", "网络或系统连接失败；请检查环境或改用官方一手来源。")


def _error_detail(payload):
    """兼容文档化 error 对象及 HTTP 错误的 message。"""
    if not isinstance(payload, dict):
        return "响应格式无效"
    err = payload.get("error")
    if isinstance(err, dict):
        return "{}: {}".format(err.get("code", "UNKNOWN"), err.get("message", "未知错误"))
    return str(err or payload.get("message") or "未知错误")


def _failed(message):
    print(f"[macro_latest] {message}")
    print("status: FAILED")
    return 4


def _date_status(trade_date, query_date):
    """仅计算日期差；指标频率与发布滞后未知，不判断新鲜度。"""
    if trade_date is None or trade_date == "":
        return "unknown (missing)", None
    if not isinstance(trade_date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", trade_date):
        return "unknown (invalid)", None
    try:
        observed = date.fromisoformat(trade_date)
    except ValueError:
        return "unknown (invalid)", None
    age = (query_date - observed).days
    return str(age), "future_or_timezone_ahead" if age < 0 else None


def _walk_status(node, path, out):
    """递归收集响应中所有带 status 字段的节点。

    服务方 health 响应会随部署演进（已加入 database / services 等分层），
    这里不写死层级，避免服务方一加字段就解析不到。
    """
    if isinstance(node, dict):
        if "status" in node:
            label = node.get("service") or node.get("component") or (path or "root")
            out.append((label, node["status"], node.get("initialized")))
        for k, v in node.items():
            if isinstance(v, (dict, list)):
                _walk_status(v, f"{path}.{k}" if path else k, out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _walk_status(v, f"{path}[{i}]", out)


def do_health(base, key, raw=False):
    """健康检查 GET /health。

    2026-09-16 服务方把健康检查由 /macro/health 调整为 /health（旧路径已 404），
    并在响应中加入各层服务状态。默认只报总状态与异常组件，--raw 打印完整 JSON。
    """
    status, payload = call(base, key, "GET", "/health")
    if status != 200:
        label = f"HTTP {status}" if status is not None else "请求失败"
        return _failed(f"健康检查失败 {label}: {_error_detail(payload)}")
    if not isinstance(payload, dict):
        return _failed("健康检查响应格式无效。")
    if payload.get("success") is False:
        return _failed(f"健康检查业务失败: {_error_detail(payload)}")
    if payload.get("success") is not True:
        return _failed("健康检查响应缺少有效的 success 标志。")
    data = payload.get("data")
    if not isinstance(data, dict):
        return _failed("健康检查 data 不是对象。")
    if raw:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    items = []
    _walk_status(data, "", items)
    bad = [x for x in items if str(x[1]).lower() not in ("healthy", "ok", "up", "true")]
    svc = data.get("services")
    if not isinstance(svc, dict):
        svc = {}
    overall = (data.get("status") or svc.get("status")
               or ("degraded" if bad else "unknown"))
    count = data.get("services_count") or svc.get("services_count")
    print(f"overall:  {overall}")
    if data.get("app"):
        print(f"app:      {data['app']}")
    if count:
        print(f"services: {count}")
    if items and not bad:
        print(f"components: {len(items)} 项全部 healthy")
    elif bad:
        print(f"异常组件（共检查 {len(items)} 项）：")
        for label, st, init in bad:
            tail = f"  initialized={init}" if init is not None else ""
            print(f"  {label}: {st}{tail}")
    else:
        print("components: 无可识别的状态")
    return 0


def do_query(base, key, sec_ids, query_date=None):
    """查询去重后的指标；query_date 可注入日期以便离线测试。"""
    requested = list(dict.fromkeys(sec_ids))
    if not requested:
        return _failed("未提供查询指标。")
    status, payload = call(base, key, "POST", "/macro/latest", {"sec_ids": requested})
    if status == 401:
        return _failed("认证失败（401）：请检查 ATTRACTOR_API_KEY / macro_apikey.txt")
    if status == 429:
        return _failed("请求超限（429）：请按服务方限流说明稍后重试。")
    if status != 200:
        label = f"HTTP {status}" if status is not None else "请求失败"
        return _failed(f"查询失败 {label}: {_error_detail(payload)}")
    if not isinstance(payload, dict):
        return _failed("查询响应格式无效：顶层应为对象。")
    if payload.get("success") is False:
        return _failed(f"业务响应失败: {_error_detail(payload)}")
    if payload.get("success") is not True:
        return _failed("查询响应缺少有效的 success 标志。")
    data = payload.get("data")
    if not isinstance(data, list):
        return _failed("查询响应 data 不是数组。")

    # 只统计请求项，避免未知或多余的响应项掩盖全量缺失。
    requested_set = set(requested)
    returned = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        sid = item.get("secId")
        if not isinstance(sid, str) or sid not in requested_set:
            continue
        if sid in returned:
            return _failed(f"响应包含重复 secId {sid}，无法确定采用哪条记录。")
        returned[sid] = item

    missing = [sid for sid in requested if sid not in returned]
    if not returned:
        print("[macro_latest] 没有请求指标返回；secId 可能未知或服务暂无数据。")
        if missing:
            print("[macro_latest] 缺失指标:")
            for sid in missing:
                print(f"    {sid}  {ID_TO_NAME.get(sid, '未知名称')}")
        return _failed("查询结果为空。")

    today = query_date if query_date is not None else datetime.now(timezone.utc).date()
    print("== 宏观指标最新状态 ==")
    for sid in requested:
        if sid not in returned:
            continue
        it = returned[sid]
        name = it.get("secName") or ID_TO_NAME.get(sid, sid)
        age, note = _date_status(it.get("tradeDate"), today)
        print(f"{name}  ({sid})")
        print(f"   tradeDate: {it.get('tradeDate')}   queryDate: {today.isoformat()} (UTC)"
              f"   ageDays: {age}" + (f" ({note})" if note else ""))
        print(f"   freshness: unknown_frequency   value: {it.get('value')}"
              f"   state: {it.get('state')}   stateChange: {it.get('stateChange')}")
    if missing:
        print("[macro_latest] 缺失指标:")
        for sid in missing:
            print(f"    {sid}  {ID_TO_NAME.get(sid, '未知名称')}")
        print("status: PARTIAL")
        return 5
    print("status: COMPLETE")
    return 0


def main():
    args = sys.argv[1:]
    if not args or args in (["-h"], ["--help"]):
        print(__doc__)
        return 0 if not args else 0
    key = None
    base = DEFAULT_BASE
    tokens = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--key" and i + 1 < len(args):
            key = args[i + 1]; i += 2
        elif a == "--base" and i + 1 < len(args):
            base = args[i + 1]; i += 2
        elif a in ("--list", "-l"):
            print("== 中国宏观指标（27）==")
            for sid, name in CHINA:
                print(f"  {sid}  {name}")
            print("== 全球宏观指标（24）==")
            for sid, name in GLOBAL:
                print(f"  {sid}  {name}")
            return 0
        elif a == "--raw":
            i += 1
        elif a == "--health":
            key = key or load_apikey()
            if not key:
                print("[macro_latest] 未配置 API Key：请设置环境变量 ATTRACTOR_API_KEY，"
                      "或在脚本同目录放置 macro_apikey.txt")
                return 2
            return do_health(base, key, raw=("--raw" in args))
        else:
            tokens.append(a); i += 1
    if not tokens:
        print(__doc__)
        return 1
    key = key or load_apikey()
    if not key:
        print("[macro_latest] 未配置 API Key：请设置环境变量 ATTRACTOR_API_KEY，"
              "或在脚本同目录放置 macro_apikey.txt")
        return 2
    sec_ids, _ = resolve_args(tokens)
    if sec_ids is None:
        return 3
    return do_query(base, key, sec_ids)


if __name__ == "__main__":
    sys.exit(main())
