const $ = id => document.getElementById(id);
const bridge = () => window.folioAssistant;
const headers = {'Content-Type': 'application/json', 'X-Folio-Terminal': '1'};

async function request(action, payload, signal) {
  const response = await fetch('/api/codex/' + action, {method: 'POST', headers, body: JSON.stringify(payload), signal});
  if (!response.ok) {
    const result = await response.json();
    if (response.status === 503 && result.error?.includes('Codex CLI를 설치')) {
      throw new Error('Ubuntu에서 Codex를 찾지 못했습니다. Windows의 Folio-Codex-Setup.cmd를 실행해 설치와 로그인을 마친 후 다시 연결하세요.');
    }
    throw new Error(result.error || 'Codex 연결에 실패했습니다.');
  }
  return response;
}

export class CodexTerminal {
  constructor(root) {
    this.root = root;
    root.insertAdjacentHTML('beforeend', `
      <section id="codex-panel" aria-label="Local Codex" hidden>
        <div class="codex-bar">
          <span id="codex-status" role="status">대기</span>
          <button id="codex-context" title="현재 파일 경로와 줄 번호를 입력창에 삽입" disabled>파일 삽입</button>
          <button id="codex-expand" title="터미널 확대" aria-label="터미널 확대" aria-pressed="false"><svg class="icon"><use href="#i-expand"/></svg></button>
          <button id="codex-stop" title="tmux 세션 종료" disabled>종료</button>
        </div>
        <div id="codex-start">
          <strong>Codex CLI · tmux</strong>
          <p id="codex-notice" role="status"></p>
          <button class="button primary" id="codex-connect">Codex 시작</button>
        </div>
        <div id="codex-screen" hidden><div id="codex-terminal"></div></div>
        <div class="codex-shortcuts" hidden>
          <button data-key="/">/ 명령</button><button data-key="@">@ 파일</button><button data-key="$">$ 스킬</button>
          <button data-key="escape">Esc</button><button data-key="tab">Tab</button>
          <select id="codex-keys" aria-label="Codex 명령과 단축키"><option value="">더 보기</option></select>
          <button id="codex-copy" title="Ubuntu용 tmux 연결 명령 복사">tmux</button>
        </div>
      </section>`.replace(/\n\s+/g, ' '));
    this.panel = $('codex-panel');
    this.enabled = false;
    this.project = null;
    this.connection = null;
    $('codex-connect').onclick = () => this.connect(false);
    $('codex-expand').onclick = () => {
      this.expand(!root.classList.contains('codex-expanded'));
      this.connection?.term?.focus();
    };
    $('codex-stop').onclick = async () => {
      const client = this.connection;
      if (!client?.key || !confirm('실행 중인 작업을 중단하고 이 프로젝트의 Codex 세션을 종료할까요?')) return;
      try { await request('stop', {project: client.project, key: client.key}); }
      catch (error) { bridge().toast(error.message, true); }
    };
    $('codex-copy').onclick = async () => {
      const command = 'tmux -L ' + this.connection.socket + ' attach -t codex';
      try { await navigator.clipboard.writeText(command); bridge().toast('Ubuntu용 tmux 연결 명령을 복사했습니다.'); }
      catch { bridge().toast(command); }
      this.connection?.term?.focus();
    };
    $('codex-context').onclick = () => this.insertContext();
    for (const button of this.panel.querySelectorAll('[data-key]')) button.onclick = () => this.key(button.dataset.key);
    const keys = $('codex-keys');
    for (const shortcut of ['/model','/permissions','/status','/diff','/plan','/review','/resume','/new','/compact','/skills','/mcp','/help',
      'Ctrl+C','Ctrl+D','Ctrl+G','Ctrl+J','Ctrl+L','Ctrl+P','Ctrl+R','Ctrl+T','Ctrl+V','Ctrl+W','Ctrl+Z']) {
      keys.add(new Option(shortcut, shortcut));
    }
    keys.onchange = () => { this.key(keys.value); keys.selectedIndex = 0; };
    this.resize = new ResizeObserver(() => this.fit());
    this.resize.observe($('codex-terminal'));
    window.addEventListener('pagehide', () => this.disconnect());
    window.addEventListener('pageshow', event => { if (event.persisted && this.enabled) this.connect(true); });
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && this.connection?.key) this.refresh(true);
    });
  }

  expand(active) {
    this.root.classList.toggle('codex-expanded', active);
    const button = $('codex-expand');
    button.setAttribute('aria-pressed', String(active));
    button.title = active ? '원래 크기로 돌아가기' : '터미널 확대';
    button.setAttribute('aria-label', button.title);
    button.querySelector('use').setAttribute('href', active ? '#i-restore' : '#i-expand');
    $('ai-toggle').hidden = active;
  }

  setMode(enabled, start = false) {
    this.enabled = enabled;
    this.panel.hidden = !enabled;
    this.root.querySelector('.ai-content').hidden = enabled;
    $('ai-new').hidden = enabled;
    $('mode-chat').setAttribute('aria-pressed', String(!enabled));
    $('mode-codex').setAttribute('aria-pressed', String(enabled));
    // A hidden terminal can still change the files open in the editor.
    if (!enabled) { this.expand(false); return; }
    const context = bridge()?.getContext();
    this.context(context, false);
    if (start) this.connect(false);
    else if (!this.connection && this.project) this.connect(true);
  }

  context(context, resume = true) {
    if (!context?.project) return;
    const changed = this.project !== context.project;
    if (changed) {
      this.disconnect();
      this.project = context.project;
      if (this.enabled && resume) this.connect(true);
    }
    $('codex-context').textContent = context.selection.text ? '선택 삽입' : '파일 삽입';
    $('codex-context').title = context.path ? context.path + ' · ' + context.cursor_line + '행' : '파일을 열어 주세요';
    $('codex-context').disabled = !context.path || !this.connection?.key;
  }

  async insertContext() {
    const client = this.connection, context = bridge().getContext();
    if (!client?.key || !context.path || client.project !== context.project) return;
    try {
      if (!client.term.modes.bracketedPasteMode) {
        bridge().toast('Codex 입력창이 준비된 뒤 다시 삽입하세요.', true);
        return;
      }
      await bridge().saveAll();
      if (client !== this.connection || !client.term.modes.bracketedPasteMode) return;
      const selection = context.selection;
      const text = context.path + (selection.text
        ? ' (' + selection.start_line + '–' + selection.end_line + '행)\n' + selection.text + '\n'
        : ':' + context.cursor_line + ' ');
      // Bracketed paste keeps line breaks inside the composer. Never auto-submit text.
      client.term.paste(text.replace(/[\x00-\x08\x0b-\x1f\x7f]/g, ''));
      client.term.focus();
    } catch (error) { bridge().toast(error.message, true); }
  }

  key(value) {
    const client = this.connection;
    if (!client?.key) return;
    const controls = {escape:'\x1b', tab:'\t'};
    const input = value.startsWith('Ctrl+') ? String.fromCharCode(value.charCodeAt(5) - 64) : controls[value] || value;
    this.send(client, {input});
    client.term.focus();
  }

  refresh(force) {
    bridge().syncProject(this.project, force).catch(error => bridge().toast(error.message, true));
  }

  fit() {
    const client = this.connection, host = $('codex-terminal');
    if (!client?.fit || !host.clientWidth || !host.clientHeight) return;
    client.fit.fit();
  }

  send(client, payload) {
    // Serialize key strokes, bracketed pastes and resizes on the same connection.
    client.pending = client.pending.then(async () => {
      if (this.connection !== client || !client.key || bridge().getProject() !== client.project) return;
      if (payload.input === '\r') {
        try { await bridge().saveAll(); }
        catch (error) { bridge().toast(error.message, true); return; }
      }
      if (this.connection !== client || bridge().getProject() !== client.project) return;
      await request('input', {...payload, project: client.project, key: client.key}, client.abort.signal);
    }).catch(error => { if (client === this.connection) this.disconnect(error.message); });
  }

  openTerminal(client) {
    const term = client.term = new window.Terminal({
      fontFamily: 'Consolas, "DejaVu Sans Mono", monospace', fontSize: 13, lineHeight: 1.12,
      scrollback: 6000, cursorBlink: true, allowProposedApi: false,
      theme: {background:'#121c19', foreground:'#e0ece6', cursor:'#94dfb8', selectionBackground:'#42685b',
        green:'#87d4a3', blue:'#91b8f7', cyan:'#86d6d5', red:'#ff918d', yellow:'#e9cb8c', brightBlack:'#8b9c97'},
    });
    client.fit = new window.FitAddon.FitAddon();
    term.loadAddon(client.fit);
    term.open($('codex-terminal'));
    this.fit();
    term.attachCustomKeyEventHandler(event => {
      if (event.type !== 'keydown' || event.isComposing) return true;
      if (event.shiftKey && event.key === 'Enter') {
        event.preventDefault(); this.send(client, {input:'\n'}); return false;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'c' && term.hasSelection()) {
        navigator.clipboard.writeText(term.getSelection()).catch(() => bridge().toast('선택한 텍스트를 복사하지 못했습니다.', true));
        event.preventDefault(); return false;
      }
      return true;
    });
    term.onData(input => {
      // Split large pastes without splitting a UTF-16 surrogate pair.
      while (input.length) {
        let n = Math.min(16000, input.length);
        if (n < input.length && /[\ud800-\udbff]/.test(input[n - 1])) --n;
        this.send(client, {input: input.slice(0, n)});
        input = input.slice(n);
      }
    });
    term.onResize(size => { if (client.key) this.send(client, size); });
  }

  disconnect(message = '') {
    const client = this.connection;
    this.connection = null;
    if (client) {
      client.abort.abort();
      clearInterval(client.timer);
      client.term?.dispose();
      if (client.key) this.refresh(true);
    }
    $('codex-terminal').replaceChildren();
    $('codex-status').textContent = message ? '연결 종료' : '대기';
    $('codex-status').removeAttribute('title');
    $('codex-start').hidden = false;
    $('codex-screen').hidden = this.panel.querySelector('.codex-shortcuts').hidden = true;
    $('codex-context').disabled = $('codex-stop').disabled = true;
    $('codex-notice').textContent = message || '프로젝트에서 Codex를 실행합니다. 요청에 따라 실제 파일이 변경될 수 있습니다.';
    $('codex-connect').textContent = message ? '다시 연결' : 'Codex 시작';
  }

  async connect(resumeOnly) {
    if (!this.project || !this.enabled) return;
    if (this.connection?.key) { this.fit(); this.connection.term.focus(); return; }
    this.disconnect();
    const client = this.connection = {project: this.project, abort: new AbortController(), pending: Promise.resolve()};
    $('codex-status').textContent = '연결 중…';
    try {
      await bridge().saveAll();
      await import('/vendor/@xterm/xterm/lib/xterm.js');
      await import('/vendor/@xterm/addon-fit/lib/addon-fit.js');
      if (client !== this.connection) return;
      $('codex-start').hidden = true;
      $('codex-screen').hidden = this.panel.querySelector('.codex-shortcuts').hidden = false;
      this.openTerminal(client);
      const {cols, rows} = client.term;
      const response = await request('connect', {project: client.project, cols, rows, resumeOnly}, client.abort.signal);
      if (client !== this.connection) return;
      client.key = response.headers.get('X-Folio-Key');
      client.socket = response.headers.get('X-Folio-Socket');
      $('codex-status').textContent = '연결됨 · 파일 직접 수정';
      $('codex-status').title = client.socket;
      $('codex-stop').disabled = false;
      this.context(bridge().getContext());
      this.fit();
      if (cols !== client.term.cols || rows !== client.term.rows) this.send(client, {cols: client.term.cols, rows: client.term.rows});
      if (this.enabled && !resumeOnly) client.term.focus();
      client.timer = setInterval(() => { if (!document.hidden) this.refresh(false); }, 3000);
      this.refresh(true);
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = '';
      while (client === this.connection) {
        const {value, done} = await reader.read();
        if (done) break;
        buffer += value;
        const lines = buffer.split('\n');
        buffer = lines.pop();
        for (const line of lines) {
          if (line && client === this.connection) client.term.write(Uint8Array.from(atob(line), c => c.charCodeAt(0)));
        }
      }
      if (client === this.connection) this.disconnect('세션 또는 연결이 종료되었습니다. 다시 연결하면 실행 중인 세션을 찾습니다.');
    } catch (error) {
      if (client === this.connection) this.disconnect(error.message);
    }
  }
}
