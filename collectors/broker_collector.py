"""
증권사별 ELS 상품 목록 수집 (Selenium + 텍스트 파싱)

증권사 ELS 페이지는 커스텀 UI 컴포넌트를 사용하므로
HTML 테이블 파싱이 아닌 *렌더링된 페이지 텍스트*를 정규식으로 파싱합니다.

필요 패키지: selenium, webdriver-manager, pandas
Chrome 브라우저가 설치되어 있어야 합니다.
"""

import re
import time
import logging
from datetime import datetime
from typing import Optional

import pandas as pd

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import BROKERS

logger = logging.getLogger(__name__)

try:
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    from webdriver_manager.chrome import ChromeDriverManager
    SELENIUM_AVAILABLE = True
except ImportError:
    SELENIUM_AVAILABLE = False
    logger.error("pip install selenium webdriver-manager 를 실행하세요.")


def create_driver(headless: bool = True):
    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument(
        "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
    opts.add_argument("--ignore-certificate-errors")
    opts.add_experimental_option("excludeSwitches", ["enable-logging"])
    service = Service(ChromeDriverManager().install())
    return webdriver.Chrome(service=service, options=opts)


# ── 기초자산 분리 유틸 ───────────────────────────────────────
KNOWN_ASSETS = [
    "KOSPI200", "KOSPI 200", "S&P500", "S&P 500",
    "EUROSTOXX50", "EURO STOXX 50", "EUROSTOXX 50",
    "Nikkei225", "Nikkei 225", "NIKKEI225",
    "HSCEI", "HSI", "KOSDAQ150",
    "TSLA_UW", "TSLA", "NVIDIA", "BROADCOM", "AMZN", "AAPL", "MSFT", "META",
    "삼성전자", "SK하이닉스", "현대차", "HD현대중공업", "LG에너지솔루션",
    "카카오", "NAVER", "셀트리온", "기아", "포스코홀딩스",
    "WTI", "BRENT", "금", "GOLD",
]

def split_assets(raw: str) -> str:
    """연속된 기초자산 문자열을 쉼표로 분리"""
    if not raw:
        return ""
    # 이미 쉼표나 /로 분리된 경우
    if "," in raw or "/" in raw:
        return raw
    # 알려진 자산명으로 분리 시도 (긴 이름부터)
    result = raw
    found = []
    remaining = raw
    for asset in sorted(KNOWN_ASSETS, key=len, reverse=True):
        if asset in remaining:
            found.append(asset)
            remaining = remaining.replace(asset, "", 1)
    if found:
        return ", ".join(found)
    return raw


class BrokerCollector:
    def __init__(self, headless: bool = True):
        self.headless = headless
        self.today = datetime.now().strftime("%Y-%m-%d")
        self.year = datetime.now().strftime("%Y")
        self.parsers = {
            "삼성증권": self._parse_samsung,
            "미래에셋증권": self._parse_generic,
            "KB증권": self._parse_generic,
            "NH투자증권": self._parse_generic,
            "한국투자증권": self._parse_generic,
            "하나증권": self._parse_generic,
            "신한투자증권": self._parse_generic,
            "키움증권": self._parse_kiwoom,
        }

    def _make_row(self, broker, **kwargs):
        base = {
            "수집일": self.today, "증권사": broker,
            "상품명": "", "기초자산": "", "수익률(%/년)": "",
            "녹인배리어(%)": "", "만기(개월)": "", "조기상환주기(개월)": "",
            "청약시작일": "", "청약종료일": "", "발행예정일": "", "비고": "",
        }
        base.update(kwargs)
        return base

    def _get_page_text(self, driver, url, wait_sec=8):
        """페이지 로딩 후 body 텍스트 반환"""
        driver.get(url)
        time.sleep(wait_sec)
        try:
            body = driver.find_element(By.TAG_NAME, "body")
            return body.text
        except Exception:
            return ""

    # ── 삼성증권 파서 (확인 완료) ─────────────────────────────
    def _parse_samsung(self, driver, broker="삼성증권") -> list[dict]:
        url = BROKERS[broker]["els_url"]
        text = self._get_page_text(driver, url, wait_sec=10)
        rows = []

        # 패턴: "ELS 제XXXXX회" 기준으로 상품 블록 분리
        blocks = re.split(r"(?=ELS 제\d+회)", text)

        for block in blocks:
            m_name = re.search(r"(ELS 제\d+회)", block)
            if not m_name:
                continue
            product_name = m_name.group(1)

            # 만기/조기상환주기: "3년/3개월" 또는 "1년/6개월"
            m_term = re.search(r"(\d+)년/(\d+)개월", block)
            maturity = ""
            autocall = ""
            if m_term:
                maturity = str(int(m_term.group(1)) * 12)
                autocall = m_term.group(2)

            # 녹인배리어: 숫자% 뒤에 -( 가 오는 패턴
            m_barrier = re.search(r",\s*(\d+)%\s*-\s*\(", block)
            barrier = m_barrier.group(1) if m_barrier else ""

            # 수익률: "세전 연 XX%" 또는 "세전 연 XX.XX%"
            m_rate = re.search(r"세전\s*연\s*([\d.]+)%", block)
            rate = m_rate.group(1) if m_rate else ""

            # 기초자산: 수익률 뒤~"세전연" 전의 텍스트에서 추출
            # 위험등급과 상환방식 뒤에 나오는 자산명들
            m_assets = re.search(
                r"(?:스텝다운|월지급식|만기상환형|NOKI)\s+(.+?)\s+세전연",
                block
            )
            if not m_assets:
                m_assets = re.search(
                    r"(?:원금비보장|원금지급형)\s+(?:스텝다운|월지급식|만기상환형)\s+(.+?)\s+세전연",
                    block
                )
            underlying = split_assets(m_assets.group(1).strip()) if m_assets else ""

            # 청약기간
            m_sub = re.search(r"청약기간.*?(\d{2}-\d{2})\s*~\s*(\d{2}-\d{2})", block)
            sub_start = f"{self.year}-{m_sub.group(1)}" if m_sub else ""
            sub_end = f"{self.year}-{m_sub.group(2)}" if m_sub else ""

            rows.append(self._make_row(
                broker,
                상품명=product_name,
                기초자산=underlying,
                **{"수익률(%/년)": rate},
                **{"녹인배리어(%)": barrier},
                **{"만기(개월)": maturity},
                **{"조기상환주기(개월)": autocall},
                청약시작일=sub_start,
                청약종료일=sub_end,
            ))

        if not rows:
            rows.append(self._make_row(broker, 비고="데이터 없음 — URL 또는 페이지 구조 확인 필요"))
        logger.info(f"  → {broker}: {len(rows)}건 수집")
        return rows

    # ── 키움증권 파서 ────────────────────────────────────────
    def _parse_kiwoom(self, driver, broker="키움증권") -> list[dict]:
        url = BROKERS[broker]["els_url"]
        text = self._get_page_text(driver, url, wait_sec=12)
        rows = []

        # 디버그: 페이지 텍스트 저장 (파싱 실패 시 확인용)
        debug_path = f"debug_kiwoom_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        try:
            with open(debug_path, "w", encoding="utf-8") as f:
                f.write(text)
            logger.info(f"  [디버그] 키움 페이지 텍스트 저장: {debug_path}")
        except Exception:
            pass

        # 패턴 1: "ELS XXXX호" 또는 "제XXXX회" 또는 "ELSXXXX호"
        blocks = re.split(r"(?=(?:키움\s*)?ELS\s*\d+호|제\s*\d+회\s*ELS|ELS\s*제?\d+회)", text)

        for block in blocks:
            m_name = re.search(r"((?:키움\s*)?ELS\s*\d+호|제\s*\d+회\s*ELS|ELS\s*제?\d+회)", block)
            if not m_name:
                continue
            product_name = m_name.group(1).strip()

            # 만기/조기상환
            m_term = re.search(r"(\d+)\s*년\s*/?\s*(\d+)\s*개월", block)
            if not m_term:
                m_term = re.search(r"(\d+)\s*개월\s*/?\s*(\d+)\s*개월", block)
            maturity = ""
            autocall = ""
            if m_term:
                first = int(m_term.group(1))
                second = m_term.group(2)
                if first <= 5:  # N년/M개월
                    maturity = str(first * 12)
                else:  # N개월/M개월
                    maturity = str(first)
                autocall = second

            # 녹인배리어
            m_barrier = re.search(r"(?:녹인|KI|낙인|배리어|Knock-?In)[^\d]*([\d.]+)\s*%", block, re.IGNORECASE)
            if not m_barrier:
                m_barrier = re.search(r",\s*(\d{2,3})%\s*-?\s*[\(\[]", block)
            barrier = m_barrier.group(1) if m_barrier else ""

            # 수익률
            m_rate = re.search(r"(?:세전\s*)?(?:연\s*)?([\d.]+)\s*%\s*/?\s*년?", block)
            if not m_rate:
                m_rate = re.search(r"([\d.]+)\s*%", block)
            rate = m_rate.group(1) if m_rate else ""

            # 기초자산
            m_assets = re.search(
                r"(?:기초자산|기초)\s*[:\s]*([\w\s,/&()]+?)(?:\n|수익률|만기|청약|배리어|녹인|\d+%)",
                block
            )
            underlying = ""
            if m_assets:
                underlying = m_assets.group(1).strip()
            else:
                # 알려진 자산명으로 직접 탐색
                found_assets = []
                for asset in sorted(KNOWN_ASSETS, key=len, reverse=True):
                    if asset in block:
                        found_assets.append(asset)
                if found_assets:
                    underlying = ", ".join(found_assets[:5])

            # 청약기간
            m_sub = re.search(r"(\d{4}[.\-/]\d{2}[.\-/]\d{2})\s*~\s*(\d{4}[.\-/]\d{2}[.\-/]\d{2})", block)
            if not m_sub:
                m_sub = re.search(r"(\d{2}[.\-/]\d{2})\s*~\s*(\d{2}[.\-/]\d{2})", block)
            sub_start = ""
            sub_end = ""
            if m_sub:
                s, e = m_sub.group(1), m_sub.group(2)
                sub_start = f"{self.year}-{s}" if len(s) <= 5 else s.replace(".", "-").replace("/", "-")
                sub_end = f"{self.year}-{e}" if len(e) <= 5 else e.replace(".", "-").replace("/", "-")

            rows.append(self._make_row(
                broker,
                상품명=product_name,
                기초자산=underlying,
                **{"수익률(%/년)": rate},
                **{"녹인배리어(%)": barrier},
                **{"만기(개월)": maturity},
                **{"조기상환주기(개월)": autocall},
                청약시작일=sub_start,
                청약종료일=sub_end,
            ))

        if not rows:
            rows.append(self._make_row(broker,
                비고=f"파싱 실패 — {debug_path} 파일을 보내주시면 맞춤 수정해드립니다"))
        logger.info(f"  → {broker}: {len(rows)}건 수집")
        return rows

    # ── 범용 텍스트 파서 (기본) ───────────────────────────────
    def _parse_generic(self, driver, broker) -> list[dict]:
        url = BROKERS[broker]["els_url"]
        text = self._get_page_text(driver, url, wait_sec=10)
        rows = []

        # ELS 상품명 패턴 탐색 (여러 증권사 공통)
        patterns = [
            r"(ELS[- ]?제?\s*\d+호?회?)",
            r"(제\s*\d+회\s*ELS)",
            r"(ELS\s*\d+-\d+)",
            r"(ELS\d+호)",
        ]

        product_names = []
        for pat in patterns:
            found = re.findall(pat, text)
            if found:
                product_names.extend(found)
                break

        if product_names:
            # 상품명을 기준으로 블록 분리 시도
            for name in product_names[:30]:  # 최대 30개
                # 해당 상품명 주변 텍스트에서 정보 추출 시도
                idx = text.find(name)
                if idx < 0:
                    continue
                context = text[max(0, idx - 200):idx + 500]

                m_rate = re.search(r"(?:연\s*|연수익률?\s*)([\d.]+)\s*%", context)
                m_barrier = re.search(r"(?:녹인|배리어|KI|낙인)[^\d]*([\d.]+)\s*%", context)
                m_term = re.search(r"(\d+)\s*(?:년|개월)", context)

                rows.append(self._make_row(
                    broker,
                    상품명=name.strip(),
                    **{"수익률(%/년)": m_rate.group(1) if m_rate else ""},
                    **{"녹인배리어(%)": m_barrier.group(1) if m_barrier else ""},
                    **{"만기(개월)": m_term.group(1) if m_term else ""},
                    비고="자동 추출 — 검증 필요",
                ))

        if not rows:
            # 최소한 페이지에 ELS 관련 내용이 있는지 확인
            has_els = bool(re.search(r"ELS|파생결합|주가연계", text))
            if has_els:
                rows.append(self._make_row(broker, 비고="ELS 데이터 존재하나 파서 미구현 — 수동 확인 필요"))
            else:
                rows.append(self._make_row(broker, 비고="페이지 접근 실패 또는 URL 변경"))

        logger.info(f"  → {broker}: {len(rows)}건")
        return rows

    # ── 전체 수집 ─────────────────────────────────────────────
    def collect(self, brokers: Optional[list[str]] = None) -> pd.DataFrame:
        if not SELENIUM_AVAILABLE:
            logger.error("Selenium 미설치")
            return pd.DataFrame()

        all_rows = []
        target = brokers or list(self.parsers.keys())
        driver = None

        try:
            logger.info("Chrome 브라우저 시작...")
            driver = create_driver(headless=self.headless)

            for broker in target:
                logger.info(f"수집 중: {broker}...")
                try:
                    parser = self.parsers.get(broker, self._parse_generic)
                    if parser == self._parse_generic:
                        rows = parser(driver, broker)
                    else:
                        rows = parser(driver, broker)
                    all_rows.extend(rows)
                except Exception as e:
                    logger.error(f"  ✗ {broker} 실패: {e}")
                    all_rows.append(self._make_row(broker, 비고=f"수집 실패: {e}"))
                time.sleep(2)

        except Exception as e:
            logger.error(f"Chrome 시작 실패: {e}")
        finally:
            if driver:
                driver.quit()
                logger.info("Chrome 종료")

        df = pd.DataFrame(all_rows)
        logger.info(f"총 {len(df)}건 수집 완료")
        return df


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    collector = BrokerCollector(headless=True)
    result = collector.collect()
    if not result.empty:
        print(result.to_string(index=False))
        fname = f"els_broker_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        result.to_csv(fname, index=False, encoding="utf-8-sig")
        print(f"\nCSV: {fname}")
