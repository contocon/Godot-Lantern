"""Offline exports. No raw logs, local project roots or scanner cache."""

import csv
import html
import json
import os
import re
import unicodedata
from pathlib import Path
from tempfile import NamedTemporaryFile

from .safe_paths import local_path

LABELS = {
    "history": "历史曾加载",
    "potential": "潜在动态引用",
    "loaded": "已确认加载",
    "static": "静态引用",
    "dynamic": "动态加载",
    "limited": "解析受限",
    "review": "待检查",
    "duplicate": "重复资源",
    "attempt": "仅尝试",
    "failed": "加载失败",
}
# Match absolute paths in free-form notes without consuming Godot resource URIs
# or relative paths such as ui/1/home/icon.svg. Paths may contain spaces.
LOCAL = re.compile(
    r"(?i)(?:(?<![a-z])[a-z]:[\\/]|\\\\|file://|"
    r"(?<![\w./\\:])//[^/\s]+/|(?<![\w./\\])~?/(?![/\s]))[^\r\n]*"
)
EMAIL = re.compile(r"(?<![\w.+%-])[\w.+%-]+@[\w-]+(?:\.[\w-]+)+")
SECRET = re.compile(
    r"""(?ix)
    \b(?:https?|socks5h?)://[^\s/@]+@\S+ |
    \b(?:basic|bearer)\s+\S+ |
    \b(?:[\w-]{1,64}[_-])?(?:api[_-]?key|token|password|passwd|secret|authorization|cookie|signature|sessionid)
       ["']?\s*[:=]\s*[^\r\n]+ |
    \b(?:sk-[\w-]{16,}|gh[pousr]_[\w-]{20,}|github_pat_[\w-]{20,}|
         AKIA[A-Z0-9]{16}|AIza[\w-]{30,}|xox[baprs]-[\w-]{12,}|
         eyJ[\w-]+\.[\w-]+\.[\w-]+)
    """
)


def _redact(text):
    text = SECRET.sub("[secret]", text)
    text = LOCAL.sub("[local]", text)
    return EMAIL.sub("[email]", text) if "@" in text else text


def clean(value):
    # Keep the same labels for redacted paths in files, references and metrics.
    # A plain dict comprehension would merge multiple files into one row.
    renamed = {}
    if isinstance(value, dict):
        paths = [value.get(k, {}) for k in ("files", "missing", "external_refs")]
        for mapping in paths:
            for key in mapping:
                label = _redact(key)
                if label != key and key not in renamed:
                    label = f"{label} [{len(renamed) + 1}]"
                    while any(label in paths_map for paths_map in paths):
                        label += "_"
                    renamed[key] = label

    def scrub(item):
        if isinstance(item, dict):
            result = {}
            for key, v in item.items():
                if key == "_cache":
                    continue
                name = scrub(key)
                if name in result:
                    name = f"{name} [{len(result)}]"
                    while name in result:
                        name += "_"
                result[name] = scrub(v)
            return result
        if isinstance(item, (list, tuple)):
            return [scrub(v) for v in item]
        if isinstance(item, str):
            return renamed.get(item) or _redact(item)
        return item

    return scrub(value)


def cell(value):
    if isinstance(value, list):
        value = " | ".join(map(str, value))
    if isinstance(value, str):
        # Excel can discard controls, formatting marks and spaces before a formula.
        for ch in value:
            if ch.isspace() or unicodedata.category(ch) in ("Cc", "Cf"):
                continue
            if ch in "=+@-＝＋＠－":
                return "'" + value
            break
    return value


def coverage(sample):
    matched, requests = sample["matched"], sample["requests"]
    ratio = f" ({matched / requests:.2%})" if requests else ""
    return f"{matched}/{requests}{ratio}"


def frame_labels(path, entry, runs):
    return [
        f"#{i} → {runs[i].get('first_frame', {}).get(path, '—')}"
        for i in entry.get("cached", ())
        if i in runs
    ]


def potential_sources(entry):
    return [f"{path}:{line}" for path, line in entry.get("potential", ())]


def evidence(run):
    if run.get("historical"):
        return f"历史曾加载 / Historical loads × {len(run['history_seen'])}"
    if run.get("automatic"):
        source = {
            "godot": "工程副本 / Project copy",
            "log": "自动试玩 / Auto",
        }.get(run.get("method"), "自动试玩 / Auto")
    elif run.get("source") == "import":
        source = "导入 / Import"
    else:
        source = "运行 / Run"
    return source + (
        " · 日志与缓存 / Log + cache" if run.get("sampling") else " · 日志 / Log"
    )


