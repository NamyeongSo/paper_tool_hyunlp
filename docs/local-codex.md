# Windows에서 Folio와 Codex CLI 연결하기

Folio 편집기 아래 **Local · Codex**를 열면 WSL Ubuntu에서 현재 프로젝트 전용 tmux 세션이 시작됩니다. 브라우저를 닫아도 Ubuntu와 세션이 실행 중이면 다시 연결해 작업을 이어갈 수 있습니다.

> **원본을 백업한 뒤 시작하세요.** Codex는 요청에 따라 파일을 직접 수정하거나 명령을 실행할 수 있습니다. 외부 프로그램이 수정한 내용은 Folio 저장 백업에 남지 않을 수 있습니다. Local은 CLI가 이 컴퓨터에서 실행된다는 뜻입니다. 프롬프트와 논문 내용은 사용하는 모델 서비스에 전달될 수 있습니다.

| 지금 하려는 일 | 시작할 곳 |
| --- | --- |
| 처음 설치 | [1. Ubuntu 준비](#prepare) |
| Windows의 Codex는 이미 로그인됨 | [2. Ubuntu에서 설치와 로그인 확인](#login) |
| 서버를 켰는데 연결이 안 됨 | [문제 해결](#troubleshoot) |
| 다음에 다시 실행 | [3. Folio 실행](#run) |

<a id="prepare"></a>
## 1. Ubuntu 준비

Windows **PowerShell**에서 설치된 배포판을 확인합니다.

```powershell
wsl --list --verbose
```

Ubuntu가 없으면 관리자 PowerShell에서 `wsl --install -d Ubuntu`를 실행하고 [Microsoft의 WSL 설치 안내](https://learn.microsoft.com/ko-kr/windows/wsl/install)에 따라 초기 설정을 마칩니다. 이미 설치했다면 `wsl -d Ubuntu`로 엽니다. 목록에 `Ubuntu-24.04`처럼 다른 이름이 나오면 해당 이름을 사용하세요.

이후 명령은 별도 표시가 없는 한 **Ubuntu 터미널**에서 실행합니다. Linux 사용자는 여기서부터 시작하면 됩니다.

```bash
sudo apt update
sudo apt install -y git python3 tmux curl ca-certificates
python3 --version
tmux -V
```

Python 3.10 이상이 필요합니다. PDF 컴파일까지 사용하려면 Ubuntu에서 `latexmk`, `pdflatex`, `synctex`를 실행할 수 있어야 합니다. TeX Live가 없다면 다음 패키지로 데모를 준비할 수 있습니다.

```bash
sudo apt install -y latexmk texlive-latex-base texlive-latex-recommended
command -v latexmk pdflatex synctex
```

처음 설치할 때는 아래 명령으로 저장소를 받습니다. 기존 사용자는 복제한 저장소의 루트로 이동합니다.

```bash
git clone https://github.com/NamyeongSo/paper_tool_hyunlp.git
cd paper_tool_hyunlp
```

<a id="login"></a>
## 2. Ubuntu에서 설치와 로그인 확인

Windows에 Codex가 설치되어 있어도 Folio는 **Ubuntu용 실행 파일과 로그인 상태**를 사용합니다. Folio의 AI 교정 설정에 API 키를 추가할 필요는 없습니다.

```bash
python3 latex-workspace/setup_codex.py
```

이 도구는 기존 Linux CLI를 먼저 찾습니다. 없으면 Ubuntu의 `curl`로 [OpenAI 공식 설치 프로그램](https://developers.openai.com/codex/cli/)을 내려받아 현재 사용자 계정에 설치합니다. 로그인 안내가 나오면 Windows 브라우저에서 표시된 URL을 열고 완료합니다. 브라우저 연결이 어렵다면 다음 명령으로 [기기 코드 로그인](https://developers.openai.com/codex/auth/)을 시도하세요.

```bash
python3 latex-workspace/setup_codex.py --device-auth
```

설치한 실행 파일과 로그인 상태를 확인합니다.

```bash
export PATH="$HOME/.local/bin:$PATH"
command -v codex
codex --version
codex login status
```

`command -v codex`의 결과가 `/home/…/.local/bin/codex` 같은 Linux 경로이고 마지막에 `Logged in using ChatGPT`가 보이면 ChatGPT 계정으로 연결된 상태입니다. `/mnt/c/…/npm/codex`는 Windows 설치 경로입니다.

<details>
<summary>선택 사항 · 같은 PC에서 Windows의 파일 기반 로그인을 재사용하려면</summary>

새로 로그인하기 어려울 때만 사용합니다. [OpenAI 인증 안내](https://developers.openai.com/codex/auth/)에 따라 본인이 관리하는 두 환경 사이에서만 인증 캐시를 옮기세요. 인증 파일에는 토큰이 들어 있습니다. 복사하면 Ubuntu에도 인증 정보가 한 벌 더 저장됩니다. 파일이나 내용을 저장소, 이슈, 채팅, 로그에 올리지 마세요.

Windows에서 기본 파일 저장 방식을 쓰고 Ubuntu에 기존 인증 파일이 없는 경우에만 아래 예시가 적용됩니다. **Ubuntu**에서 `WINDOWS_USER`를 Windows 사용자 폴더 이름으로 바꿉니다. OS 자격 증명 저장소를 사용하거나 파일 경로가 다르면 위의 로그인 절차를 사용하세요.

```bash
(
  set -eu
  umask 077
  src="/mnt/c/Users/WINDOWS_USER/.codex/auth.json"
  dst="$HOME/.codex/auth.json"
  test -s "$src" || { echo "Windows 인증 파일이 없습니다."; exit 1; }
  mkdir -p "$HOME/.codex"
  if [ -e "$dst" ] || [ -L "$dst" ]; then
    echo "Ubuntu의 기존 인증 파일을 유지합니다."
    exit 1
  fi
  install -m 600 -- "$src" "$dst"
  stat -c '%a' "$dst"
  codex login status
)
```

권한이 `600`이고 로그인 상태가 확인되면 완료입니다. 두 환경의 캐시는 서로 동기화되지 않습니다. 인증이 만료되면 Ubuntu에서 `codex login`을 실행하세요.

</details>

<a id="run"></a>
## 3. Folio 실행

저장소 루트에서 아래 두 방법 중 하나로 데모를 엽니다. 서버를 실행한 터미널은 열어 둡니다.

**Ubuntu 터미널**

```bash
python3 latex-workspace/server.py --root ./demo-paper --host 127.0.0.1 --port 8765 --enable-codex
```

**Windows PowerShell**에서 실행하려면 배포판 이름이 `Ubuntu`여야 합니다. 저장소에 포함된 `Folio-Codex-Setup.cmd`는 [2단계](#login)의 설치와 로그인을 실행합니다. 이미 완료했다면 첫 명령을 건너뜁니다.

```powershell
.\Folio-Codex-Setup.cmd
.\Folio.cmd --root ./demo-paper --enable-codex
```

두 방법 모두 같은 주소를 사용합니다.

1. Windows 브라우저에서 [Folio 열기](http://127.0.0.1:8765/)를 클릭합니다. **Folio Demo**와 `main.tex`를 확인합니다.
2. 편집기 아래 **Local · Codex**를 누릅니다. **AI 설정 → Local · Codex (tmux) → Codex 열기**로도 연결할 수 있습니다.
3. 터미널에 `/mo`를 입력해 `/model` 후보를 확인합니다. 입력을 지우고 `@main`을 입력해 `main.tex`가 보이는지 확인합니다. 확인만 할 때는 Enter를 누르지 않아도 됩니다.

실제 논문을 열려면 데모 세션을 **종료**한 다음 서버 터미널에서 `Ctrl+C`를 누르고 `--root`에 논문 폴더를 지정해 다시 실행합니다. 아래 Ubuntu 명령에서 경로를 자신의 폴더로 바꾸세요. Windows의 `C:` 드라이브는 일반적인 WSL 환경에서 `/mnt/c/`로 보입니다.

```bash
python3 latex-workspace/server.py --root "/mnt/c/Users/WINDOWS_USER/Documents/paper" --host 127.0.0.1 --port 8765 --enable-codex
```

폴더 안에 논문이 여러 개면 상단에서 작업할 프로젝트를 고릅니다. 터미널의 작업 폴더가 편집하려는 논문과 같은지 확인하세요.

**개인용 컴퓨터의 루프백 주소에서만 사용하세요.** 터미널을 활성화한 서버를 프록시, 포트 포워딩이나 공유 링크로 다른 사람에게 공개하지 마세요. Codex는 열린 프로젝트에서 `workspace-write` 및 `on-request` 설정으로 시작합니다. 작업 전 `/permissions`로 권한을 확인할 수 있습니다.

## 작업과 세션 관리

| 기능 | 사용법 |
| --- | --- |
| 원문 위치 넣기 | **파일 삽입**은 경로와 줄 번호를, **선택 삽입**은 선택한 원문과 위치를 입력창에 넣습니다. 검토 후 Enter로 보냅니다. |
| 터미널 입력 | `Shift+Enter`로 줄바꿈합니다. `/`는 명령, `@`는 파일, `$`는 스킬 후보를 엽니다. 사용 가능한 항목은 CLI 버전과 설정에 따라 달라집니다. |
| 작업 공간 조절 | **파일**과 **PDF**를 각각 접고 펼칩니다. 단축키는 `Ctrl+Alt+1`과 `Ctrl+Alt+2`입니다. 터미널의 확대 버튼으로 전체 화면을 전환합니다. |
| 수정 결과 확인 | 저장된 탭에는 외부 변경이 반영됩니다. 동시 수정 충돌이 뜨면 현재 편집본을 먼저 다운로드하고 디스크 파일과 비교합니다. PDF는 컴파일 후 갱신됩니다. |
| 다시 연결 | 같은 프로젝트에서 **Local · Codex**를 다시 엽니다. 터미널의 **tmux** 버튼으로 Ubuntu에서 사용할 접속 명령을 복사할 수 있습니다. 외부 tmux 화면은 `Ctrl+]`로 분리합니다. |
| 완전히 종료 | **종료**를 누르고 확인하면 해당 프로젝트의 tmux 세션과 진행 중인 작업이 종료됩니다. 서버만 끄거나 브라우저를 닫으면 세션이 남을 수 있습니다. |

<a id="troubleshoot"></a>
## 문제 해결

| 증상 | 확인할 곳 |
| --- | --- |
| Local · Codex가 보이지 않음 | 저장소 루트에서 `python3 latex-workspace/server.py --help`를 실행합니다. `--enable-codex`가 없으면 해당 기능을 포함한 버전이 필요합니다. 업데이트 후 서버를 다시 실행하고 브라우저를 새로고침합니다. |
| 서버에 Codex가 비활성화됐다고 나옴 | 기존 서버를 실행한 터미널에서 `Ctrl+C`로 종료하고 [3단계](#run)의 명령을 다시 실행합니다. 다른 프로젝트의 서버가 8765를 사용 중이면 포트와 브라우저 주소를 함께 바꿉니다. |
| Ubuntu에서 Codex를 찾지 못함 | [2단계](#login)를 실행합니다. 이미 `--enable-codex`로 실행한 서버에서는 설치 후 **다시 연결**을 누르면 됩니다. |
| 설치 중 `HTTP Error 403: Forbidden` | 이전 설치 도구에서 Python의 다운로드 요청이 거부된 사례가 있습니다. 최신 설치 도구는 Ubuntu의 `curl`을 사용합니다. 계속 실패하면 [공식 설치 안내](https://developers.openai.com/codex/cli/)에서 다른 설치 방법을 확인합니다. |
| `Not logged in` | Folio를 실행한 Ubuntu 사용자로 `codex login` 또는 `codex login --device-auth`를 실행합니다. |
| `Wsl/Service/E_ACCESSDENIED` | Windows PowerShell에서 `wsl -d Ubuntu`로 직접 들어갈 수 있는지 확인합니다. WSL 실행이 차단된 환경에서는 해당 실행 권한부터 확인해야 합니다. |
| 터미널은 열리지만 PDF가 생성되지 않음 | 서버를 시작한 Ubuntu 터미널에서 `command -v latexmk pdflatex synctex`와 Folio 컴파일 로그를 확인합니다. TeX 설치 경로를 바꿨다면 서버를 다시 시작합니다. |

서버 연결과 tmux 입출력을 따로 점검하려면 저장소 루트에서 아래 테스트를 실행하세요. 임시 프로젝트와 테스트용 프로그램으로 터미널 입출력을 검사하며 실제 모델에 요청을 보내지 않습니다.

```bash
python3 -B -m unittest discover -s latex-workspace/tests -p test_codex_terminal.py -v
```

[README로 돌아가기](../README.md)
