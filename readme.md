# LP 요청자료 자동 작성기

## 무엇을 하는 앱인가
펀드별 엑셀 파일을 분기마다 한 번 올려 두면, LP가 보낸 엑셀 요청 양식에 약정액·누적 출자액·누적 분배액·기준일 평가액·IRR을 자동으로 계산해 채워 주는 PC용 앱입니다.

## 목적
- LP 요청자료 1건 작성 시간을 1~2시간에서 10분 이내로 줄입니다.
- 펀드별로 흩어진 데이터를 다시 정리하는 반복 작업을 없앱니다.
- 데이터는 내 PC에만 저장되고 외부로 나가지 않습니다.

## 화면 구성
| 화면 | 하는 일 |
|---|---|
| 데이터 관리 | 분기마다 펀드 엑셀 업로드, 검증, 데이터 확인 |
| 양식 관리 | LP 요청 양식 등록, 칸과 데이터 항목 연결 |
| 자료 생성 | 펀드·LP·기준일·양식 선택 후 엑셀 다운로드, 보낸 이력 조회 |

## 실행 방법 (Windows PowerShell)
프로젝트 폴더(`myapp`)에서 아래 명령을 차례로 실행합니다. 이 PC에는 이미 1~2번이 끝나 있어 **3번만** 하면 됩니다.

1. 가상환경 만들기 (처음 한 번)
   ```powershell
   & "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
   ```
2. 필요한 패키지 설치 (처음 한 번)
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. 앱 실행
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

브라우저에서 `http://127.0.0.1:8000` 을 엽니다. 끌 때는 PowerShell 창에서 `Ctrl + C`를 누릅니다.

## 테스트 실행
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## 데이터 위치
- `data/app.db` — 펀드 데이터, 양식 연결 정보, 보낸 이력
- `data/templates/` — 등록한 LP 양식 파일
- `data/samples/` — 연습용 샘플 파일 (펀드 2개, LP 양식 1개)
- 펀드 엑셀의 시트·열 이름은 `config/fund_excel_layout.json` 에서 바꿀 수 있습니다.

## 관련 문서
- `PRD.md` — 무엇을 어떻게 만드는지 (요구사항)
- `CLAUDE.md` — 개발 원칙과 규칙
- `current_status.md` — 개발 진행 상황
