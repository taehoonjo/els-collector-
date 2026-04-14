# 📊 증권사별 ELS 데이터 수집 & Google Sheets 연동 파이프라인

## 개요
Open DART API, 세이브로(SEIBro), 주요 증권사 웹사이트에서 ELS 상품 정보를 수집하여
Google Sheets에 자동으로 업데이트하는 파이프라인입니다.

## 데이터 소스
| 소스 | 수집 항목 | 방식 |
|------|-----------|------|
| Open DART API | ELS 증권신고서 (발행사, 발행일, 발행금액) | REST API |
| SEIBro (세이브로) | ELS 발행/상환 현황, 기초자산 | 웹 크롤링 |
| 증권사 홈페이지 | 개별 상품 상세 (수익률, 배리어, 만기) | 웹 크롤링 |

## 사전 준비

### 1. Python 패키지 설치
```bash
pip install requests beautifulsoup4 gspread oauth2client pandas opendartreader
```

### 2. Open DART API 인증키 발급
1. https://opendart.fss.or.kr 접속
2. 회원가입 후 [인증키 신청/관리] 에서 API 키 발급
3. `.env` 파일에 키 저장

### 3. Google Sheets API 설정 (중요!)
1. https://console.cloud.google.com 접속
2. 새 프로젝트 생성
3. [API 및 서비스] → [라이브러리] → "Google Sheets API" 검색 후 사용 설정
4. [API 및 서비스] → [라이브러리] → "Google Drive API" 검색 후 사용 설정
5. [API 및 서비스] → [사용자 인증 정보] → [서비스 계정 만들기]
   - 서비스 계정 이름 입력 (예: els-collector)
   - 역할: 편집자
6. 생성된 서비스 계정 클릭 → [키] 탭 → [키 추가] → JSON 선택
7. 다운로드된 JSON 파일을 `credentials.json`으로 이름 변경 후 프로젝트 폴더에 저장
8. JSON 파일 안의 `client_email` 값을 복사
9. Google Sheets에서 공유 → 위에서 복사한 이메일 주소 추가 (편집자 권한)

### 4. 환경변수 설정
`.env` 파일 생성:
```
DART_API_KEY=your_dart_api_key_here
GOOGLE_SHEET_ID=your_google_sheet_id_here
```
> Google Sheet ID는 스프레드시트 URL의 `/d/` 와 `/edit` 사이의 문자열입니다.
> 예: `https://docs.google.com/spreadsheets/d/[이 부분이 ID]/edit`

## 실행
```bash
# 전체 파이프라인 실행
python main.py

# 개별 소스 테스트
python collectors/dart_collector.py
python collectors/seibro_collector.py
python collectors/broker_collector.py

# Google Sheets 업로드만
python sheets_uploader.py
```

## 자동 실행 (cron 설정)
```bash
# 매일 오전 9시 실행
0 9 * * * cd /path/to/els_collector && python main.py >> logs/cron.log 2>&1
```

## 프로젝트 구조
```
els_collector/
├── main.py                  # 메인 실행 스크립트
├── config.py                # 설정 관리
├── sheets_uploader.py       # Google Sheets 연동
├── collectors/
│   ├── __init__.py
│   ├── dart_collector.py    # Open DART API 수집
│   ├── seibro_collector.py  # 세이브로 크롤링
│   └── broker_collector.py  # 증권사별 크롤링
├── .env                     # 환경변수 (직접 생성)
├── credentials.json         # Google 서비스계정 키 (직접 생성)
└── README.md
```
