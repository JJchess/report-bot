"""One Codex app-server. Persistent private dialog and isolated recording jobs."""

import fcntl
import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
from uuid import UUID

from reporter import atomic

MODEL = os.environ.get('REPORT_MODEL') or None
EFFORT = os.environ.get('REPORT_EFFORT') or 'high'


def _timeout(signum, frame):
    raise TimeoutError('Codex deadline exceeded')


class Codex:
    dialog = None

    def __init__(self):
        exe = shutil.which('codex')
        if not exe:
            raise RuntimeError('Codex CLI is required for automatic recording')
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('LARK', 'FEISHU', 'REPORT_'))}
        self.proc = subprocess.Popen(
            [exe, 'app-server', '--listen', 'stdio://'],
            cwd=tempfile.gettempdir(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env=env,
        )
        self.seq = 0
        self.old_alarm = signal.signal(signal.SIGALRM, _timeout)
        signal.alarm(90)
        try:
            self.call(
                'initialize', {'clientInfo': {'name': 'report_bot', 'title': 'Report Bot', 'version': '1'}}
            )
            self.send({'method': 'initialized'})
        except BaseException:
            self.__exit__()
            raise
        finally:
            signal.alarm(0)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        signal.alarm(0)
        signal.signal(signal.SIGALRM, self.old_alarm)
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        finally:
            self.proc.stdout.close()

    def send(self, data):
        self.proc.stdin.write(json.dumps(data) + '\n')
        self.proc.stdin.flush()

    def receive(self):
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError('Codex app-server closed')
            msg = json.loads(line)
            if 'id' in msg and 'method' in msg:
                self.send({'id': msg['id'], 'error': {'code': -32601, 'message': 'Unsupported request'}})
                continue
            return msg

    def call(self, method, params):
        self.seq += 1
        self.send({'id': self.seq, 'method': method, 'params': params})
        while True:
            msg = self.receive()
            if msg.get('id') == self.seq:
                if 'error' in msg:
                    raise RuntimeError(f"{method} failed ({msg['error']['code']})")
                return msg['result']

    def run(self, folder, prompt, *, offline=False, session=None):
        signal.alarm(2400)
        try:
            return self._turn(folder, prompt, offline, session)
        finally:
            signal.alarm(0)

    def _thread(self, folder, offline, session):
        if session is not None:
            if not offline or session.is_symlink():
                raise ValueError('Invalid private session')
            if self.dialog and self.dialog[0] == session:
                return self.dialog[1]
        features = dict(image_generation=False, apps=False, hooks=False, plugins=False, multi_agent_v2=False)
        if offline:
            features.update(shell_tool=False, unified_exec=False)
        config = dict(
            model_reasoning_effort=EFFORT,
            web_search='disabled',
            features=features,
            sandbox_workspace_write={'network_access': False},
        )
        options = dict(
            cwd=str(folder),
            sandbox='read-only' if offline else 'workspace-write',
            approvalPolicy='never',
            config=config,
        )
        if MODEL:
            options['model'] = MODEL
        if session is not None and session.exists():
            saved = str(UUID(session.read_text().strip()))
            resp = self.call('thread/resume', dict(options, threadId=saved, excludeTurns=True))
            if resp['thread']['id'] != saved:
                raise RuntimeError('Private thread mismatch')
        else:
            resp = self.call('thread/start', dict(options, ephemeral=session is None))
        thread = resp['thread']['id']
        expected = 'readOnly' if offline else 'workspaceWrite'
        if (
            (MODEL and resp['model'] != MODEL)
            or resp.get('reasoningEffort') != EFFORT
            or resp['sandbox']['type'] != expected
            or resp['sandbox'].get('networkAccess', False)
        ):
            raise RuntimeError('Unexpected Codex model, effort or sandbox')
        if session is not None:
            if not session.exists():
                atomic(session, str(UUID(thread)))
            self.dialog = (session, thread)
        return thread

    def _turn(self, folder, prompt, offline, session):
        thread = self._thread(folder, offline, session)
        turn = self.call(
            'turn/start', dict(threadId=thread, effort=EFFORT, input=[{'type': 'text', 'text': prompt}])
        )['turn']['id']
        answer = ''
        while True:
            msg = self.receive()
            params = msg.get('params', {})
            if params.get('threadId') != thread:
                continue
            if msg.get('method') == 'item/completed' and params.get('turnId') == turn:
                item = params['item']
                if item.get('type') == 'agentMessage' and item.get('phase') in (None, 'final_answer'):
                    answer = item['text'].strip()
            if msg.get('method') == 'turn/completed' and params['turn']['id'] == turn:
                break
        if session is None:
            self.call('thread/unsubscribe', {'threadId': thread})
        if params['turn']['status'] != 'completed':
            raise RuntimeError('Codex turn interrupted')
        if offline and not answer:
            raise RuntimeError('Missing Codex answer')
        return answer


def serve(bot):
    from ivan_answers import process_one
    from reporter import STATE, due, work

    next_scan = 0
    while bot.proc.poll() is None:
        if not process_one(bot) and time.monotonic() >= next_scan and not (STATE / 'pause').exists():
            path = STATE / 'queue.json'
            jobs = json.loads(path.read_text())['jobs'] if path.exists() else []
            if any(map(due, jobs)):
                work(bot)
            next_scan = time.monotonic() + 30
        time.sleep(2)
    raise RuntimeError('Codex server exited')


if __name__ == '__main__':
    from reporter import STATE

    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'resident.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with Codex() as bot:
            serve(bot)
