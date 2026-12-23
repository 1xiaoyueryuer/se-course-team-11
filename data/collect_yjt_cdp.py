"""直接 CDP 采集：pip install websocket-client；python data/collect_yjt_cdp.py。

复用本次专用 Edge，逐条开页、保存文字和图片、关页；默认排除首批 200 条。
不依赖 Patchright/Playwright/Selenium；原始资料仅保存到 data/private/。
"""

import argparse
import base64
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

import websocket


ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "data/private"
HOME = "https://yjtnew.nbu.edu.cn/h5_separation/push_to_talk/index.html"
ENDPOINT = "http://127.0.0.1:9224"
COMMANDS = Counter()
LINKS_JS = "[...document.querySelectorAll('a[href*=\"/SFlowRecord/1/\"]')].map(a=>a.href)"
SNAPSHOT_JS = r"""(expected => {
  const root = document.querySelector('.S_flow_record');
  const header = root?.querySelector('.liu_list > h4');
  if (!header || !header.innerText.includes(expected)) return null;
  const txt = (node, css) => node.querySelector(css)?.innerText.trim() || '';
  const split = value => {
    const match = value.match(/^([^：:]+)[：:]\s*([\s\S]*)$/);
    return match ? [match[1].trim(), match[2].trim()] : ['', value.trim()];
  };
  const timeline = [...root.querySelectorAll('.liu_list > ul > li')].map(node => {
    const [unit_label, unit_name] = split(txt(node, '.department'));
    return {status: txt(node, '.status_box .status, .status_box .duban'),
      occurred_at: txt(node, '.status_box .time'), unit_label, unit_name,
      content_label: txt(node, '.liuyan > div span'), content: txt(node, '.liuyan > span'),
      image_sources: [...node.querySelectorAll('.liuyan img')].map(img=>img.src)};
  });
  if (!timeline.length) return null;
  return {consultation_id: expected,
    unit_name: split(txt(root, '.header .question'))[1], timeline};
})"""
IMAGE_JS = r"""async source => {
  const url = new URL(source, location.href);
  if (url.origin !== location.origin) throw new Error('会话图片来源超出本站范围');
  const response = await fetch(url.href, {credentials:'same-origin', signal:AbortSignal.timeout(25000)});
  if (!response.ok) throw new Error('图片 HTTP ' + response.status);
  const bytes = new Uint8Array(await response.arrayBuffer());
  let binary = '';
  for (let i=0; i<bytes.length; i+=32768) binary += String.fromCharCode(...bytes.subarray(i,i+32768));
  return btoa(binary);
}"""


def now():
    return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")


def endpoint(path):
    with urllib.request.urlopen(ENDPOINT + path, timeout=3) as response:
        return json.load(response)


class CDP:
    """一个 WebSocket、顺序请求；事件不误当作命令响应。"""

    def __init__(self, url):
        self.socket = websocket.create_connection(url, timeout=35, suppress_origin=True)
        self.next_id = 0

    def call(self, method, **params):
        self.next_id += 1
        COMMANDS[method] += 1
        self.socket.send(json.dumps({"id": self.next_id, "method": method, "params": params}))
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            reply = json.loads(self.socket.recv())
            if reply.get("id") != self.next_id:
                continue
            if "error" in reply:
                raise RuntimeError(f"{method}: {reply['error']['message']}")
            return reply.get("result", {})
        raise TimeoutError(f"{method} 响应超时")

    def evaluate(self, expression):
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True,
                           awaitPromise=True, timeout=30000)
        if "exceptionDetails" in result:
            error = result["exceptionDetails"]
            raise RuntimeError(error.get("exception", {}).get("description", error["text"]))
        return result["result"].get("value")

    def close(self):
        self.socket.close()


def page_socket(target_id):
    for _ in range(20):
        target = next((t for t in endpoint("/json/list") if t["id"] == target_id), None)
        if target:
            return CDP(target["webSocketDebuggerUrl"])
        time.sleep(0.2)
    raise TimeoutError("新建详情页的 CDP 端点未就绪")


