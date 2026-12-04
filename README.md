# Aeterna Noctis 한글 패치

이 저장소는 Windows판 **Aeterna Noctis** (본편 + DLC 4종) 한국어 패치의 설치·복구 런타임과 제작 도구 소스를 제공합니다. 실제 설치에 필요한 패치 데이터는 [Releases](https://github.com/yoodong724/AeternaNoctis-ko/releases)의 ZIP 파일로 배포합니다.

## 적용 대상 Steam 빌드

- **Steam 빌드 ID: `27115020`**
- 게임 내부 버전: `Aeterna Noctis_Data/globalgamemanagers` (`PlayerSettings.bundleVersion`) `3.15.0` (Unity `2022.3.62f3`)
- 지원 환경: Windows 10/11 (x64), 기본 Windows PowerShell 5.1
- 패치 파일: `aeterna-noctis-ko-27115020.zip`

설치기는 대상 게임 파일이 이 빌드와 일치할 때만 설치합니다. 게임이 업데이트되면 이 패치가 적용되지 않을 수 있습니다.

## 마지막 릴리스 이후 업데이트 내역

- Steam 빌드 27115020에 맞춰 텍스트 리소스와 한글 폰트를 재구성했습니다. 직전 패치와 비교해 게임의 번역 대상 CSV 키와 스페인어 원문에 추가·변경·삭제가 없었습니다.
- 시간 도전과 보스 러시의 영문 PB 표기 3곳을 ‘최고 기록’으로 번역하고, 보스 러시의 ‘시도’를 ‘시도 횟수’로 다듬었습니다.
- 패키지의 설치·복구·재설치와 번역 4,534행 재읽기를 검증했습니다. 패치한 게임 사본에서 3.15.0 타이틀까지 실행하고 ‘게임 시작’, ‘설정’, ‘종료’가 한국어로 표시되는 것을 확인했습니다.
- 프리릴리스입니다. 초반 플레이, 시간 도전, 보스 러시 및 DLC 진행 화면은 이번 실게임 확인 범위에서 제외했습니다.

## 설치 방법

1. [Releases](https://github.com/yoodong724/AeternaNoctis-ko/releases)에서 `aeterna-noctis-ko-27115020.zip`을 내려받습니다.
2. 게임과 Steam 업데이트, 모드 관리자 등 게임 파일을 바꿀 수 있는 프로그램을 종료합니다.
3. ZIP 안의 `KoreanPatch` 폴더를 게임 설치 폴더에 넣습니다. `Aeterna Noctis.exe`와 `KoreanPatch`가 같은 위치에 있어야 합니다.
4. `KoreanPatch\install.cmd`를 실행하고 안내를 확인한 뒤 `Y`를 입력해 진행합니다. 끝날 때까지 창을 닫거나 PC를 끄지 마세요.
5. 게임의 언어 설정에서 **일본어(日本語 / Japanese)**를 선택합니다. 이 슬롯의 일본어는 한국어로 바뀝니다.

이전 `v1.0.1` 패치(`AeternaNoctis-ko/`)가 설치돼 있으면 먼저 이전 패치를 제거하거나 Steam의 "게임 파일 무결성 검사"로 원본을 복원한 뒤 설치하세요. 현재 패치를 제거하려면 `KoreanPatch\restore.cmd`를 실행합니다. 복구가 끝나기 전에 백업이나 상태 파일을 직접 지우지 마세요.

## 누적 업데이트 내역

<details>
<summary>변경 내역 펼치기</summary>

- **Steam 빌드 27115020 / 게임 버전 3.15.0**으로 갱신하고 기록 UI 표기 네 곳을 다듬었습니다. 타이틀 화면 한글화를 확인했습니다.
- **Steam 빌드 `27024971` / 게임 버전 `3.11.0`:** 공통 `KoreanPatch`/`KPDIF001` 런타임 전환, 1.0.2 교정본 통합, Steam 빌드 `27024971` 변경 4행·신규 3행 번역 반영(총 4,534행), 정상 구동 및 타이틀 화면 한글화 확인.
- **`v1.0.1` (구 빌드):** 본편 + DLC 4종 텍스트 한글화 및 오프닝 자막 정렬, `xdelta3` VCDIFF 패치 배포.

</details>

## 소스와 재현 범위

**이 저장소의 소스 파일만으로는 한글 패치를 재현할 수 없습니다.** 게임 원문 텍스트·이미지·음성, 번역문 및 카탈로그·canonical 작업 파일, 수정한 Unity 리소스, 패치 payload와 ZIP, 외부 폰트·실행 파일은 저장소에 넣지 않았습니다. 패치를 소스에서 재구성하려면 정품 Aeterna Noctis 게임 파일, 번역 데이터, Python 3.11+ (`UnityPy==1.25.3`), Unity 2022.3.62f1 + TextMesh Pro 3.0.7, Noto Sans CJK KR Regular OTF가 별도로 필요합니다. 설치에 필요한 패치 데이터는 Releases ZIP에 들어 있습니다.

- 설치·복구 런타임 및 패키지 조립기: `runtime/windows/`
- 게임 어댑터(CSV 추출·변환, 토큰 검증, 리소스 주입, `KPDIF001` 차분·패키징): `project/tools/`
- 패치 사양·안내서 원본: `project/packaging/`
- Unity TMP 한글 폰트 빌더 및 폰트 라이선스: `project/typography/`
