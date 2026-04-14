"""
Open DART API를 통한 ELS 파생결합증권 증권신고서 수집

사용 API:
  - 공시검색 (list.json): 기간별·유형별 공시 목록 조회
  - 공시서류 원문 (document.xml): 증권신고서 원문 파싱 (선택)

필요 패키지: requests, pandas
선택 패키지: opendartreader (편의 래퍼)
"""

import re
import time
import logging
from datetime import datetime, timedelta

import requests
import pandas as pd

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import DART_API_KEY, DART_REPORT_TYPES, DART_SEARCH_DAYS, BROKERS

logger = logging.getLogger(__name__)

DART_LIST_URL = "https://opendart.fss.or.kr/api/list.json"


class DartCollector:
    """Open DART에서 ELS 관련 증권신고서를 수집합니다."""

    def __init__(self, api_key: str = DART_API_KEY):
        self.api_key = api_key
        if not self.api_key:
            logger.warning("DART_API_KEY가 설정되지 않았습니다. .env를 확인하세요.")

    # ── 공시 목록 조회 ─────────────────────────────────────────
    def fetch_filings(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        corp_codes: list[str] | None = None,
    ) -> pd.DataFrame:
        """
        파생결합증권 관련 증권신고서 목록을 가져옵니다.

        Parameters
        ----------
        start_date : str  "YYYYMMDD" (기본: 오늘 - DART_SEARCH_DAYS)
        end_date   : str  "YYYYMMDD" (기본: 오늘)
        corp_codes : list  조회할 법인 고유번호 목록 (None이면 전체)

        Returns
        -------
        pd.DataFrame  컬럼: 발행사, 보고서명, 제출일, 보고서번호, ...
        """
        if not self.api_key:
            return pd.DataFrame()

        today = datetime.now()
        if end_date is None:
            end_date = today.strftime("%Y%m%d")
        if start_date is None:
            start_date = (today - timedelta(days=DART_SEARCH_DAYS)).strftime("%Y%m%d")

        all_rows = []
        for detail_ty in DART_REPORT_TYPES:
            page = 1
            while True:
                params = {
                    "crtfc_key": self.api_key,
                    "bgn_de": start_date,
                    "end_de": end_date,
                    "pblntf_detail_ty": detail_ty,  # C003: 증권신고(파생결합증권), C008: 소액공모(파생결합증권)
                    "page_no": page,
                    "page_count": 100,
                }
                try:
                    resp = requests.get(DART_LIST_URL, params=params, timeout=15)
                    data = resp.json()
                except Exception as e:
                    logger.error(f"DART API 호출 실패: {e}")
                    break

                status = data.get("status", "")
                if status == "013":  # 조회 결과 없음
                    break
                if status != "000":
                    logger.error(f"DART 오류: {data.get('message')}")
                    break

                rows = data.get("list", [])
                all_rows.extend(rows)

                total_page = data.get("total_page", 1)
                if page >= total_page:
                    break
                page += 1
                time.sleep(0.5)  # rate limit 방지

        if not all_rows:
            logger.info("DART에서 수집된 ELS 공시가 없습니다.")
            return pd.DataFrame()

        df = pd.DataFrame(all_rows)

        # ELS/DLS 관련만 필터 (보고서명에 'ELS', 'DLS', '파생결합' 포함)
        mask = df["report_nm"].str.contains(
            "ELS|DLS|파생결합|주가연계|지수연계", case=False, na=False
        )
        df = df[mask].copy()

        # 특정 증권사만 필터
        if corp_codes:
            df = df[df["corp_code"].isin(corp_codes)]

        # 컬럼 정리
        df = df.rename(columns={
            "corp_name": "발행사",
            "report_nm": "보고서명",
            "rcept_dt": "제출일",
            "rcept_no": "보고서번호",
        })
        df["수집일"] = today.strftime("%Y-%m-%d")
        df["발행금액(억원)"] = ""  # 원문 파싱 시 채움
        df["기초자산"] = ""
        df["만기(개월)"] = ""
        df["비고"] = ""

        cols = [
            "수집일", "발행사", "보고서명", "제출일", "보고서번호",
            "발행금액(억원)", "기초자산", "만기(개월)", "비고",
        ]
        return df[[c for c in cols if c in df.columns]].reset_index(drop=True)

    # ── 증권신고서 원문에서 상세 정보 파싱 (선택) ─────────────
    def enrich_filing_detail(self, rcept_no: str) -> dict:
        """
        특정 보고서의 원문을 가져와 발행금액, 기초자산 등을 파싱합니다.
        (DART 원문 API 활용 — 호출량 제한 주의)
        """
        url = "https://opendart.fss.or.kr/api/document.xml"
        params = {"crtfc_key": self.api_key, "rcept_no": rcept_no}

        try:
            resp = requests.get(url, params=params, timeout=30)
            text = resp.text

            # 간단한 정규식 파싱 예시
            amount_match = re.search(r"발행총액[^0-9]*([0-9,]+)", text)
            asset_match = re.search(
                r"기초자산[^가-힣A-Z]*([\w\s,&]+?)(?:\s*[<\n])", text
            )

            return {
                "발행금액": amount_match.group(1) if amount_match else "",
                "기초자산": asset_match.group(1).strip() if asset_match else "",
            }
        except Exception as e:
            logger.error(f"원문 파싱 실패 ({rcept_no}): {e}")
            return {}

    # ── 전체 수집 실행 ─────────────────────────────────────────
    def collect(self, days: int = DART_SEARCH_DAYS, enrich: bool = False) -> pd.DataFrame:
        """
        ELS 공시 목록 수집 후, 선택적으로 상세 정보를 보강합니다.
        """
        corp_codes = [v["dart_corp_code"] for v in BROKERS.values()]
        end = datetime.now().strftime("%Y%m%d")
        start = (datetime.now() - timedelta(days=days)).strftime("%Y%m%d")

        df = self.fetch_filings(start, end, corp_codes)

        if enrich and not df.empty:
            logger.info(f"원문 상세 파싱 시작 ({len(df)}건)...")
            for idx, row in df.iterrows():
                detail = self.enrich_filing_detail(row["보고서번호"])
                if detail.get("발행금액"):
                    df.at[idx, "발행금액(억원)"] = detail["발행금액"]
                if detail.get("기초자산"):
                    df.at[idx, "기초자산"] = detail["기초자산"]
                time.sleep(1)  # rate limit

        logger.info(f"DART 수집 완료: {len(df)}건")
        return df


# ── 단독 실행 테스트 ───────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    collector = DartCollector()
    result = collector.collect(days=30, enrich=False)
    print(result.to_string(index=False))
    print(f"\n총 {len(result)}건 수집됨")
