"""
설정 관리 모듈
- .env 파일에서 API 키, Sheet ID 등을 읽어옵니다.
- 수집 대상 증권사 목록, 컬럼 매핑 등을 정의합니다.
"""

import os
from pathlib import Path

# ── .env 로드 (dotenv 없이 직접 파싱) ──────────────────────────
env_path = Path(__file__).parent / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, val = line.split("=", 1)
            os.environ.setdefault(key.strip(), val.strip())

# ── API 키 ─────────────────────────────────────────────────────
DART_API_KEY = os.environ.get("DART_API_KEY", "")
GOOGLE_SHEET_ID = os.environ.get("GOOGLE_SHEET_ID", "")
CREDENTIALS_PATH = Path(__file__).parent / "credentials.json"

# ── 수집 대상 증권사 (DART 고유번호 & 웹 URL) ─────────────────
BROKERS = {
    "삼성증권": {
        "dart_corp_code": "00126380",
        "els_url": "https://www.samsungpop.com/ux/kor/finance/els/saleGoods/search.do",
    },
    "미래에셋증권": {
        "dart_corp_code": "00111722",
        "els_url": "https://securities.miraeasset.com/hki/hki3028/r01.do",
    },
    "KB증권": {
        "dart_corp_code": "00163889",
        "els_url": "https://www.kbsec.com/go.able?linkcd=s0703010100",
    },
    "NH투자증권": {
        "dart_corp_code": "00120182",
        "els_url": "https://www.nhqv.com/market/els/els_list.do",
    },
    "한국투자증권": {
        "dart_corp_code": "00131054",
        "els_url": "https://www.truefriend.com/main/mall/openels/EdlsInfo.jsp",
    },
    "하나증권": {
        "dart_corp_code": "00126246",
        "els_url": "https://www.hanaw.com/main/finance/els/list.cmd",
    },
    "신한투자증권": {
        "dart_corp_code": "00138321",
        "els_url": "https://www.shinhaninvest.com/siw/wealth-management/els-dls/els-list.do",
    },
    "키움증권": {
        "dart_corp_code": "00296290",
        "els_url": "https://www.kiwoom.com/wm/edl/es010/edlElsView",
    },
}

# ── Google Sheets 시트(탭)별 컬럼 정의 ────────────────────────
SHEET_COLUMNS = {
    "DART_발행공시": [
        "수집일", "발행사", "보고서명", "제출일", "보고서번호",
        "발행금액(억원)", "기초자산", "만기(개월)", "비고",
    ],
    "세이브로_발행현황": [
        "수집일", "종목명", "발행사", "발행일", "만기일",
        "발행금액(억원)", "기초자산", "상품유형", "상환상태",
    ],
    "증권사별_상품비교": [
        "수집일", "증권사", "상품명", "기초자산", "수익률(%/년)",
        "녹인배리어(%)", "만기(개월)", "조기상환주기(개월)",
        "청약시작일", "청약종료일", "발행예정일", "비고",
    ],
}

# ── 세이브로 설정 ─────────────────────────────────────────────
SEIBRO_BASE_URL = "https://seibro.or.kr"
SEIBRO_ELS_URL = (
    "https://seibro.or.kr/websquare/control.jsp"
    "?w2xPath=/IPORTAL/user/derivCombi/BIP_CNTS07001V.xml"
    "&menuNo=191"
)

# ── DART 검색 조건 ────────────────────────────────────────────
DART_REPORT_TYPES = ["C003", "C008"]  # C003: 증권신고(파생결합증권), C008: 소액공모(파생결합증권) → pblntf_detail_ty 용
DART_SEARCH_DAYS = 30  # 최근 N일간 공시 검색
