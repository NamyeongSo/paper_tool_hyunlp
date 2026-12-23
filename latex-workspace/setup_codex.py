"""Run interactively in Ubuntu. No prompts or credentials pass through Folio."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

from codex_terminal import cli_environment

INSTALLER = 'https://chatgpt.com/codex/install.sh'


def find_codex(env):
    """Make a user-level installation visible to the already running WSL server."""
    found = shutil.which('codex', path=env['PATH'])
    if found:
        return found
    home = Path.home()
    dest = home / '.local/bin/codex'
    for folder in ('.local/share/pnpm', '.bun/bin', '.npm/bin', '.local/share/mise/shims', '.asdf/shims'):
        candidate = home / folder / 'codex'
        if candidate.is_file() and os.access(candidate, os.X_OK):
            dest.parent.mkdir(parents=True, exist_ok=True)
            # Never replace an existing executable or an unresolved symlink.
            dest.symlink_to(candidate)
            print(f'Linked existing Codex installation: {candidate}', flush=True)
            return str(dest)
    return None


def install(env):
    dest = Path.home() / '.local/bin/codex'
    if dest.exists() or dest.is_symlink():
        raise RuntimeError(f'Cannot run {dest}. Check its permissions or symlink before reinstalling.')
    print(f'Installing Codex CLI for this Ubuntu user from {INSTALLER}', flush=True)
    # The official endpoint can reject Python urllib with HTTP 403. Fetch
    # with curl and wait for a complete download before starting the shell.
    curl = shutil.which('curl', path=env['PATH'])
    if not curl:
        raise RuntimeError('Install curl in Ubuntu first: sudo apt install curl')
    script = subprocess.run([
        curl, '-q', '-fsSL', '--proto', '=https', '--proto-redir', '=https',
        '--connect-timeout', '10', '--max-time', '60', '--max-filesize', '2000000', INSTALLER,
    ], stdout=subprocess.PIPE, env=env, check=True).stdout
    if not script.startswith(b'#!/bin/sh') or len(script) > 2_000_000:
        raise RuntimeError('Unexpected installer response. See https://developers.openai.com/codex/cli/')
    subprocess.run(['/bin/sh'], input=script, env=dict(env, CODEX_NON_INTERACTIVE='true'), check=True)


def setup(device_auth=False):
    env = cli_environment()
    if not shutil.which('tmux', path=env['PATH']):
        raise RuntimeError('Install tmux in Ubuntu first: sudo apt install tmux')
    binary = find_codex(env)
    if not binary:
        install(env)
        env = cli_environment()
        binary = find_codex(env)
    if not binary:
        raise RuntimeError('Codex was not found after installation. Check ~/.local/bin/codex in Ubuntu.')
    print(f'Using {binary}', flush=True)
    subprocess.run([binary, '--version'], env=env, check=True)
    status = [binary, 'login', 'status']
    if subprocess.run(status, env=env).returncode:
        print('Sign in with ChatGPT. If the browser does not open, open the displayed URL in Windows.', flush=True)
        login = [binary, 'login']
        if device_auth:
            login.append('--device-auth')
        if subprocess.run(login, env=env).returncode:
            raise RuntimeError('Login failed. For device login run Folio-Codex-Setup.cmd --device-auth.')
        subprocess.run(status, env=env, check=True)
    print('Ready. In Folio, click Local Codex and reconnect. No server restart is needed.', flush=True)


if __name__ == '__main__':
    if os.name != 'posix':
        sys.exit('Run Folio-Codex-Setup.cmd from Windows to set up the Ubuntu CLI.')
    os.chdir(Path.home())
    try:
        setup('--device-auth' in sys.argv)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f'Codex setup failed: {exc}')