def wait_value(page, expression, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = page.evaluate(expression)
            if value:
                return value
        except RuntimeError as error:
            if not any(message in str(error) for message in ("Cannot find context", "Execution context was destroyed")):
                raise
        time.sleep(0.25)
    raise TimeoutError("等待目标页面内容超时")


def connect_browser():
    try:
        info = endpoint("/json/version")
    except (urllib.error.URLError, TimeoutError):
        executable = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
        if not executable.exists():
            raise RuntimeError("找不到 Microsoft Edge")
        subprocess.Popen([str(executable), "--user-data-dir=" + str(ROOT / "work/yjt-edge-profile"),
                          "--remote-debugging-port=9224", "--no-first-run", "--new-window", HOME + "#/"])
        for _ in range(30):
            time.sleep(0.5)
            try:
                info = endpoint("/json/version")
                break
            except (urllib.error.URLError, TimeoutError):
                continue
        else:
            raise RuntimeError("专用 Edge 调试端口未就绪")
    return CDP(info["webSocketDebuggerUrl"]), info["Browser"]


def find_hall(browser):
    targets = browser.call("Target.getTargets")["targetInfos"]
    for target in targets:
        if target["type"] == "page" and target["url"].startswith(HOME) and "/SFlowRecord/" not in target["url"]:
            page = page_socket(target["targetId"])
            if wait_value(page, LINKS_JS):
                return page
            page.close()
    raise RuntimeError("没有已登录的咨询大厅。请在专用 Edge 从办事大厅进入意见通后重新运行。")


def image_type(body):
    for signature, mime, suffix in [(b"\xff\xd8\xff", "image/jpeg", ".jpg"),
            (b"\x89PNG\r\n\x1a\n", "image/png", ".png"), (b"GIF87a", "image/gif", ".gif"),
            (b"GIF89a", "image/gif", ".gif"), (b"BM", "image/bmp", ".bmp")]:
        if body.startswith(signature):
            return mime, suffix
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp", ".webp"
    raise ValueError("下载内容不是支持的图片")


def read_current_detail(page, url, output):
    """读取已打开的详情；必须等到页面单号与目标一致。"""
    main_id = url.rsplit("/", 1)[-1]
    record = wait_value(page, f"({SNAPSHOT_JS})({json.dumps(main_id)})", timeout=45)
    if not record["unit_name"]:
        raise ValueError("详情单位缺失")
    for node_index, node in enumerate(record["timeline"]):
        datetime.strptime(node["occurred_at"], "%Y-%m-%d %H:%M:%S")
        if not node["status"]:
            raise ValueError("详情进度状态缺失")
        node["images"] = []
        for image_index, source in enumerate(node.pop("image_sources")):
            body = base64.b64decode(page.evaluate(f"({IMAGE_JS})({json.dumps(source)})"), validate=True)
            mime, suffix = image_type(body)
            path = output.parent / "images" / main_id / f"{node_index+1}-{image_index+1}{suffix}"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            node["images"].append({"source_url": source,
                "local_path": path.relative_to(output.parent).as_posix(),
                "content_type": mime, "sha256": hashlib.sha256(body).hexdigest()})
    if not any(n["status"] == "已提交" and (n["content"] or n["images"]) for n in record["timeline"]):
        raise ValueError("没有读取到完整问题")
    if any("回复" in n["status"] and not (n["content"] or n["images"]) for n in record["timeline"]):
        raise ValueError("回复缺少文字或图片")
    record.update(source_url=url, collected_at=now())
    return record


def read_detail(browser, url, output):
    # 直接带地址开页，避免新建 about:blank 后立即导航偶发停在空白页。
    target_id = browser.call("Target.createTarget", url=url)["targetId"]
    page = None
    started = time.perf_counter()
    try:
        page = page_socket(target_id)
        record = read_current_detail(page, url, output)
        return record, time.perf_counter() - started
    finally:
        if page:
            page.close()
        browser.call("Target.closeTarget", targetId=target_id)


def scan_catalog(hall, limit):
    """扫描真实列表，保留单位及链接；虚拟列表按可视高度逐段滚动。"""
    hall.evaluate("document.querySelector('.am-list-view-scrollview').scrollTop=0")
    time.sleep(.5)
    catalog = {}
    idle = 0
    for _ in range(limit * 3):
        items = hall.evaluate("[...document.querySelectorAll('a.m_flex[href*=\"/SFlowRecord/1/\"]')].map(a=>({url:a.href,unit:a.innerText.split('\\n')[0].trim()}))")
        fresh = 0
        for item in items:
            if item['url'] not in catalog:
                catalog[item['url']] = item
                fresh += 1
                if len(catalog) >= limit:
                    break
        if fresh and len(catalog) // 100 != (len(catalog)-fresh) // 100:
            print(f"已扫描 {len(catalog)} 条列表，{len({i['unit'] for i in catalog.values()})} 个单位标签", flush=True)
        if len(catalog) >= limit:
            break
        bottom = hall.evaluate("(() => {const e=document.querySelector('.am-list-view-scrollview');if(!e)throw Error('滚动容器缺失');const bottom=e.scrollTop+e.clientHeight>=e.scrollHeight-5;e.scrollBy(0,e.clientHeight*.85);e.dispatchEvent(new Event('scroll'));return bottom})()")
        idle = idle+1 if bottom and not fresh else 0
        if idle >= 10:
            break
        time.sleep(.5 if fresh else 1)
    if not catalog:
        raise RuntimeError('列表未提供可核实的咨询链接')
    return list(catalog.values())


def balanced_urls(catalog, existing, excluded):
    """按单位当前样本数轮流选取；同单位保留列表中的时间顺序。"""
    counts = Counter(r['unit_name'] for r in existing)
    groups = {}
    for item in reversed(catalog):
        if item['url'].rsplit('/', 1)[-1] not in excluded:
            groups.setdefault(item['unit'], []).append(item['url'])
    result = []
    while groups:
        unit = min(groups, key=lambda name: (counts[name], name))
        result.append(groups[unit].pop())
        counts[unit] += 1
        if not groups[unit]:
            del groups[unit]
    return result


def collect(count, output, exclude, *, balanced=False, scan_limit=3000, reuse_page=False):
    output, exclude = output.resolve(), exclude.resolve()
    if not output.is_relative_to(PRIVATE.resolve()) or output.suffix != ".json" or output == exclude:
        raise ValueError("输出须为 data/private/ 内的独立 JSON，不得覆盖首批")
    if count < 1:
        raise ValueError("count 必须大于 0")
    old_bytes = exclude.read_bytes()
    old_ids = {r["consultation_id"] for r in json.loads(old_bytes)["records"]}
    batch = {"schema_version": 1, "source": HOME + "#/", "method": "直接 CDP WebSocket；无浏览器自动化框架",
             "started_at": now(), "usage": "本地候选语料；未经脱敏及采用审核不得发布或作为现行政策",
             "excluded_ids": sorted(old_ids), "excluded_file_sha256": hashlib.sha256(old_bytes).hexdigest(),
             "records": [], "failures": [], "runs": []}
    if output.exists():
        batch = json.loads(output.read_text(encoding="utf-8"))
        if batch.get("source") != HOME + "#/" or set(batch.get("excluded_ids", [])) != old_ids:
            raise ValueError("已有数据的来源或排除单号与本次不一致")
    records = {r["consultation_id"]: r for r in batch["records"]}
    if len(records) != len(batch["records"]) or old_ids.intersection(records):
        raise ValueError("本批有重复单号或与首批重合")
    if len(records) > count:
        raise ValueError('已有记录超过本次上限，不截断或覆盖')
    run = {"started_at": now(), "new_records": 0, "detail_seconds": []}
    batch.setdefault("runs", []).append(run)
    started = time.perf_counter()

    def save():
        batch.update(record_count=len(records), target_count=count, records=list(records.values()),
                     complete=len(records) >= count and (balanced or not batch["failures"]), updated_at=now())
        run.update(elapsed_seconds=round(time.perf_counter()-started, 3), cdp_commands=dict(COMMANDS))
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(batch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(output)

    browser = hall = detail_page = None
    detail_target = None
    try:
        browser, run["browser"] = connect_browser()
        hall = find_hall(browser)
        print("直连已就绪：HTTP 发现端点 → WebSocket → CDP JSON 命令。", flush=True)
        attempted = old_ids | set(records)
        candidates = []
        if balanced:
            attempted.update(f['consultation_id'] for f in batch['failures'])
            if hall.evaluate("document.querySelector('.search_all')?.innerText.includes('取消')"):
                hall.evaluate("document.querySelector('.search_all').click()")
                time.sleep(1)
            if not hall.evaluate("document.querySelector('[role=tab][aria-selected=true]')?.innerText==='全部'"):
                hall.evaluate("[...document.querySelectorAll('[role=tab]')].find(e=>e.innerText==='全部').click()")
                time.sleep(1)
            catalog_path = output.with_suffix('.catalog.json')
            if catalog_path.exists():
                catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
            else:
                catalog = scan_catalog(hall, scan_limit)
                catalog_path.write_text(json.dumps(catalog,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            candidates = balanced_urls(catalog, json.loads(old_bytes)['records']+list(records.values()), attempted)
            print(f"候选池 {len(candidates)} 条；本批已保存 {len(records)}/{count}",flush=True)
        if reuse_page and len(records) < count:
            detail_target = browser.call('Target.createTarget',url=HOME+'#/')['targetId']
            detail_page = page_socket(detail_target)
            wait_value(detail_page,"!!document.querySelector('.tab_box')",timeout=60)
        idle_rounds = failures = 0
        seen_links = set()
        while len(records) < count and idle_rounds < 5:
            urls = dict.fromkeys(candidates if balanced else hall.evaluate(LINKS_JS))
            pending = [url for url in urls if url.rsplit("/", 1)[-1] not in attempted]
            fresh = set(urls) - seen_links
            seen_links.update(urls)
            if fresh:
                idle_rounds = 0
            for url in pending:
                main_id = url.rsplit("/", 1)[-1]
                if not main_id.isdigit() or not url.startswith(HOME + "#/SFlowRecord/1/"):
                    raise ValueError("咨询大厅链接格式变化")
                attempted.add(main_id)
                try:
                    if detail_page:
                        detail_started = time.perf_counter()
                        detail_page.evaluate("location.hash='#/';true")
                        wait_value(detail_page,"!!document.querySelector('.tab_box')&&!document.querySelector('.S_flow_record')")
                        detail_page.evaluate('location.hash='+json.dumps(url.split('#',1)[1])+';true')
                        record = read_current_detail(detail_page,url,output)
                        seconds = time.perf_counter()-detail_started
                    else:
                        record, seconds = read_detail(browser, url, output)
                    records[main_id] = record
                    batch["failures"] = [f for f in batch["failures"] if f["consultation_id"] != main_id]
                    run["new_records"] += 1
                    run["detail_seconds"].append(round(seconds, 3))
                    failures = 0
                    print(f"已保存 {len(records)}/{count}；{record['unit_name']}；{seconds:.2f}s", flush=True)
                except (OSError, RuntimeError, TimeoutError, ValueError, websocket.WebSocketException) as error:
                    batch["failures"].append({"consultation_id": main_id, "error": str(error)[:200]})
                    failures += 1
                    print(f"详情失败 {main_id}：{str(error)[:200]}", flush=True)
                save()
                if failures >= 3:
                    raise RuntimeError("连续三条详情失败，停止并保留检查点")
                if len(records) >= count:
                    break
                time.sleep(0.4 if reuse_page else 0.8)
            if len(records) < count:
                if balanced:
                    break
                bottom = hall.evaluate("(() => {const el=document.querySelector('.am-list-view-scrollview'); if(!el) throw new Error('滚动容器缺失'); const bottom=el.scrollTop+el.clientHeight>=el.scrollHeight-5; el.scrollBy(0,el.clientHeight*0.85); el.dispatchEvent(new Event('scroll')); return bottom;})()")
                idle_rounds = idle_rounds + 1 if bottom and not fresh else 0
                time.sleep(1.5)
        if len(records) < count or (batch["failures"] and not balanced):
            raise RuntimeError(f"本批仅 {len(records)}/{count}，失败 {len(batch['failures'])} 条，尚未完成")
        print(f"完成：新增 {len(records)} 条，与首批交集为 0；保存于 {output}", flush=True)
    finally:
        save()
        if detail_page:
            detail_page.close()
        if detail_target and browser:
            browser.call('Target.closeTarget',targetId=detail_target)
        if hall:
            hall.close()
        if browser:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--output", type=Path, default=PRIVATE / "yjt_cdp/conversations.json")
    parser.add_argument("--exclude", type=Path, default=PRIVATE / "yjt/conversations.json")
    parser.add_argument('--balanced',action='store_true',help='先扫描列表，再按单位分散选取；失败候选不计入交付')
    parser.add_argument('--scan-limit',type=int,default=3000,help='均衡采集时最多扫描的不同列表单号')
    parser.add_argument('--reuse-page',action='store_true',help='独立详情页经大厅路由卸载旧组件后复用')
    args = parser.parse_args()
    if args.scan_limit < 1:
        parser.error('--scan-limit 必须大于 0')
    collect(args.count, args.output, args.exclude,balanced=args.balanced,scan_limit=args.scan_limit,reuse_page=args.reuse_page)
