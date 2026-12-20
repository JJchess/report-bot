"""Render the local review without private prompts, message IDs or commit titles."""
import json
import re
from datetime import datetime
from html import escape
from pathlib import Path

_STATUS = {"queued": "待处理", "running": "制作中", "retry": "等待重试",
           "blocked": "需要处理", "ready": "可审阅", "skipped": "无需录屏"}
_PAGE = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")


def _time(iso):
    return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M") if iso else "尚无记录"


def split_heading(title):
    title = re.sub(r"^v\d+\.\d+\.\d+｜", "", title)
    category, _, label = title.partition("｜")
    if category not in ("Debug", "Update", "BigBang") or not label.strip() or "｜" in label:
        return "", title
    return category, label.strip()


def _read(root, path):
    f = root / path
    if f.resolve() != f.absolute() or f.stat().st_nlink != 1:
        raise ValueError("Unsafe review file")
    return f.read_text(encoding="utf-8-sig").strip()


def _video(src, label, preload="none"):
    return (f'<video controls playsinline preload="{preload}" aria-label="{escape(label)}" '
            f'src="{src}.mp4"></video>')


def _compare(job, name, public, src, copy):
    drafts = []
    for change in job.get("revisions", []):
        folder = change["source"]
        if change["clip"] != name or not re.fullmatch(job["sha"] + r"(?:-r[1-9][0-9]*)?", folder):
            continue
        old = f"{folder}/{name}"
        prev = _read(public, old + ".txt")
        drafts.append(f"""<details><summary>对比第 {len(drafts) + 1} 稿和当前稿</summary><div class="compare">
<div><h3>历史稿</h3>{_video(old, "历史稿")}<p class="copy">{escape(prev)}</p></div>
<div><h3>当前稿</h3>{_video(src, "当前稿")}<p class="copy">{escape(copy)}</p></div></div></details>""")
    return "".join(reversed(drafts))


def _clip(job, name, public, folder, data):
    src = f"{folder}/{name}"
    full = _read(public, src + ".txt")
    title, _, copy = full.partition("\n")
    category, title = split_heading(title)
    frames = []
    for i, cue in enumerate(data["frames"], 1):
        start, end = float(cue["start"]), float(cue["end"])
        if not 0 <= start < end < 86400:
            raise ValueError("Invalid timestamp")
        minutes, seconds = divmod(int(start), 60)
        frames.append(f"""<button class="cue" data-start="{start}" data-end="{end}">
<img loading="lazy" alt="" src="{folder}/frames/{name}/{i}.jpg">
<span><time>{minutes:02}:{seconds:02}</time>{escape(cue["text"])}</span></button>""")
    files = []
    for suffix, kind in ((".mp4", "带字幕视频"), ("-clean.mp4", "无字幕视频"), (".srt", "字幕"), (".txt", "文案")):
        digest = escape(data["sha256"][name + suffix])
        files.append(f'<div><a download href="{src}{suffix}">{kind}</a><code>{digest}</code></div>')
    comparisons = _compare(job, name, public, src, full)
    return f"""<article><div class="title"><span class="category">{category}</span><h2>{escape(title)}</h2></div>
<div class="player"><div>{_video(src, title, "metadata")}
<div class="controls"><button class="toggle" aria-pressed="false">隐藏字幕</button>
<a class="push" download href="{src}.mp4">下载视频</a><a download href="{src}.srt">下载字幕</a></div></div>
<div><h3>更新文案</h3><p class="copy">{escape(copy.strip())}</p>
<div class="clip-top"><h3>操作回放</h3><small>点击画面跳转</small></div>
<div class="frames">{"".join(frames)}</div></div></div>{comparisons}
<details><summary>文件与 SHA-256 校验值</summary><div class="hashes">{"".join(files)}</div></details></article>"""


