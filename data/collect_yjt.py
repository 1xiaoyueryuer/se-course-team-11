"""采集意见通咨询大厅详情到本地 JSON；首次需在专用 Edge 正常登录。

依赖：pip install patchright（使用本机已安装的 Microsoft Edge）
运行：python data/collect_yjt.py --count 200
原始会话和浏览器资料位于 Git 忽略目录，不能直接发布。
"""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

from patchright.sync_api import TimeoutError as BrowserTimeoutError, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "data/private"
HOME = "https://yjtnew.nbu.edu.cn/h5_separation/push_to_talk/index.html"
LINKS = 'a[href*="/SFlowRecord/1/"]'
DATE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")


def now():
    return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")


def text(element, selector):
    match = element.locator(selector)
    return match.first.inner_text().strip() if match.count() else ""


def split_label(value):
    parts = re.split(r"[：:]", value, maxsplit=1)
    return (parts[0].strip(), parts[1].strip()) if len(parts) == 2 else ("", value.strip())


def connect_edge(playwright):
    """正常启动 Edge 后连接，避免本机自动化默认启动会话的空白问题。"""
    endpoint = "http://127.0.0.1:9224"
    try:
        with urllib.request.urlopen(endpoint + "/json/version", timeout=2):
            return playwright.chromium.connect_over_cdp(endpoint)
    except (urllib.error.URLError, TimeoutError):
        executable = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
        if not executable.exists():
            raise RuntimeError("找不到本机 Microsoft Edge")
        subprocess.Popen([str(executable), "--user-data-dir=" + str(ROOT / "work/yjt-edge-profile"),
                          "--remote-debugging-port=9224", "--no-first-run", "--new-window", HOME + "#/"])
        for _ in range(30):
            time.sleep(0.5)
            try:
                with urllib.request.urlopen(endpoint + "/json/version", timeout=1):
                    return playwright.chromium.connect_over_cdp(endpoint)
            except (urllib.error.URLError, TimeoutError):
                continue
        raise RuntimeError("专用 Edge 启动后未能建立本地连接")