def review_reason(entry):
    if "review" not in entry["tags"]:
        return ""
    return entry.get("review_reason") or "unobserved"


def _identity(path):
    try:
        info = local_path(path).lstat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def export(enriched, path, *, anonymous=False, overwrite=False):
    """Write one local report. Replacing an existing file requires explicit consent."""
    path = local_path(path, missing=True)
    parent = _identity(path.parent)
    original = _identity(path)
    if original is not None and not overwrite:
        raise FileExistsError("报告已存在 / Choose a new report path")
    ext = path.suffix.lower()
    if ext not in (".csv", ".json", ".html"):
        raise ValueError("Use .html, .csv or .json")
    data = clean(enriched)
    if anonymous:
        data["name"] = "Project"
        for run in data.get("runs", []):
            run["name"] = f"Run #{run['id']}"
            run.pop("capture", None)
    temp = owned = None
    try:
        with NamedTemporaryFile(
            "w",
            encoding="utf-8-sig" if ext == ".csv" else "utf-8",
            dir=path.parent,
            newline="",
            delete=False,
        ) as out:
            temp = Path(out.name)
            info = os.fstat(out.fileno())
            owned = info.st_dev, info.st_ino
            if ext == ".json":
                json.dump(data, out, ensure_ascii=False, indent=2)
            elif ext == ".csv":
                writer = csv.writer(out)
                fields = [
                    "kind",
                    "size",
                    "mtime",
                    "uid",
                    "tags",
                    "reachable",
                    "cycle",
                    "refs",
                    "deps",
                    "duplicate",
                    "runs",
                    "latest",
                    "errors",
                    "hash",
                    "confidence",
                    "attempts",
                    "failed",
                    "resident",
                    "cached",
                ]
                runs = {r["id"]: r for r in data["runs"]}
                metrics = {
                    i: (
                        coverage(s),
                        s["frames"],
                        s["rounds"],
                        s["median_us"],
                        s["p95_us"],
                        s.get("timing_stride", 1),
                    )
                    for i, run in runs.items()
                    if (s := run.get("sampling"))
                }
                headers = [
                    "path",
                    *fields,
                    "first_frame",
                    "matched/requests",
                    "frames",
                    "rounds",
                    "median_us",
                    "p95_us",
                    "timing_stride",
                    "review_reason",
                    "historical_runs",
                    "potential_sources",
                ]
                writer.writerow(headers)
                for p, f in data["files"].items():
                    ids = dict.fromkeys(
                        i
                        for key in ("runs", "attempts", "failed", "cached")
                        for i in f.get(key, ())
                        if i in metrics
                    )
                    writer.writerow(
                        [
                            cell(p),
                            *(
                                cell(f.get(k, ""))
                                if not (k == "mtime" and data.get("format") == "pck")
                                else ""
                                for k in fields
                            ),
                            cell(frame_labels(p, f, runs)),
                            *(
                                cell([f"#{i} → {metrics[i][j]}" for i in ids])
                                for j in range(6)
                            ),
                            cell(review_reason(f)),
                            cell(f.get("history", [])),
                            cell(potential_sources(f)),
                        ]
                    )
                for p, refs in data["missing"].items():
                    writer.writerow(
                        [
                            cell(p),
                            "",
                            "",
                            "",
                            "",
                            "missing",
                            "",
                            "",
                            cell(refs),
                            *([""] * (len(headers) - 9)),
                        ]
                    )
            else:
                render(data, out.write)
        if (_identity(path.parent)[:2] != parent[:2]
                or _identity(path) != original or _identity(temp)[:2] != owned):
            raise ValueError("报告目标已变化 / Report destination changed")
        if original is not None:
            os.replace(temp, path)
            temp = None
        elif os.name == "nt":
            os.rename(temp, path)  # On Windows destination must not exist.
            temp = None
        else:
            os.link(temp, path, follow_symlinks=False)
            temp.unlink()
            temp = None
    finally:
        if temp is not None and owned is not None:
            identity = _identity(temp)
            if identity and identity[:2] == owned:
                temp.unlink()


def esc(v):
    return html.escape(str(v))


