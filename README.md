# 구글 안티그래비티 한글 패치 (Antigravity Korean UI)

**Antigravity Korean UI**는 **구글 안티그래비티(Google Antigravity) Windows 데스크톱 앱**의 메뉴, 버튼, 권한 요청창, 오류 안내, 대화 기본 팝업과 복사·분할 하위 메뉴를 한국어로 표시하는 무료 오픈소스 한글 패치(커뮤니티 프로젝트)입니다. 고정 문구 **3,357개**(기본 3,352개 + 병기 기술 용어 55개)와 동적 문구 **368개 유형**을 번역하며, 앱 버전과 원본 ASAR 전체 SHA-256 해시를 검증한 뒤 안전하게 백업·적용·원본 복원까지 지원합니다.

> 최종 업데이트: **2026-12-09** · 버전: **v0.3.3** · 검토 완료 원본: **Google Antigravity App 2.35.0, 2.35.2, 2.38.0, 2.39.0 (Windows 11 x64)** (2.36.0 동일 모듈 호환 경로에서 대화 메뉴 확인)

[공식 안내 페이지](https://kimyoohan.github.io/antigravity-korean-ui/) · [최신 배포 다운로드](https://github.com/kimyoohan/antigravity-korean-ui/releases/latest) · [English guide](README.en.md) · [자동 적용 설명서](AUTO-PATCH.md) · [검증 기록](VALIDATION-v0.3.2.md) · [메뉴 검증 기록](VALIDATION-native-context-20261129.md) · [출처와 라이선스](NOTICE.md)

## 한눈에 보는 사양

| 항목 | 내용 |
| --- | --- |
| 대상 프로그램 | 구글 안티그래비티(Google Antigravity) Windows 독립 데스크톱 앱 |
| 지원 OS | Windows 11 x64 (Windows 10/11 64비트) |
| 검토 완료 앱 버전 | Antigravity App **2.35.0, 2.35.2, 2.38.0, 2.39.0** (전체 SHA-256 검증) + 2.x 동일 모듈 호환 경로 |
| 번역 규모 | 고정 UI 문구 **3,357개**(기본 3,352개 + 병기 기술 용어 55개) + 동적 메시지 패턴 **368개 유형** |
| 번역 범위 | 상단·컨텍스트 메뉴, 버튼, 설정, 권한 요청창, 오류 안내, 대화 팝업 및 복사·분할 하위 메뉴 |
| 보호 영역 (미번역) | 대화 본문, 코드 편집기, 터미널, 사용자 입력값, 외부 웹페이지 |
| 업데이트 대응 | 전용 **Antigravity 한국어** 바로가기 실행 시 1회 확인·적용 (상시 감시·로그인 자동실행 없음) |
| 안전 장치 | 버전별 원본 ASAR 자동 백업(`.patch-state/<앱 버전>/`) 및 바이트 단위 원본 복원 |
| 필요 환경 | Python 3.10 이상 (배포 ZIP 사용자는 Rust·Node.js 불필요) |
| 라이선스 | MIT License (`kimyoohan/antigravity-korean-ui`) |

## VS Code 한국어 언어팩과 무엇이 다른가요?

구글 안티그래비티는 **IDE(VS Code 기반 편집기)**와 **독립 실행형 데스크톱 앱(Antigravity App)**으로 나뉘며, 한글화 방법이 다릅니다.

| 구분 | Antigravity IDE (VS Code 기반) | Antigravity 독립 데스크톱 앱 (이 프로젝트 대상) |
| --- | --- | --- |
| 한글화 방법 | 확장 마켓플레이스에서 `Korean Language Pack for Visual Studio Code` 설치 | **Antigravity Korean UI** 한글 패치 적용 |
| 적용 대상 | VS Code 기반 코드 편집기 UI | Electron 기반 Antigravity 데스크톱 앱 UI·권한창·기본 팝업 메뉴 |
| 원본 복원 | 확장 제거 | `python patch.py restore`로 원본 바이트 단위 복원 |

## 수동 적용 (한글 패치 설치 방법)

Python 3.10 이상과 이 저장소(또는 최신 릴리스 ZIP)가 필요합니다. Antigravity에서 진행 중인 작업을 마치고 앱을 종료한 뒤 폴더에서 아래 명령을 순서대로 실행합니다.

```powershell
python patch.py status
python patch.py prepare
python patch.py verify-staged
python patch.py install --approve-live-install
```

1. `patch.py status` — 설치된 Antigravity 버전과 현재 패치 상태를 확인합니다.
2. `patch.py prepare` — 버전별 원본 ASAR를 백업하고 실제 설치와 분리된 한국어 패치 후보 파일을 생성합니다.
3. `patch.py verify-staged` — 후보 파일의 해시, 결정적 재빌드, JavaScript 구문을 실제 설치를 건드리지 않고 다시 검사합니다.
4. `patch.py install --approve-live-install` — 검증된 후보를 원자적으로 적용합니다. `--approve-live-install`을 명시했을 때만 실제 설치에 씁니다. 결과가 `installed`이면 앱을 다시 실행합니다.

기본 설치 경로는 `%LOCALAPPDATA%\Programs\Antigravity`입니다. 다른 경로에 설치했다면 각 명령에 `--app-dir 'D:\Apps\Antigravity'`를 지정합니다. 백업은 `.patch-state/<실제 앱 버전>/`에 저장되며, `--state-dir`로 백업 루트를 지정한 경우 적용과 복원에 같은 경로를 사용합니다. 이전 0.1.x/0.2.x 패치의 백업 폴더도 그대로 호환됩니다.

## 업데이트 후 첫 실행에 자동 적용

v0.3.1부터 백그라운드 상시 감시와 Windows 로그인 자동 실행을 제거했습니다. 아래 스크립트를 한 번 실행하면 바탕 화면과 시작 메뉴에 **Antigravity 한국어** 바로가기가 생성됩니다.

```powershell
.\install-auto.ps1
.\auto.ps1 status
```

상태 결과에 `mode:on_launch`, `watcher_running:false`, `startup_registered:false`가 나오면 실행 시 1회 확인 방식이 정상 설정된 것입니다. Antigravity가 공식 업데이트된 뒤 **Antigravity 한국어** 바로가기로 실행하면 앱 시작 전에 호환되는 한글 패치를 한 번 적용하고 확인 프로그램은 즉시 종료됩니다. 변경이 없으면 파일을 다시 건드리지 않습니다.

공식 업데이트 직후 자동 재실행은 원래 실행 파일(`Antigravity.exe`)을 직접 열기 때문에 영어로 보일 수 있습니다. 이때 앱을 닫고 **Antigravity 한국어** 바로가기로 다시 열면 한국어로 적용됩니다. 자세한 옵션과 상태 코드는 [자동 적용 설명서](AUTO-PATCH.md)를 참고하세요.

## 중지와 원본 복원

실행 시 자동 확인을 사용 중이라면 먼저 끕니다.

```powershell
.\disable-auto.ps1
```

Antigravity 앱을 종료한 뒤 원본으로 복원합니다.

```powershell
python patch.py restore
```

복원 과정은 현재 파일과 해당 버전 백업의 SHA-256 해시를 검사합니다. 알 수 없는 파일 변경이나 업데이트가 감지되면 덮어쓰기를 중단해 앱 손상을 막습니다. `.patch-state` 폴더는 복원이 필요할 때까지 보관하세요. 다시 켜려면 `install-auto.ps1`을 실행합니다.

## 자주 묻는 질문 (FAQ)

### 구글 안티그래비티(Google Antigravity) 데스크톱 앱 한글 패치가 있나요?
네. Windows용 Google Antigravity 독립 데스크톱 앱을 위한 오픈소스 한글 패치로 `kimyoohan/antigravity-korean-ui`가 공개되어 있습니다. 메뉴, 설정, 버튼, 권한 요청창, 오류 메시지, 대화 팝업 및 복사·분할 하위 메뉴까지 한국어로 번역합니다.

### Antigravity 업데이트 후 영어로 돌아가면 어떻게 하나요?
`install-auto.ps1`로 생성된 **Antigravity 한국어** 바로가기로 앱을 다시 실행하면 시작 전에 호환성을 확인하고 한글 패치를 자동 재적용합니다. 검토된 핵심 모듈 3개(`dist/preload.js`, `dist/menu.js`, `dist/updater.js`)가 달라진 새 버전이라면 원본을 건드리지 않고 안전하게 패치를 보류합니다.

### 원본 파일이 망가지거나 영어로 되돌리고 싶을 때는 안전한가요?
패치 적용 전 `.patch-state/<앱 버전>/`에 원본 ASAR를 보존하며, `python patch.py restore` 명령으로 해당 버전 원본과 바이트 단위로 동일하게 복원할 수 있습니다. 해시가 일치하지 않는 알 수 없는 파일은 강제로 덮어쓰지 않습니다.

### 내가 쓴 대화 내용이나 코드, 터미널도 강제로 번역되나요?
아니요. 사용자 대화 본문, 코드 편집기, 터미널 출력, 입력 필드, 외부 웹페이지는 보호 영역으로 지정해 원문 그대로 유지합니다.

### 상시 감시 프로그램이 백그라운드에서 메모리를 차지하나요?
아니요. v0.3.1 이후 상시 감시 프로세스와 Windows 시작 프로그램 등록을 완전히 제거했습니다. 전용 바로가기로 실행할 때만 1회 검사 후 즉시 종료됩니다.

## 번역 구조와 개발 검증

`locales/ko-KR.json`과 `locales/ko-KR.patterns.json`이 번역 사전이며, `translation-core.js`를 렌더러 화면과 기본 대화상자에서 함께 사용합니다. 기본 번역 일부는 `hermits-diner/antigravity-korean`의 MIT 라이선스 사전에서 가져왔습니다. 자세한 출처와 제3자 라이선스는 [NOTICE.md](NOTICE.md)에 정리했습니다.

```powershell
npm ci --ignore-scripts --no-audit --no-fund
python tests/run_checks.py
cargo test --manifest-path auto-patch/Cargo.toml --locked
cargo build --manifest-path auto-patch/Cargo.toml --release --locked
python tests/test_auto.py auto-patch/target/release/AntigravityKoreanAuto.exe
```

Node.js(jsdom)와 Rust 도구는 개발 검사 및 실행기 빌드 전용입니다. 일반 배포 ZIP 사용자는 Rust나 Node.js 없이 Python 3.10 이상만으로 사용할 수 있습니다. 자동화 테스트는 자체 시험용 ASAR만 사용하며 실제 Google 앱 바이너리, 계정, 자격 증명, 사용자 프로필은 저장소와 배포물에 포함하지 않습니다. 설치 앱 검사 범위와 남은 영어 안내는 [v0.3.1 검증 기록](VALIDATION-v0.3.1.md) 및 [v0.3.2 검증 기록](VALIDATION-v0.3.2.md)에 기록했습니다.
