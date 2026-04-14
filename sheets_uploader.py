"""
Google Sheets 연동 모듈

gspread 라이브러리를 사용하여 수집한 ELS 데이터를
Google Sheets의 각 탭(시트)에 업로드합니다.

연동 방식:
  1. 서비스 계정(Service Account) 인증 → credentials.json
  2. 시트 ID로 스프레드시트 접근
  3. 탭별로 헤더 설정 + 데이터 append 또는 전체 교체

설정 방법은 README.md의 "Google Sheets API 설정" 참조.
"""

import logging
from pathlib import Path
from datetime import datetime

import pandas as pd

try:
    import gspread
    from google.oauth2.service_account import Credentials
    GSPREAD_AVAILABLE = True
except ImportError:
    GSPREAD_AVAILABLE = False

from config import GOOGLE_SHEET_ID, CREDENTIALS_PATH, SHEET_COLUMNS

logger = logging.getLogger(__name__)

# Google API 스코프
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


class SheetsUploader:
    """Google Sheets에 데이터를 업로드합니다."""

    def __init__(
        self,
        sheet_id: str = GOOGLE_SHEET_ID,
        credentials_path: str | Path = CREDENTIALS_PATH,
    ):
        self.sheet_id = sheet_id
        self.credentials_path = Path(credentials_path)
        self.gc = None
        self.spreadsheet = None

        if not GSPREAD_AVAILABLE:
            logger.error(
                "gspread가 설치되지 않았습니다. "
                "pip install gspread google-auth 를 실행하세요."
            )
            return

        self._authenticate()

    # ── 인증 ───────────────────────────────────────────────────
    def _authenticate(self):
        if not self.credentials_path.exists():
            logger.error(
                f"credentials.json을 찾을 수 없습니다: {self.credentials_path}\n"
                "README.md의 'Google Sheets API 설정' 섹션을 참고하세요."
            )
            return

        if not self.sheet_id:
            logger.error(
                "GOOGLE_SHEET_ID가 설정되지 않았습니다. .env를 확인하세요."
            )
            return

        try:
            creds = Credentials.from_service_account_file(
                str(self.credentials_path), scopes=SCOPES
            )
            self.gc = gspread.authorize(creds)
            self.spreadsheet = self.gc.open_by_key(self.sheet_id)
            logger.info(f"Google Sheets 연결 성공: {self.spreadsheet.title}")
        except Exception as e:
            logger.error(f"Google Sheets 인증 실패: {e}")

    # ── 시트(탭) 가져오기 또는 생성 ───────────────────────────
    def _get_or_create_worksheet(self, title: str, headers: list[str]):
        """시트가 없으면 새로 만들고, 있으면 반환합니다."""
        try:
            ws = self.spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound:
            ws = self.spreadsheet.add_worksheet(
                title=title, rows=1000, cols=len(headers)
            )
            # 헤더 삽입
            ws.update("A1", [headers])
            # 헤더 행 서식 (볼드 + 배경색)
            ws.format("A1:Z1", {
                "textFormat": {"bold": True},
                "backgroundColor": {"red": 0.9, "green": 0.93, "blue": 0.98},
            })
            logger.info(f"시트 생성됨: {title}")
        return ws

    # ── 데이터 업로드: 추가(append) 모드 ──────────────────────
    def append_data(self, sheet_name: str, df: pd.DataFrame):
        """
        기존 데이터 아래에 새 데이터를 추가합니다.
        중복 방지를 위해 같은 날짜의 데이터는 덮어씁니다.
        """
        if self.spreadsheet is None or df.empty:
            return

        headers = SHEET_COLUMNS.get(sheet_name, list(df.columns))
        ws = self._get_or_create_worksheet(sheet_name, headers)

        # DataFrame 컬럼을 시트 헤더에 맞춤
        for col in headers:
            if col not in df.columns:
                df[col] = ""
        df = df[headers]

        # NaN → 빈 문자열
        df = df.fillna("")

        # 기존 데이터 중 오늘 날짜 행 삭제 (중복 방지)
        today = datetime.now().strftime("%Y-%m-%d")
        existing = ws.get_all_values()
        if len(existing) > 1:
            # 수집일 컬럼 인덱스 찾기
            header_row = existing[0]
            if "수집일" in header_row:
                date_col = header_row.index("수집일")
                rows_to_delete = []
                for i, row in enumerate(existing[1:], start=2):
                    if len(row) > date_col and row[date_col] == today:
                        rows_to_delete.append(i)
                # 뒤에서부터 삭제 (인덱스 shift 방지)
                for row_idx in reversed(rows_to_delete):
                    ws.delete_rows(row_idx)

        # 새 데이터 추가
        values = df.values.tolist()
        if values:
            ws.append_rows(values, value_input_option="USER_ENTERED")
            logger.info(f"[{sheet_name}] {len(values)}행 업로드 완료")

    # ── 데이터 업로드: 전체 교체 모드 ─────────────────────────
    def replace_data(self, sheet_name: str, df: pd.DataFrame):
        """
        시트의 모든 데이터를 새 데이터로 교체합니다.
        (스냅샷 방식 — 현재 청약 가능 상품 목록 등에 적합)
        """
        if self.spreadsheet is None or df.empty:
            return

        headers = SHEET_COLUMNS.get(sheet_name, list(df.columns))
        ws = self._get_or_create_worksheet(sheet_name, headers)

        for col in headers:
            if col not in df.columns:
                df[col] = ""
        df = df[headers].fillna("")

        # 시트 전체 클리어 후 재작성
        ws.clear()
        all_values = [headers] + df.values.tolist()
        ws.update("A1", all_values, value_input_option="USER_ENTERED")

        # 헤더 서식 복원
        ws.format("A1:Z1", {
            "textFormat": {"bold": True},
            "backgroundColor": {"red": 0.9, "green": 0.93, "blue": 0.98},
        })
        logger.info(f"[{sheet_name}] 전체 교체 완료: {len(df)}행")

    # ── 편의 메서드 ────────────────────────────────────────────
    def upload_dart(self, df: pd.DataFrame):
        self.append_data("DART_발행공시", df)

    def upload_seibro(self, df: pd.DataFrame):
        self.append_data("세이브로_발행현황", df)

    def upload_broker_comparison(self, df: pd.DataFrame):
        self.replace_data("증권사별_상품비교", df)


# ── 단독 실행 테스트 ───────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    # 더미 데이터로 연결 테스트
    uploader = SheetsUploader()
    if uploader.spreadsheet:
        test_df = pd.DataFrame([{
            "수집일": datetime.now().strftime("%Y-%m-%d"),
            "증권사": "테스트",
            "상품명": "연결 테스트",
            "기초자산": "KOSPI200, S&P500",
            "수익률(%/년)": "8.5",
            "녹인배리어(%)": "45",
            "만기(개월)": "36",
            "조기상환주기(개월)": "6",
            "청약시작일": "",
            "청약종료일": "",
            "발행예정일": "",
            "비고": "연결 테스트 데이터",
        }])
        uploader.upload_broker_comparison(test_df)
        print("Google Sheets 업로드 테스트 완료!")
    else:
        print("Google Sheets 연결 실패. 설정을 확인하세요.")