def read_detail(page, url, output):
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    main_id = url.rsplit("/", 1)[-1]
    page.locator(".liu_list > h4").filter(has_text=main_id).wait_for(timeout=25000)
    page.locator(".S_flow_record .liu_list > ul > li").first.wait_for(timeout=25000)
    if main_id not in text(page, ".liu_list > h4"):
        raise ValueError("详情单号不一致")
    timeline = []
    for node_index, node in enumerate(page.locator(".liu_list > ul > li").all()):
        unit_label, unit_name = split_label(text(node, ".department"))
        content_box = node.locator(".liuyan")
        timeline.append({
            "status": text(node, ".status_box .status, .status_box .duban"),
            "occurred_at": text(node, ".status_box .time"),
            "unit_label": unit_label,
            "unit_name": unit_name,
            "content_label": text(content_box.first, ":scope > div span") if content_box.count() else "",
            "content": text(node, ".liuyan > span"),
            "images": [],
        })
        for image_index, img in enumerate(node.locator(".liuyan img").all()):
            source = img.get_attribute("src")
            if not source:
                raise ValueError("图片缺少来源地址")
            response = page.request.get(source, timeout=30000)
            body = response.body()
            signatures = [(b"\xff\xd8\xff", "image/jpeg", ".jpg"),
                          (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
                          (b"GIF87a", "image/gif", ".gif"), (b"GIF89a", "image/gif", ".gif"),
                          (b"BM", "image/bmp", ".bmp")]
            kind = next(((mime, suffix) for signature, mime, suffix in signatures if body.startswith(signature)), None)
            if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
                kind = ("image/webp", ".webp")
            if not response.ok or not kind:
                raise ValueError("图片下载失败或文件内容不是支持的图片")
            mime, suffix = kind
            path = output.parent / "images" / main_id / f"{node_index + 1}-{image_index + 1}{suffix}"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            timeline[-1]["images"].append({"source_url": source,
                "local_path": path.relative_to(output.parent).as_posix(),
                "content_type": mime, "sha256": hashlib.sha256(body).hexdigest()})
    if not timeline or not all(n["status"] and DATE.fullmatch(n["occurred_at"]) for n in timeline):
        raise ValueError("进度状态或时间缺失")
    if not any((n["content"] or n["images"]) and n["status"] == "已提交" for n in timeline):
        raise ValueError("详情未读取到完整问题文字")
    if any("回复" in n["status"] and not (n["content"] or n["images"]) for n in timeline):
        raise ValueError("回复节点缺少文字，需人工核验是否为附件答复")
    header = text(page, ".S_flow_record .header .question")
    unit = split_label(header)[1]
    if not unit:
        raise ValueError("缺少详情单位名称")
    return {"consultation_id": main_id, "unit_name": unit, "source_url": url,
            "collected_at": now(), "timeline": timeline}


def collect(count, output):
    output = output.resolve()
    if not output.is_relative_to(PRIVATE.resolve()) or output.suffix != ".json":
        raise ValueError("原始会话输出必须是 data/private/ 内的 JSON 文件")
    if count < 1:
        raise ValueError("count 必须大于 0")
    batch = {"schema_version": 1, "source": HOME + "#/", "started_at": now(),
             "method": "Edge + Patchright，滚动咨询大厅并读取详情 DOM",
             "usage": "本地候选语料；可能含个人信息，未经审核不得发布或作为现行政策",
             "records": [], "failures": []}
    if output.exists():
        batch = json.loads(output.read_text(encoding="utf-8"))
        if batch.get("schema_version") != 1 or batch.get("source") != HOME + "#/":
            raise ValueError("已有文件不是本脚本同格式、同来源的数据包")
    records = {r["consultation_id"]: r for r in batch["records"]}
    if len(records) != len(batch["records"]):
        raise ValueError("已有数据单号重复")

    def save():
        batch.update(target_count=count, record_count=len(records), updated_at=now(),
                     complete=len(records) >= count, records=list(records.values()))
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(batch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(output)

    with sync_playwright() as p:
        browser = connect_edge(p)
        context = browser.contexts[0]
        try:
            existing = [page for page in context.pages if page.url.startswith(HOME) and page.locator(LINKS).count()]
            hall = existing[0] if existing else context.new_page()
            if not existing:
                hall.goto(HOME + "#/", wait_until="domcontentloaded", timeout=30000)
            try:
                hall.locator(LINKS).first.wait_for(timeout=15000)
            except BrowserTimeoutError:
                hall.goto("https://ehall.nbu.edu.cn/", wait_until="domcontentloaded", timeout=30000)
                print("请在专用 Edge 自行登录，并从办事大厅进入意见通。等待最多 10 分钟。", flush=True)
                deadline = time.monotonic() + 600
                while time.monotonic() < deadline:
                    ready = [page for page in context.pages if page.url.startswith(HOME) and page.locator(LINKS).count()]
                    if ready:
                        hall = ready[0]
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError("未检测到咨询大厅，登录未完成；未采集到的数据不算成功")
            attempted = {key for key, record in records.items() if all("images" in n for n in record["timeline"])}
            idle_rounds = consecutive_errors = 0
            while len(records) < count and idle_rounds < 5:
                urls = dict.fromkeys(hall.locator(LINKS).evaluate_all("els => els.map(e => e.href)"))
                pending = [url for url in urls if url.rsplit("/", 1)[-1] not in attempted]
                idle_rounds = 0 if pending else idle_rounds + 1
                for url in pending:
                    main_id = url.rsplit("/", 1)[-1]
                    if not re.fullmatch(r"\d+", main_id) or not url.startswith(HOME + "#/SFlowRecord/1/"):
                        raise ValueError("列表详情链接格式变化")
                    attempted.add(main_id)
                    detail = context.new_page()
                    try:
                        records[main_id] = read_detail(detail, url, output)
                        batch["failures"] = [f for f in batch["failures"] if f["consultation_id"] != main_id]
                        consecutive_errors = 0
                    except Exception as error:
                        batch["failures"] = [f for f in batch["failures"] if f["consultation_id"] != main_id]
                        batch["failures"].append({"consultation_id": main_id, "error_type": type(error).__name__})
                        consecutive_errors += 1
                        reason = str(error) if isinstance(error, ValueError) else type(error).__name__
                        print(f"详情失败 {main_id}: {reason}", flush=True)
                    finally:
                        detail.close()
                    save()
                    print(f"已保存 {len(records)}/{count}", flush=True)
                    if consecutive_errors >= 3:
                        raise RuntimeError("连续三条详情失败，停止并保留检查点；请检查登录或页面结构")
                    if len(records) >= count:
                        break
                    time.sleep(0.8)
                hall.locator(".am-list-view-scrollview").evaluate("el => { el.scrollTop = el.scrollHeight; el.dispatchEvent(new Event('scroll')); }")
                time.sleep(1.5)
            save()
            if len(records) < count:
                raise RuntimeError(f"列表未再提供新详情，仅保存 {len(records)}/{count}，不能标记完成")
            print(f"完成：{len(records)} 条，保存在 {output}", flush=True)
        finally:
            save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--output", type=Path, default=PRIVATE / "yjt/conversations.json")
    args = parser.parse_args()
    collect(args.count, args.output)
