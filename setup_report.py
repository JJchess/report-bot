#!/usr/bin/env python3
"""Install Report Bot from an npm package or a source checkout."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
HOME = Path.home()
DEST = HOME / '.local/share/report-bot'
CONFIG = HOME / '.config/report-bot'
STATE = HOME / '.local/state/report-bot'
UNITS = HOME / '.config/systemd/user'
TOOLS = DEST / 'tools/node_modules/.bin'
BINDING = STATE / 'ivan/binding.json'
TIMER = 'report-bot-scan.timer'
WORKER = 'report-bot-worker.service'
FEISHU = 'report-bot-feishu.service'
SYSTEM = ['systemctl', '--user']


def serve(directory, port):
    from review import review_server

    try:
        server = review_server(directory, port)
    except OSError as error:
        if error.errno != errno.EADDRINUSE:
            raise
        server = review_server(directory, 0)
    with server:
        print(f'http://localhost:{server.server_port}/', flush=True)
        print('按 Ctrl+C 关闭预览。', flush=True)
        server.serve_forever()


def demo(port):
    from review import render

    archive = HERE / '.github/assets/sample.zip'
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        sha = hashlib.sha256(archive.read_bytes()).hexdigest()[:40]
        with zipfile.ZipFile(archive) as package:
            package.extractall(root / sha)
            manifest = json.loads(package.read('manifest.json'))
        shutil.copyfile(archive, root / sha / 'report.zip')
        job = dict(sha=sha, version=manifest['version'], status='ready', count=1, created='',
                   reason='内置示例，未读取你的项目。', clips=list(manifest['clips']))
        (root / 'index.html').write_text(render([job], '', job['version'], '', root))
        serve(root, port)


def output(*args, cwd=None):
    return sp.check_output(args, cwd=cwd, text=True, stderr=sp.DEVNULL).rstrip('\n')


def project():
    try:
        repo = Path(output('git', 'rev-parse', '--show-toplevel'))
        ref = output('git', 'symbolic-ref', '-q', 'HEAD')
        head = output('git', 'rev-parse', '--verify', 'HEAD')
    except (FileNotFoundError, sp.CalledProcessError):
        raise ValueError('请安装 Git，进入已有提交的项目并切到要跟踪的本地分支。') from None
    if (not ref.startswith('refs/heads/') or len(head) != 40
            or output('git', 'rev-parse', '--is-shallow-repository') != 'false'):
        raise ValueError('请选择完整的 SHA-1 Git 仓库和本地分支。')
    queue = STATE / 'queue.json'
    if queue.exists():
        source = json.loads(queue.read_text()).get('source')
        if source != dict(repo=str(repo), ref=ref):
            raise ValueError('此账户已在跟踪其他仓库或分支，保留原队列。')
    return repo, ref


def env_line(key, value):
    if not value.isprintable():
        raise ValueError('路径和命令必须是可打印的单行文本。')
    return key + '=' + json.dumps(value, ensure_ascii=False) + '\n'


def keep(path, data):
    """Only create new files or reuse exact matches, including on interrupted installs."""
    if path.is_symlink() or (path.exists() and path.read_bytes() != data):
        raise ValueError(f'已有不同内容，保留原文件。请先核对 {path}')
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as file:
            file.write(data)


def runtime():
    # npx can evict its cache, so systemd must run a persistent copy.
    files = json.loads((HERE / 'package.json').read_text())['files']
    for pattern in files:
        for src in HERE.glob(pattern):
            if src.suffix in ('.py', '.html', '.md', '.mjs', '.json') and not src.name.startswith('setup_'):
                keep(DEST / src.relative_to(HERE), src.read_bytes())


def preflight():
    if not sys.platform.startswith('linux') or sys.version_info < (3, 12):
        raise ValueError('常驻安装需要 Linux 和 Python 3.12+，可用 demo 先看示例。')
    try:
        output(*SYSTEM, 'show', '--property=Version', '--value')
    except (FileNotFoundError, sp.CalledProcessError):
        raise ValueError('当前终端无法连接 systemd 用户服务，请用有用户会话的 Linux 账户登录。') from None
    if (not shutil.which('node') or not shutil.which('npm')
            or int(output('node', '-p', 'process.versions.node.split(".")[0]')) < 20):
        raise ValueError('请先安装 Node.js 20+ 和 npm。')
    if (not all(shutil.which(c) for c in ('ffmpeg', 'ffprobe', 'fc-match'))
            or 'libx264' not in output('ffmpeg', '-hide_banner', '-encoders')
            or 'drawtext' not in output('ffmpeg', '-hide_banner', '-filters')
            or 'Noto Sans CJK SC' not in output('fc-match', '-f', '%{family}', 'Noto Sans CJK SC')):
        raise ValueError('需要 FFmpeg（libx264、drawtext）、ffprobe 和中文字体。Debian / Ubuntu 可运行\n'
                         'sudo apt-get install ffmpeg fontconfig fonts-noto-cjk')


def install_deps(feishu):
    packages = []
    if not shutil.which('codex'):
        packages.append('@openai/codex')
    if feishu and not shutil.which('lark-cli'):
        packages.append('@larksuite/cli')
    if packages:
        sp.run(['npm', 'install', '--prefix', str(DEST / 'tools'), '--no-fund', '--no-audit', *packages],
               cwd=DEST, check=True)
    if sp.run(['codex', 'login', 'status'], capture_output=True).returncode:
        print('请按终端提示打开 Codex 登录链接并输入设备码。')
        sp.run(['codex', 'login', '--device-auth'], check=True)
        sp.run(['codex', 'login', 'status'], capture_output=True, check=True)
    skill = DEST / 'skills/record-update'
    playwright = skill / 'node_modules/.bin/playwright'
    if not playwright.exists():
        sp.run(['npm', 'ci', '--no-audit', '--no-fund'], cwd=skill, check=True)
    sp.run([playwright, 'install', '--only-shell', 'chromium'], cwd=skill, check=True)


def unit_files(feishu):
    commands = ['python3', 'node', 'npm', 'codex', 'ffmpeg', 'ffprobe', 'fc-match', 'git']
    for src in sorted((HERE / 'systemd').glob('report-bot-*')):
        if src.name == FEISHU and not feishu:
            continue
        text = src.read_text()
        if 'Environment=PATH=' in text:
            needed = ['python3', 'node', 'lark-cli', 'ffprobe', 'ffmpeg'] if src.name == FEISHU else commands
            paths = list(dict.fromkeys(str(Path(shutil.which(c)).parent) for c in needed))
            if any(not p.startswith('/') or not p.isprintable() or any(c in p for c in '%:"\\') for p in paths):
                raise ValueError('无法将工具路径安全地写入用户服务。')
            path = ':'.join(paths + ['%h/.local/bin', '/usr/local/bin', '/usr/bin', '/bin'])
            text = text.replace('Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin',
                                f'Environment="PATH={path}"')
        keep(UNITS / src.name, text.encode())


def setup_bot(group, app_id):
    import setup_feishu as fs

    app = fs.connect(CONFIG / 'lark', app_id)
    fs.authorize(app, group)
    binding = json.loads((HERE / 'binding.example.json').read_text())
    binding.update(fs.pair(app))
    if group:
        binding.update(fs.select_group(app))
    print('配对成功。启动后，这个项目的已有成片和新成片都会上传到飞书并私发给配对账号。')
    if binding['allow_publish']:
        print(f"仅在私聊批准后投递到「{fs.safe_name(binding['group_name'])}」({binding['group'][-6:]})。")
    else:
        print('仅私聊，群发关闭。')
    if input('启用飞书审阅？[y/N]  ').strip().lower() not in ('y', 'yes'):
        return False
    binding['enabled'] = True
    return binding


def preview_command(repo):
    package = repo / 'package.json'
    if package.exists() and 'preview:demo' in json.loads(package.read_text()).get('scripts', {}):
        return 'npm run preview:demo -- --host 127.0.0.1 --port "$PORT"'
    return ''


def activate(binding):
    services = [TIMER, WORKER]
    sp.run([*SYSTEM, 'daemon-reload'], check=True)
    sp.run([*SYSTEM, 'start', 'report-bot-scan.service'], check=True)
    sp.run([*SYSTEM, 'enable', '--now', *services], check=True)
    if binding:
        keep(BINDING, json.dumps(binding, ensure_ascii=False, indent=2).encode())
        sp.run([*SYSTEM, 'enable', '--now', FEISHU], check=True)
        services.append(FEISHU)
    for unit in services:
        sp.run([*SYSTEM, 'is-active', '--quiet', unit], check=True)
    print('已启动。每 5 分钟检查本地分支，从首次扫描后的新版本标签开始制作。')
    print('请确保发布流程将分支和 vX.Y.Z 标签同步到本机。')
    print('查看状态和审阅页可用同一命令，末尾分别加 status 或 review。')
    if shutil.which('loginctl') and sp.run(['loginctl', 'show-user', str(os.getuid()), '-p', 'Linger',
                                            '--value'], capture_output=True).stdout.strip() == b'no':
        print('如需退出 SSH 后继续运行，请执行  loginctl enable-linger "$USER"')


def init(dry_run, port, app_id):
    if not dry_run:
        if not sys.stdin.isatty():
            raise ValueError('请在交互终端启动，或用 --dry-run 只检查项目。')
        print('Report Bot\n\n  1  飞书私聊审阅\n  2  私聊批准后发群\n  3  仅在本机录制\n  4  先看示例，不安装\n')
        mode = input('选择方式 [1]  ').strip() or '1'
        if mode == '4':
            return demo(port)
        if mode not in ('1', '2', '3'):
            raise ValueError('请输入 1 到 4。')
    repo, ref = project()
    project_config = (env_line('REPORT_REPO', str(repo)) + env_line('REPORT_REF', ref)).encode()
    print(f'跟踪 {repo}   {ref[11:]}')
    cmd = preview_command(repo)
    if dry_run:
        print('预览命令  ' + (cmd or '需提供离线 /demo 启动命令'))
        print('只检查项目，未写配置或启动服务。')
        return
    if BINDING.exists() or (BINDING.parent / 'identity.json').exists():
        raise ValueError('已有飞书绑定，保留原配置。请用 status 查看服务状态。')
    preflight()
    project_file = CONFIG / 'project.env'
    worker_file = CONFIG / 'worker.env'
    if project_file.exists() and project_file.read_bytes() != project_config:
        raise ValueError(f'保留已有项目，请核对 {project_file}')
    if worker_file.exists():
        print(f'沿用已配置的预览命令  {worker_file}')
    else:
        print('预览须在项目归档中离线启动，在 127.0.0.1 的 $PORT 提供隔离数据的 /demo。')
        if cmd:
            print('检测到启动命令  ' + cmd)
        else:
            cmd = input('请输入项目的演示启动命令  ').strip()
        if not cmd:
            raise ValueError('需要项目的演示启动命令，未安装服务。')
    feishu = mode != '3'
    print('将安装缺少的录制工具、Chromium 和用户服务。Codex 会读取项目归档并制作视频。')
    if feishu:
        print('使用专用飞书应用。首次自动引导创建，已有应用可退出后加 --app-id cli_… 重跑。')
    if input('确认项目可信并继续？[y/N]  ').strip().lower() not in ('y', 'yes'):
        return
    keep(project_file, project_config)
    if not worker_file.exists():
        keep(worker_file, env_line('REPORT_PREVIEW_CMD', cmd).encode())
    runtime()
    install_deps(feishu)
    unit_files(feishu)
    binding = setup_bot(mode == '2', app_id) if feishu else None
    if feishu and not binding:
        print('未启用飞书，继续启动本机录制。')
    activate(binding)


def main():
    os.umask(0o077)
    # Do not let npx's project-local executables act as credential helpers or system services.
    os.environ['PATH'] = os.pathsep.join([str(TOOLS)] + [p for p in os.get_exec_path()
                                          if p.startswith('/') and 'node_modules' not in Path(p).parts])
    for name in list(os.environ):
        if name.startswith(('LARK_', 'LARKSUITE_', 'FEISHU_', 'REPORT_')) or name in ('CODEX_HOME', 'OPENAI_API_KEY'):
            del os.environ[name]
    parser = argparse.ArgumentParser(description='安装 Report Bot 或查看本机审阅页')
    parser.add_argument('action', nargs='?', default='init', choices=('init', 'demo', 'review', 'status'))
    parser.add_argument('--app-id', help='使用已有的专用飞书应用')
    parser.add_argument('--dry-run', action='store_true', help='仅检查当前 Git 项目')
    parser.add_argument('--port', type=int, default=4177, help='本机审阅端口')
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('端口应为 0 到 65535 之间的整数')
    if args.dry_run and args.action != 'init':
        parser.error('--dry-run 仅用于 init')
    if args.action == 'init':
        init(args.dry_run, args.port, args.app_id)
    elif args.action == 'demo':
        demo(args.port)
    elif args.action == 'review':
        serve(STATE / 'review', args.port)
    else:
        for unit in (TIMER, WORKER, FEISHU):
            result = sp.run([*SYSTEM, 'is-active', unit], text=True, stdout=sp.PIPE)
            print(unit, result.stdout.strip() or '状态未知')
        if (STATE / 'queue.json').exists():
            sp.run([sys.executable, HERE / 'reporter.py', 'status'], check=True)


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print('\n已退出。')
    except sp.CalledProcessError as error:
        if error.cmd[0] == 'systemctl':
            sys.exit('用户服务启动失败。用 status 查看运行状态，检查 journalctl --user -u "report-bot-*"。')
        sys.exit(f'步骤失败  {error.cmd[0]} {error.cmd[1]}（退出码 {error.returncode}）')
    except (OSError, ValueError, RuntimeError, sp.TimeoutExpired) as error:
        sys.exit(str(error))
