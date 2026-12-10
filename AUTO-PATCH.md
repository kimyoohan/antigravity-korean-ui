# 업데이트 후 첫 실행 때 한국어 적용

v0.3.1부터 전용 실행 바로가기가 앱을 열기 전에 한 번 확인합니다. 업데이트로 공식 원본이 설치됐으면 원본을 버전별로 백업하고 호환되는 한글 패치를 적용한 뒤 앱을 엽니다. 바뀐 내용이 없으면 파일을 다시 교체하지 않습니다.

상시 감시 프로세스, 주기적인 파일 검사와 Windows 로그인 자동 실행은 사용하지 않습니다. 실행 확인 프로그램은 앱을 연 뒤 종료됩니다.

## 설치와 사용

Windows x64 배포 ZIP을 고정 폴더에 풀고 Python 3.10 이상을 준비합니다. 기존 `.patch-state` 백업은 보관합니다. v0.3.0 사용자는 먼저 기존 폴더의 `disable-auto.ps1`을 실행해 감시를 끈 뒤 새 파일을 같은 폴더에 적용합니다.

```powershell
.\install-auto.ps1
.\auto.ps1 status
```

설치 스크립트가 바탕 화면과 시작 메뉴에 **Antigravity 한국어** 바로가기를 만듭니다. 이후 이 바로가기로 실행합니다. 업데이트 후 첫 실행에는 원본 검사와 패치 때문에 평소보다 시간이 걸릴 수 있습니다.

정상 설정 예시:

```json
{"mode":"on_launch","enabled":true,"watcher_running":false,"startup_registered":false}
```

공식 업데이트 프로그램의 ‘설치 후 바로 실행’은 원래 `Antigravity.exe`를 직접 열어 이 바로가기를 거치지 않습니다. 그때 영어로 열리면 앱을 닫고 **Antigravity 한국어**로 다시 실행합니다. 별도 업그레이드 이벤트 감시를 설치하거나 사용 중인 앱을 강제로 닫지 않습니다.

설치 위치가 다를 때:

```powershell
.\install-auto.ps1 -AppDir 'D:\Apps\Antigravity' -Python 'C:\Python311\python.exe'
```

소스만 받은 개발자는 실행 파일을 빌드합니다.

```powershell
cargo build --manifest-path auto-patch/Cargo.toml --release --locked
Copy-Item -LiteralPath './auto-patch/target/release/AntigravityKoreanAuto.exe' -Destination './AntigravityKoreanAuto.exe'
```

## 조회·직접 실행·중지

```powershell
.\auto.ps1 status
.\auto.ps1 launch
.\auto.ps1 apply
.\auto.ps1 apply '{"dry_run":false}'
```

`launch`는 바로가기와 같은 경로로 실행합니다. `apply`는 기본 미리보기이며 `dry_run:false`일 때 백업·준비·적용합니다. 이미 열린 앱은 수정하지 않습니다.

```powershell
.\disable-auto.ps1
```

실행 시 한글 확인을 끕니다. 현재 한글 패치는 유지됩니다. 앱을 종료한 뒤 다음으로 원본을 복원합니다.

```powershell
.\auto.ps1 restore
.\auto.ps1 restore '{"dry_run":false}'
```

`restore`도 기본 미리보기입니다. 복원 결과가 `restored`이면 해당 버전 백업과 바이트 단위로 같습니다. 다음 실행에서 복원을 되돌리지 않도록 실행 확인을 먼저 끕니다.

## 호환성·백업·상태

원본은 `.patch-state/<앱 버전>/`, 실행 설정은 `.auto-state/`에 둡니다. 2.35.0, 2.35.2, 2.38.0, 2.39.0은 검토한 원본 전체 SHA-256으로 식별합니다. 이외의 Antigravity 2.x 빌드는 2.35 계열의 `dist/preload.js`, `dist/menu.js`, `dist/updater.js`의 전체 바이트가 검토본과 모두 같을 때만 허용합니다. 미래 버전 전체 기능을 검수한 의미는 아닙니다.

| 상태 | 의미 |
| --- | --- |
| `current` | 현재 한글 패치가 설치됨 |
| `applied` | 닫힌 앱에 적용과 검증 완료 |
| `waiting_for_app_exit` | 열린 앱에 후보만 준비됨. 다음 전용 실행에서 적용 |
| `needs_review` | 변경된 내부 모듈을 보존하고 패치 보류 |
| `deferred` | 잠금·불완전한 파일 등으로 이번 적용 보류 |

알 수 없는 모듈도 원본을 보존하고 앱 실행은 허용합니다. 새 코드를 인터넷에서 내려받거나 실행하지 않습니다.

## AI 연결과 개발 검사

Rust가 실행·설정·잠금과 `status`, `apply`, `configure`, `restore`, `launch`, `batch` 명령을 담당합니다. `describe`는 실제 입력 타입에서 스키마를 만들고 CLI/MCP는 같은 코어를 호출합니다. 기존 Python이 ASAR를 변환하고 JavaScript가 화면을 번역합니다. 전체 앱이나 패치 엔진을 Rust로 전환한 제품은 아닙니다.

이 PC의 공통 LocalMcpBridge 등록 이름은 `antigravity-korean`입니다. `configure` 변경에는 `expected_revision`이 필요하고 기본값은 미리보기입니다. `batch`는 1~8개를 순서대로 실행하고 첫 오류에서 중단합니다. 이전 완료 효과는 유지합니다.

```powershell
python tests/run_checks.py
cargo test --manifest-path auto-patch/Cargo.toml --locked
python tests/test_auto.py auto-patch/target/release/AntigravityKoreanAuto.exe
```

개발 시험은 Rust로 컴파일한 소유 시험 앱을 실행해 실제 시작 시점의 ASAR를 기록합니다. 공식 Google 업데이트를 새로 설치한 시험과 구분합니다. [v0.3.2 검증](VALIDATION-v0.3.2.md)
