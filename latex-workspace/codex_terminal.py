"""Local, opt-in PTY bridge. A browser owns a tmux client, never the tmux server."""
import hashlib
import os
from pathlib import Path
import secrets
import select
import shutil
import signal
import struct
import subprocess
import threading
import time

if os.name == 'posix':
    import fcntl
    import termios


def cli_environment():
    # launch.py starts Python directly, without the user's interactive shell/NVM.
    home = Path.home()
    paths = [p for p in os.get_exec_path() if os.path.isabs(p) and not p.startswith('/mnt/')]
    paths.extend(str(home / directory) for directory in ('.local/bin', '.npm-global/bin', '.volta/bin', '.codex/bin'))
    versions = (home / '.nvm/versions/node').glob('v*/bin')
    paths.extend(str(p) for p in sorted(versions, key=lambda p: p.stat().st_mtime, reverse=True))
    env = dict(os.environ, PATH=os.pathsep.join(paths), TERM='xterm-256color', COLORTERM='truecolor')
    env.pop('TMUX', None)
    env.pop('TMUX_PANE', None)
    return env


def set_size(fd, cols, rows):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))


class Attachment:
    def __init__(self, project, command, env, size):
        self.project = project
        self.command = command
        self.key = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.fd, slave = os.openpty()
        try:
            set_size(slave, *size)
            os.set_blocking(self.fd, False)
            self.client = subprocess.Popen(
                [*command, 'attach-session', '-t', '=codex'], env=env,
                stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        except Exception:
            os.close(self.fd)
            raise
        finally:
            os.close(slave)

    def output(self):
        # Periodic empty records detect closed tabs even while Codex is idle.
        while True:
            if not select.select([self.fd], [], [], 3)[0]:
                yield b''
                continue
            try:
                data = os.read(self.fd, 32768)
            except BlockingIOError:
                continue
            except OSError:  # Linux PTYs return EIO on last slave close.
                break
            if not data:
                break
            yield data

    def write(self, data, size):
        with self.lock:
            if self.client.poll() is not None:
                raise BrokenPipeError()
            if size:
                set_size(self.fd, *size)
                # The client starts a new session without a controlling tty.
                # Notify it explicitly so tmux also resizes the Codex pane.
                self.client.send_signal(signal.SIGWINCH)
            remaining = memoryview(data)
            deadline = time.monotonic() + 5
            while remaining:
                if not select.select([], [self.fd], [], max(0, deadline - time.monotonic()))[1]:
                    raise TimeoutError()
                remaining = remaining[os.write(self.fd, remaining):]

    def close(self):
        with self.lock:
            os.close(self.fd)
            try:
                self.client.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.client.kill()
                self.client.wait()


class CodexTerminal:
    def __init__(self, workspace, error):
        self.workspace = workspace
        self.error = error
        self.lock = threading.Lock()
        self.clients = {}

    def size(self, data):
        cols, rows = data.get('cols'), data.get('rows')
        if type(cols) is not int or type(rows) is not int or not (2 <= cols <= 1000 and 1 <= rows <= 500):
            raise self.error('터미널 크기가 올바르지 않습니다.')
        return cols, rows

    def tools(self, project):
        if os.name != 'posix':
            raise self.error('WSL Ubuntu에서 Folio를 실행하세요. Windows에서는 Folio.cmd를 사용하세요.', 503)
        path = self.workspace.project(project)
        if path.is_symlink() or not path.resolve().is_relative_to(self.workspace.root) or not path.is_dir():
            raise self.error('프로젝트 폴더를 확인하세요.', 403)
        env = cli_environment()
        tmux = shutil.which('tmux', path=env['PATH'])
        codex = shutil.which('codex', path=env['PATH'])
        if not tmux:
            raise self.error('Ubuntu에서 sudo apt install tmux를 실행한 뒤 다시 연결하세요.', 503)
        if not codex:
            raise self.error('Ubuntu에서 Codex를 찾지 못했습니다. Windows의 Folio-Codex-Setup.cmd를 실행하거나 Ubuntu에서 Codex CLI 설치와 로그인을 마친 후 다시 연결하세요.', 503)
        label = 'folio-' + hashlib.sha256(os.fsencode(path)).hexdigest()[:16]
        return [tmux, '-L', label, '-u', '-f', '/dev/null'], codex, env, path

    def run(self, command, env):
        try:
            return subprocess.run(command, env=env, capture_output=True, timeout=6)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise self.error('tmux가 응답하지 않습니다. Ubuntu에서 tmux -V를 확인하세요.', 503) from exc

    def connect(self, data):
        project = data.get('project')
        size = self.size(data)
        command, codex, env, path = self.tools(project)
        if 'resumeOnly' in data and type(data['resumeOnly']) is not bool:
            raise self.error('세션 연결 옵션이 올바르지 않습니다.')
        with self.lock:
            exists = self.run([*command, 'has-session', '-t', '=codex'], env).returncode == 0
            if not exists:
                if data.get('resumeOnly'):
                    raise self.error('실행 중인 세션이 없습니다. 새로 시작하세요.', 404)
                # tmux executes multiple argv entries directly. No shell, user-supplied
                # command, prompt, directory override or automatic approval.
                started = self.run([
                    *command, 'new-session', '-d', '-s', 'codex', '-x', str(size[0]), '-y', str(size[1]),
                    '-c', str(path), '--', codex, '--sandbox', 'workspace-write', '--ask-for-approval', 'on-request',
                    ';', 'set-option', '-g', 'status', 'off',
                    ';', 'set-option', '-s', 'escape-time', '10',
                    ';', 'set-option', '-g', 'prefix', 'None',
                    ';', 'bind-key', '-n', 'C-]', 'detach-client',
                ], env)
                if started.returncode:
                    message = started.stderr.decode('utf-8', 'replace').strip()[:300]
                    raise self.error('Codex 세션을 시작하지 못했습니다. ' + message, 503)
            client = Attachment(project, command, env, size)
            self.clients[client.key] = client
            return client

    def release(self, client):
        with self.lock:
            self.clients.pop(client.key, None)
        client.close()

    def control(self, action, data):
        with self.lock:
            client = self.clients.get(data.get('key'))
            if not client or client.project != data.get('project'):
                raise self.error('Codex 연결이 만료되었습니다. 다시 연결하세요.', 409)
            if action == 'stop':
                if self.run([*client.command, 'kill-session', '-t', '=codex'], cli_environment()).returncode:
                    raise self.error('세션이 이미 종료되었거나 종료하지 못했습니다.', 409)
                return {'ok': True}
        value = data.get('input', '')
        if not isinstance(value, str) or len(value) > 65536:
            raise self.error('입력 크기 또는 형식이 올바르지 않습니다.')
        size = self.size(data) if 'cols' in data or 'rows' in data else None
        try:
            client.write(value.encode('utf-8'), size)
        except OSError as exc:
            raise self.error('터미널 입력을 전달하지 못했습니다. 다시 연결하세요.', 409) from exc
        return {'ok': True}
