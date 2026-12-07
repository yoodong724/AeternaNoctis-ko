# Aeterna Noctis 한글 패치

이 저장소는 Windows판 **Aeterna Noctis** (본편 + DLC 4종) 한국어 패치의 설치·복구 런타임과 제작 도구 소스를 제공합니다. 실제 설치에 필요한 패치 데이터는 [Releases](https://github.com/yoodong724/AeternaNoctis-ko/releases)의 ZIP 파일로 배포합니다.

## 적용 대상 Steam 빌드

- **Steam 빌드 ID: `27115020`**
- 게임 내부 버전: `Aeterna Noctis_Data/globalgamemanagers` (`PlayerSettings.bundleVersion`) `3.15.0` (Unity `2022.3.62f3`)
- 지원 환경: Windows 10/11 (x64), 기본 Windows PowerShell 5.1
- 패치 파일: `aeterna-noctis-ko-27115020-rc1.zip`

설치기는 대상 게임 파일이 이 빌드와 일치할 때만 설치합니다. 게임이 업데이트되면 이 패치가 적용되지 않을 수 있습니다.

## 마지막 릴리스 이후 업데이트 내역

- 전체 4,534행 2단계 전역 검수·독립 검수를 거쳐 331행을 교정했습니다(`Aeterna`→`에테르나`, `Lucis`→`루시스`, `Noctis`→`녹티스` 및 타이틀·난이도·업적 `(녹티스)` 표기 통일, `homo aeternus`→`호모 에테르누스`, 외래어 업적명 현지화, 아이템 획득 토스트·지명·퀘스트·화자 말투·오역 교정; OST 악보 영문 원제 및 `Requiescat in pace`는 원어 유지).
- 언어 선택 UI를 5개 파일 체제(`sharedassets1.assets`, `resources.assets`, `resources.assets.resS`, `level1`, `Managed/Assembly-CSharp.dll`)로 통합 한국어화했습니다(`level1` 초기 선택 화면 `한국어`, `Assembly-CSharp.dll` 옵션 드롭다운 `한국어` + 한국어 Windows 첫 실행 자동 선택, `sharedassets1.assets` Rewired 조작 설정 팝업 61개 항목 한국어화; 내부 슬롯 키 `Japanese` 유지로 기존 세이브 100% 호환).
- 격리 사본에서의 5파일 설치·복구·재설치 왕복 SHA-256 일치, 4,534행 재읽기 누락 0건, 2,471자 한글 폰트 누락 0건을 확인했고, Steam 실기에서 패치 정상 동작을 확인했습니다.
- 프리릴리스입니다. 후반 진행 구역과 일부 DLC 세부 화면 전수 실기 확인은 포함되지 않았습니다.

## 설치 방법

1. [Releases](https://github.com/yoodong724/AeternaNoctis-ko/releases)에서 `aeterna-noctis-ko-27115020-rc1.zip`을 내려받습니다.
2. 게임과 Steam 업데이트, 모드 관리자 등 게임 파일을 바꿀 수 있는 프로그램을 종료합니다.
3. ZIP 안의 `KoreanPatch` 폴더를 게임 설치 폴더에 넣습니다. `Aeterna Noctis.exe`와 `KoreanPatch`가 같은 위치에 있어야 합니다.
4. `KoreanPatch\install.cmd`를 실행하고 안내를 확인한 뒤 `Y`를 입력해 진행합니다. 끝날 때까지 창을 닫거나 PC를 끄지 마세요.
5. 한국어 Windows에서 처음 실행하면 자동으로 한국어가 선택됩니다. 수동 변경이 필요하면 초기 언어 선택 화면 또는 설정 메뉴에서 **한국어**(내부 일본어 슬롯 대체, 기존 세이브 호환)를 선택하세요.

이전 패치가 설치돼 있으면 먼저 이전 버전의 `KoreanPatch\restore.cmd`로 복구한 뒤 새 패치를 설치하세요. 구 `v1.0.1` 패치(`AeternaNoctis-ko/`)는 먼저 이전 패치를 제거하거나 Steam의 "게임 파일 무결성 검사"로 원본을 복원한 뒤 설치하세요. 현재 패치를 제거하려면 `KoreanPatch\restore.cmd`를 실행합니다. 복구가 끝나기 전에 백업이나 상태 파일을 직접 지우지 마세요.

## 누적 업데이트 내역

<details>
<summary>변경 내역 펼치기</summary>

- **Steam 빌드 `27115020` rc1 / 게임 버전 `3.15.0`:** 전체 4,534행 2단계 전역 검수·독립 검수(331행 교정: `Aeterna`→`에테르나`, `Lucis`→`루시스`, `Noctis`→`녹티스` 등) 및 5파일 언어 선택 UI(`level1`, `Assembly-CSharp.dll`, Rewired 61개 항목) 통합 한국어화, Steam 실기 정상 동작 확인.
- **Steam 빌드 27115020 / 게임 버전 3.15.0**으로 갱신하고 기록 UI 표기 네 곳을 다듬었습니다. 타이틀 화면 한글화를 확인했습니다.
- **Steam 빌드 `27024971` / 게임 버전 `3.11.0`:** 공통 `KoreanPatch`/`KPDIF001` 런타임 전환, 1.0.2 교정본 통합, Steam 빌드 `27024971` 변경 4행·신규 3행 번역 반영(총 4,534행), 정상 구동 및 타이틀 화면 한글화 확인.
- **`v1.0.1` (구 빌드):** 본편 + DLC 4종 텍스트 한글화 및 오프닝 자막 정렬, `xdelta3` VCDIFF 패치 배포.

</details>

## 소스와 재현 범위

**이 저장소의 소스 파일만으로는 한글 패치를 재현할 수 없습니다.** 게임 원문 텍스트·이미지·음성, 번역문 및 카탈로그·canonical 작업 파일, 수정한 Unity 리소스·DLL, 패치 payload와 ZIP, 외부 폰트·실행 파일은 저장소에 넣지 않았습니다. 패치를 소스에서 재구성하려면 정품 Aeterna Noctis 게임 파일, 번역 데이터, Python 3.11+ (`UnityPy==1.25.3`), .NET 6.0 SDK (`Mono.Cecil 0.11.5`), Unity 2022.3.62f1 + TextMesh Pro 3.0.7, Noto Sans CJK KR Regular OTF가 별도로 필요합니다. 설치에 필요한 패치 데이터는 Releases ZIP에 들어 있습니다.

- 설치·복구 런타임 및 패키지 조립기: `runtime/windows/`
- 게임 어댑터(CSV 추출·변환, 토큰 검증, `Assembly-CSharp.dll` IL 패처, 리소스 주입, `KPDIF001` 차분·패키징): `project/tools/`, `project/tools/patch_assembly_csharp/`
- 패치 사양·안내서 원본: `project/packaging/`
- Unity TMP 한글 폰트 빌더 및 폰트 라이선스: `project/typography/`
