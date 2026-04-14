"""
세이브로(SEIBro) 파생결합증권 발행/상환 현황 크롤링

세이브로는 공식 API를 제공하지 않으므로 웹 크롤링으로 데이터를 수집합니다.
내부적으로 POST 요청을 통해 JSON 형태의 데이터를 반환하는 엔드포인트를 활용합니다.

주의:
- 세이브로의 내부 API 구조는 변경될 수 있으므로 주기적으로 확인이 필요합니다.
- 과도한 요청은 IP 차단의 원인이 됩니다. 적절한 딜레이를 유지하세요.
"""

import time
import logging
from datetime import datetime, timedelta

import requests
import pandas as pd
from bs4 import BeautifulSoup

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import SEIBRO_BASE_URL

logger = logging.getLogger(__name__)

# ── 세이브로 내부 데이터 요청 URL ─────────────────────────────
# 파생결합증권 발행 현황 조회 (POST)
SEIBRO_ISSUE_URL = (
    f"{SEIBRO_BASE_URL}/websquare/engine/proworks/callServletService.jsp"
)

# 공통 헤더
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": f"{SEIBRO_BASE_URL}/websquare/control.jsp",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
}


class SeibroCollector:
    """세이브로에서 ELS 발행/상환 현황을 수집합니다."""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)

    # ── 방법 1: 내부 서비스 호출 (JSON) ───────────────────────
    def fetch_issuance_data(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        product_type: str = "ELS",
    ) -> pd.DataFrame:
        """
        세이브로 내부 API를 호출하여 ELS 발행 현황을 조회합니다.

        Parameters
        ----------
        start_date : str  "YYYYMMDD"
        end_date   : str  "YYYYMMDD"
        product_type : str  "ELS" 또는 "DLS"
        """
        today = datetime.now()
        if end_date is None:
            end_date = today.strftime("%Y%m%d")
        if start_date is None:
            start_date = (today - timedelta(days=30)).strftime("%Y%m%d")

        # 세이브로 내부 서비스 파라미터
        # ※ 이 파라미터는 세이브로 웹 개발자도구(Network 탭)에서 확인 가능
        payload = {
            "W2XPATH": "/IPORTAL/user/derivCombi/BIP_CNTS07001V.xml",
            "screenId": "derivCombi",
            "menuNo": "191",
            "isuCd": "",
            "isuNm": "",
            "rgtBgnDt": start_date,
            "rgtEndDt": end_date,
            "isurCd": "",
            "isurNm": "",
            "ELS_DLS_all": product_type,
            "orderBy": "rgtDt",
            "orderType": "desc",
            "START_PAGE": "1",
            "END_PAGE": "100",
        }

        try:
            resp = self.session.post(SEIBRO_ISSUE_URL, data=payload, timeout=30)
            data = resp.json()
        except requests.exceptions.JSONDecodeError:
            # JSON이 아닌 경우 HTML 파싱으로 전환
            logger.info("JSON 파싱 실패 → HTML 파싱으로 전환합니다.")
            return self._fallback_html_parse(start_date, end_date)
        except Exception as e:
            logger.error(f"세이브로 API 호출 실패: {e}")
            return pd.DataFrame()

        # JSON 응답 파싱
        rows = data.get("data", data.get("list", []))
        if not rows:
            logger.info("세이브로에서 수집된 데이터가 없습니다.")
            return pd.DataFrame()

        df = pd.DataFrame(rows)

        # 컬럼 매핑 (세이브로 내부 필드명 → 한글)
        col_map = {
            "isuNm": "종목명",
            "isurNm": "발행사",
            "rgtDt": "발행일",
            "xpDt": "만기일",
            "totalAmt": "발행금액(억원)",
            "basAssetNm": "기초자산",
            "prdtTpNm": "상품유형",
            "redeemStatusNm": "상환상태",
        }
        df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})
        df["수집일"] = today.strftime("%Y-%m-%d")

        target_cols = [
            "수집일", "종목명", "발행사", "발행일", "만기일",
            "발행금액(억원)", "기초자산", "상품유형", "상환상태",
        ]
        return df[[c for c in target_cols if c in df.columns]].reset_index(drop=True)

    # ── 방법 2: HTML 직접 파싱 (폴백) ─────────────────────────
    def _fallback_html_parse(self, start_date: str, end_date: str) -> pd.DataFrame:
        """
        세이브로 내부 API가 변경된 경우 HTML 페이지를 직접 파싱합니다.
        """
        url = (
            f"{SEIBRO_BASE_URL}/websquare/control.jsp"
            f"?w2xPath=/IPORTAL/user/derivCombi/BIP_CNTS07001V.xml"
            f"&menuNo=191"
        )
        try:
            resp = self.session.get(url, timeout=30)
            soup = BeautifulSoup(resp.text, "html.parser")

            # 테이블 추출 시도
            tables = pd.read_html(str(soup), flavor="bs4")
            if tables:
                df = tables[0]
                df["수집일"] = datetime.now().strftime("%Y-%m-%d")
                logger.info(f"HTML 파싱으로 {len(df)}건 수집")
                return df
        except Exception as e:
            logger.error(f"HTML 파싱 실패: {e}")

        return pd.DataFrame()

    # ── 방법 3: 개별 종목 상세 조회 ───────────────────────────
    def fetch_product_detail(self, isu_code: str) -> dict:
        """
        세이브로에서 개별 ELS 종목의 상세 정보를 조회합니다.
        (기초자산별 배리어, 쿠폰, 조기상환 조건 등)
        """
        detail_url = (
            f"{SEIBRO_BASE_URL}/websquare/control.jsp"
            f"?w2xPath=/IPORTAL/user/derivCombi/BIP_CNTS07002V.xml"
            f"&menuNo=192&isuCd={isu_code}"
        )
        try:
            resp = self.session.get(detail_url, timeout=15)
            soup = BeautifulSoup(resp.text, "html.parser")
            # 상세 파싱 로직은 세이브로 페이지 구조에 따라 커스터마이즈 필요
            return {"raw_html": str(soup)}
        except Exception as e:
            logger.error(f"상세 조회 실패 ({isu_code}): {e}")
            return {}

    # ── 전체 수집 실행 ─────────────────────────────────────────
    def collect(self, days: int = 30) -> pd.DataFrame:
        today = datetime.now()
        start = (today - timedelta(days=days)).strftime("%Y%m%d")
        end = today.strftime("%Y%m%d")

        df_els = self.fetch_issuance_data(start, end, "ELS")
        df_dls = self.fetch_issuance_data(start, end, "DLS")

        df = pd.concat([df_els, df_dls], ignore_index=True)
        logger.info(f"세이브로 수집 완료: {len(df)}건 (ELS {len(df_els)}, DLS {len(df_dls)})")
        return df


# ── 단독 실행 테스트 ───────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    collector = SeibroCollector()
    result = collector.collect(days=30)
    print(result.to_string(index=False))
    print(f"\n총 {len(result)}건 수집됨")