def render(d, write):
    s = d["stats"]
    write("""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Godot Lantern · Resource audit</title><style>
body{font:14px/1.65 'Segoe UI','Microsoft YaHei',sans-serif;background:#111318;color:#e8eaf0;margin:4vw}
b,h2,summary{color:#f5b95d}h1{font-size:24px}small,p{color:#b2bdce}table{width:100%;border-collapse:collapse}
td,th{padding:8px;text-align:left;vertical-align:top;overflow-wrap:anywhere;border-bottom:1px solid #343944}
th{position:sticky;top:0;background:#232935;color:#82afff}tr:hover{background:#1d212a}summary{cursor:pointer}
@media print{body,small,p,b,h2,summary,th{background:white;color:black}th{position:static}}
</style><body><b>GODOT LANTERN　/　0.5.0 Beta</b>""")
    write(
        f"<h1>{esc(d['name'])} · Godot {esc(d['version'])}</h1><small>{esc(d.get('created', ''))}</small>"
    )
    if d.get("format") == "pck":
        write(f"<h2>PCK v{esc(d['pack_version'])} · {d['package_size']:,} B</h2>")
        write(f"<p>包内条目 / Entries {s['count']:,} · {s['size']:,} B</p>")
    else:
        write(f"<h2>{s['count']:,} 文件 · {s['size']:,} B 源文件 / Source</h2>")
        write(
            f"<p>导入缓存 Cache {d['cache_size']:,} B　·　导出包未测量 / Export size unknown</p>"
        )
    count = len(d["runs"])
    if count and all(r.get("historical") for r in d["runs"]):
        loaded = "— 仅有历史记录，请复测 / Historical runs only · retest"
    elif count:
        loaded = (
            f"{esc(s['observed'])} ({s['observed'] / max(1, s['count']):.1%})"
            f"　·　仅尝试 Attempts only {esc(s['attempted'])}　·　失败 Failed {esc(s['failed'])}"
        )
    elif d.get("runs_unselected"):
        loaded = "— 未勾选记录 / No runs selected"
    else:
        loaded = "— 暂无运行记录 / No runs yet"
    write(
        f"<p>确认加载 Loaded {loaded}<br>待检查 Review {s['review']:,} B　·　重复理论节省 Potential savings {s['saved']:,} B</p>"
    )

    def table(title, headers, rows):
        write(f"<h2>{title}</h2><table><thead><tr>")
        for header in headers:
            write(f"<th>{header}</th>")
        write("</tr></thead><tbody>")
        for row in rows:
            write("<tr>" + "".join(f"<td>{esc(v)}</td>" for v in row) + "</tr>")
        write("</tbody></table>")

    files = d["files"]
    samples = sum(bool(r.get("sampling")) for r in d["runs"])
    write(
        f"<p>证据范围 / Evidence · 静态扫描 / Scan · 选中记录 / Selected runs {count} "
        f"· 含缓存采样 / With cache samples {samples}</p>"
    )
    review = sorted(
        (p for p, f in files.items() if review_reason(f)),
        key=lambda p: (-files[p]["size"], p),
    )
    if review:
        write(
            "<p>所选记录中，这些文件缺少当前版本的加载证据。"
            "先核对动态路径、独立脚本和导出配置，再试玩相关关卡。"
            "<br>No current load observed in the selected runs. "
            "Check computed paths, standalone scripts and export settings, then play the relevant levels.</p>"
        )
        table(
            f"待检查清单 / Review by size · {min(20, len(review))} / {len(review)}",
            ["路径 / Path", "字节 / Bytes", "检查重点 / What to check"],
            (
                (
                    p,
                    f"{files[p]['size']:,}",
                    "历史曾加载，请复测 / Historical load · retest"
                    if review_reason(files[p]) == "retest"
                    else "潜在动态引用，试玩相应场景 / Potential dynamic reference · play this scene"
                    if review_reason(files[p]) == "potential"
                    else "入口不可达，核对其他入口 / Unreachable from main scene · check alternate scenes"
                    if review_reason(files[p]) == "unreachable"
                    else "缺少使用记录，核对动态加载 / Unobserved · check dynamic loading",
                )
                for p in review[:20]
            ),
        )
        if len(review) > 20:
            write("<p>全部候选项见资源表 / See Files for all review candidates.</p>")
    for warning in d["warnings"]:
        write(f"<p>{esc(warning)}</p>")
    table(
        "分类 / Types",
        ["Type", "Files", "Bytes"],
        ((k, v["count"], f"{v['size']:,}") for k, v in s["kinds"].items()),
    )
    table(
        "运行 / Runs",
        [
            "ID",
            "Test",
            "来源 / Evidence",
            "Start → End",
            "Loaded",
            "本版本新增 / New vs. prior history for this revision",
            "Resident at exit",
            "Attempts only",
            "Failed",
            "Warnings",
        ],
        (
            (
                r["id"],
                r["name"],
                evidence(r),
                r["start"] + " → " + r["end"],
                "—" if r.get("historical") else len(r["seen"]),
                r.get("added", "—"),
                "—" if r.get("historical") else len(r.get("resident", ())),
                "—" if r.get("historical") else len(
                    set(r.get("attempts", ()))
                    - set(r["seen"])
                    - set(r.get("failed", ()))
                ),
                "—" if r.get("historical") else len(r.get("failed", ())),
                " · ".join(r["warnings"]),
            )
            for r in d["runs"]
        ),
    )
    runs = {r["id"]: r for r in d["runs"]}
    sampled = [(r, r["sampling"]) for r in runs.values() if r.get("sampling")]
    if sampled:
        table(
            "增强追踪 / Enhanced tracing",
            [
                "ID",
                "缓存命中 / Cached",
                "已确认请求 / 去重请求<br>Matched / unique requests",
                "采样帧 / Frames",
                "全量轮次 / Full sweeps",
                "查询中位数 / Median (μs)",
                "查询 P95 / P95 (μs)",
                "计时间隔 / Timing stride (frames)",
            ],
            (
                (
                    run["id"],
                    len(run.get("cached", ())),
                    coverage(sample),
                    sample["frames"],
                    sample["rounds"],
                    sample["median_us"],
                    sample["p95_us"],
                    sample.get("timing_stride", 1),
                )
                for run, sample in sampled
            ),
        )
        write(
            "<p>覆盖率按日志中映射到快照的请求路径计算。缓存也会命中预加载资源。"
            "<br>Coverage uses unique requested paths mapped to the snapshot. "
            "Cache hits include preloaded resources.</p>"
        )
    for run in d["runs"]:
        if run.get("unmatched"):
            write(
                f"<details><summary>#{esc(run['id'])} 未映射路径 / Unmapped paths · {len(run['unmatched'])}</summary>"
            )
            write("<br>".join(map(esc, run["unmatched"])) + "</details>")
    table(
        "失效引用 / Missing",
        ["Path", "From"],
        ((k, ", ".join(v)) for k, v in d["missing"].items()),
    )
    if d.get("external_refs"):
        table(
            "包外平台库 / External libraries",
            ["Path", "From"],
            ((k, ", ".join(v)) for k, v in d["external_refs"].items()),
        )
    write("<details><summary>最大文件 / Top 50</summary>")
    table("", ["Path", "Bytes"], ((k, files[k]["size"]) for k in s["top"]))
    write("</details>")
    groups = {}
    for k, f in files.items():
        if f["duplicate"]:
            groups.setdefault(f["duplicate"], []).append(k)
    table(
        "重复 / Duplicates",
        ["Paths", "Savings (B)"],
        (
            (" · ".join(paths), files[paths[0]]["size"] * (len(paths) - 1))
            for paths in groups.values()
        ),
    )
    table(
        "资源 / Files",
        [
            "Path",
            "Type",
            "B",
            "Status",
            "记录 ID / Runs (✓ / ? / !)",
            "退出时驻留 / Resident at exit",
            *(["缓存记录 → 首次命中帧 / Run → first cached frame"] if sampled else []),
            "UID",
            "潜在动态引用 / Potential sources",
            "Refs ←",
            "Deps →",
            "Issues",
        ],
        (
            (
                k,
                f["kind"],
                f["size"],
                " · ".join(LABELS[t] + " " + t for t in f["tags"]),
                " ".join(
                    prefix + str(i)
                    for prefix, key in [
                        ("✓", "runs"),
                        ("?", "attempts"),
                        ("!", "failed"),
                        ("历史 #", "history"),
                    ]
                    for i in f.get(key, ())
                ),
                ", ".join(map(str, f["resident"])),
                *([", ".join(frame_labels(k, f, runs))] if sampled else []),
                f["uid"],
                ", ".join(potential_sources(f)),
                ", ".join(f["refs"]),
                ", ".join(f["deps"]),
                ", ".join(f["errors"] + (["Cycle"] if f["cycle"] else [])),
            )
            for k, f in files.items()
        ),
    )
    write("</body></html>")