def render(jobs, last_scan, version, error, public: Path):
    latest = f"最新版本　v{escape(version)}" if version else "尚无版本"
    parts = [f'<span class="meta">{latest}　　上次检查　{_time(last_scan)}</span></header><main>']
    if error:
        parts.append(f'<p class="blocked" role="alert">{escape(error)}</p>')
    if not jobs:
        parts.append("<p>暂无更新记录</p>")
    for job in sorted(jobs, key=lambda j: tuple(map(int, j["version"].split("."))) if j.get("version") else (float("inf"),)):
        sha, status = job["sha"], job["status"]
        folder = job.get("folder", sha)
        if not re.fullmatch(r"[a-f0-9]{40}", sha) or not re.fullmatch(sha+r"(?:-r[1-9][0-9]*)?", folder):
            continue
        state = _STATUS.get(status, "状态待核实")
        release = f'v{escape(job["version"])}' if job.get("version") else "等待版本标签"
        ready = status == "ready" or job.get("revision")
        parts.append(f'<section id="r{sha}"><nav><b>{release}</b>'
                     f'<span class="{escape(status)}">{state}</span><span>{_time(job["created"])}</span>'
                     f'<span>{int(job["count"])} 个提交　<code>{sha[:8]}</code></span>')
        if ready:
            parts.append(f'<a class="push" href="{folder}/manifest.json">查看清单</a>'
                         f'<a download href="{folder}/report.zip">下载整包</a>')
        parts.append("</nav>")
        if job.get("reason"):
            parts.append(f'<p>{escape(job["reason"])}</p>')
        if job.get("revision"):
            parts.append("<p><small>修改完成前保留上一稿。</small></p>")
        if ready:
            try:
                clips = json.loads(_read(public, folder + "/manifest.json"))["clips"]
                for name in job["clips"]:
                    if re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", name):
                        parts.append(_clip(job, name, public, folder, clips[name]))
            except (OSError, KeyError, ValueError, TypeError):
                parts.append('<p class="blocked">无法读取稿件，请核对文件和清单。</p>')
        parts.append("</section>")
    return _PAGE.replace("<!-- report -->", "".join(parts) + "</main>")


# The default Python file server doesn't support seeking in MP4 files. Serve only
# files created by the review archive writer, even if this directory has siblings.
_CLIP = r"[a-zA-Z0-9_-]{1,80}"
_ASSET = re.compile(
    r"/[a-f0-9]{40}(?:-r[1-9][0-9]*)?/(?:manifest\.json|report\.zip|"
    rf"{_CLIP}(?:(?:-clean)?\.mp4|\.srt|\.txt)|frames/{_CLIP}/[1-9][0-9]*\.jpg)"
)


def _byte_range(header, size):
    """Accept a single start-end, start- or -length interval, inclusive."""
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", header.strip(), re.I)
    if not match or not any(match.groups()):
        raise ValueError
    left, right = match.groups()
    start = int(left) if left else max(0, size - int(right))
    end = min(int(right), size - 1) if left and right else size - 1
    if start > end:
        raise ValueError
    return start, end


def review_server(directory, port=4177):
    import http.server

    root = Path(directory).resolve(strict=True)
    if not (root / "index.html").is_file():
        raise ValueError("Expected a generated review directory with index.html")

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # Don't write review URLs or file names to the service log.

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if not re.fullmatch(r"(?:localhost|127\.0\.0\.1)(?::[0-9]+)?", self.headers.get("Host", ""), re.I):
                return self.send_error(403)
            route = self.path.partition("?")[0]
            if route in ("/", "/index.html"):
                path = root / "index.html"
            elif _ASSET.fullmatch(route):
                path = root / route[1:]
            else:
                return self.send_error(404)
            try:
                if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1:
                    return self.send_error(404)
                data = path.open("rb")
            except (OSError, RuntimeError):
                return self.send_error(404)
            with data:
                size = data.seek(0, 2)
                interval = self.headers.get("Range") if self.command == "GET" else None
                try:
                    start, end = _byte_range(interval, size) if interval else (0, size - 1)
                except ValueError:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                data.seek(start)
                remaining = end - start + 1
                self.send_response(206 if interval else 200)
                if interval:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                media = {".mp4": "video/mp4", ".jpg": "image/jpeg", ".zip": "application/zip",
                         ".html": "text/html; charset=utf-8", ".json": "application/json"}
                self.send_header("Content-Type", media.get(path.suffix, "text/plain; charset=utf-8"))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(remaining))
                self.end_headers()
                if self.command != "HEAD":
                    try:
                        while remaining and (block := data.read(min(65536, remaining))):
                            self.wfile.write(block)
                            remaining -= len(block)
                    except (BrokenPipeError, ConnectionResetError):
                        pass  # The browser cancelled an earlier seek.

    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Serve a generated review on loopback.")
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--port", default=4177, type=int)
    options = parser.parse_args()
    with review_server(options.directory, options.port) as server:
        print(f"http://localhost:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
