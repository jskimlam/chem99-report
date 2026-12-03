# chem99-report

卓创资讯(SCI99) 주간 시황 보고서(SM · AN · BD · BPA · MMA)의 **한국어 번역본 + 회사양식 HTML/PPT**를 주차별로 보관하는 아카이브입니다.
(기존 이름: `petchem-warroom-dashboard`)

## 비밀번호 잠금

- 사내 공유용입니다. 허브·HTML 보고서·PPT·번역본은 **암호화(AES-256-GCM, PBKDF2)한 상태로만** 저장소에 올립니다.
- 비밀번호는 저장소에 적지 않습니다. `scripts/lock.json`에는 salt와 확인용 암호문만 있습니다.
- 허브에서 한 번 입력하면 같은 탭에서는 다시 묻지 않습니다. 탭을 닫거나 `다시 잠그기`를 누르면 지워집니다.
- 짧은 비밀번호는 파일을 내려받아 대입해 보면 뚫릴 수 있습니다. 긴 비밀번호일수록 안전합니다.
- 파일 이름(품목·날짜)은 암호화하지 않습니다.

## 폴더 구조

```
chem99-report/
├─ index.html                  # 아카이브 허브 (자동 생성 — 직접 수정 금지)
├─ archive/
│  ├─ index.json               # 주차·품목·파일 목록 (자동 생성)
│  └─ 2026-W47/                # 기준 금요일의 ISO 주차 (원문 회차 제NN기와 다름)
│     ├─ chem99레포트_SM_20261120.html                      # 잠금 화면 + 암호화된 보고서
│     ├─ chem99레포트_AN_20261120.html
│     ├─ chem99레포트_AN_20261120_전체_S01-S16.pptx.enc     # 암호화된 PPT
│     ├─ chem99_AN_번역_20261120.md.enc                     # 암호화된 번역본
│     └─ …
├─ assets/                     # LAM SCI 아이콘(A 남색 배지·B 흰 타일: svg/png/ico)·가로 워드마크
├─ manifest.webmanifest        # 브라우저 '앱 설치·바로가기' 아이콘 설정 (A 아이콘 사용)
├─ scripts/archive.py          # 새 주 추가(암호화) · 허브 재생성 · 비밀번호 변경
├─ scripts/lock.json           # 잠금 설정(비밀번호 없음)
├─ warroom/index.html          # 기존 Petchem War Room 대시보드 (그대로 이동)
└─ .nojekyll                   # GitHub Pages가 파일을 가공하지 않도록
```

## 파일 이름 규칙 (스크립트가 이 이름으로 품목·주차를 인식합니다)

| 종류 | 이름 |
|---|---|
| HTML 보고서 | `chem99레포트_{품목}_{YYYYMMDD}.html` |
| PPT 전체 저장본 | `chem99레포트_{품목}_{YYYYMMDD}_전체_S01-S{N}.pptx` |
| 번역본 | `chem99_{품목}_번역_{YYYYMMDD}.md` |

`{YYYYMMDD}`는 보고 기준 금요일이며, 주차 폴더 이름은 그 날짜의 ISO 주차(`YYYY-Wnn`)로 자동 결정됩니다.

## 매주 추가하는 방법

처음 한 번: `pip install cryptography`

1. 이번 주 원본 파일(평문)을 **저장소 밖** 폴더에 모읍니다 (예: `~/chem99_0127/`).
2. 레포 루트에서 실행하고 비밀번호를 입력합니다.
   ```bash
   python3 scripts/archive.py add ~/chem99_0127
   ```
   파일이 암호화되어 `archive/YYYY-Wnn/`에 저장되고 `index.html`·`archive/index.json`이 갱신됩니다. (같은 이름 파일은 덮어씁니다.)
3. 커밋·푸시합니다. 평문 파일을 `archive/`에 직접 넣고 커밋하면 그대로 공개됩니다.
   ```bash
   git add -A && git commit -m "2027-W04 주보 추가" && git push
   ```

그 밖의 명령:

| 명령 | 하는 일 |
|---|---|
| `python3 scripts/archive.py lock` | `archive/`에 남은 평문 파일을 모두 암호화 |
| `python3 scripts/archive.py passwd` | 비밀번호 변경 (전체 파일 다시 암호화) |
| `python3 scripts/archive.py build` | 허브만 다시 생성 |

## 보기

- `https://<계정>.github.io/chem99-report/` 에서 비밀번호를 입력하면 허브가 열립니다. HTML은 바로 열고, PPT·번역본은 브라우저에서 풀어 내려받습니다.
- 내려받은 저장소를 `file://`로 열면 HTML 보고서는 브라우저에 따라 열리지만, PPT·번역본 내려받기는 되지 않습니다.
- `warroom/` 대시보드는 잠금 대상이 아닙니다.

## 참고

- 보관 파일에는 계정·IP 등 개인정보가 들어 있지 않습니다 (번역본 부록 D에 제외 항목 기록).
