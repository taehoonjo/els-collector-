#!/usr/bin/env python3
"""
ELS 데이터 수집 & Google Sheets 업로드 메인 스크립트

실행:
    python main.py              # 전체 파이프라인
    python main.py --source dart       # DART만
    python main.py --source seibro     # 세이브로만
    python main.py --source broker     # 증권사별만
    python main.py --days 60           # 최근 60일
    python main.py --no-upload         # 수집만 (업로드 안 함)
    python main.py --enrich            # DART 원문 파싱 포함
"""

import argparse
import logging
import sys
from datetime import datetime

import pandas as pd

from collectors import DartCollector, SeibroCollector, BrokerCollector
from sheets_uploader import SheetsUploader

# ── 로깅 설정 ─────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("els_collector")


def main():
    parser = argparse.ArgumentParser(description="증권사별 ELS 데이터 수집 파이프라인")
    parser.add_argument(
        "--source",
        choices=["dart", "seibro", "broker", "all"],
        default="all",
        help="수집 소스 선택 (기본: all)",
    )
    parser.add_argument("--days", type=int, default=30, help="수집 기간 (일, 기본: 30)")
    parser.add_argument("--no-upload", action="store_true", help="Google Sheets 업로드 건너뛰기")
    parser.add_argument("--enrich", action="store_true", help="DART 원문 상세 파싱 포함")
    parser.add_argument("--csv", action="store_true", help="CSV 파일로도 저장")
    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info("ELS 데이터 수집 파이프라인 시작")
    logger.info(f"소스: {args.source} | 기간: {args.days}일 | 업로드: {not args.no_upload}")
    logger.info("=" * 60)

    results = {}

    # ── 1. DART 수집 ──────────────────────────────────────────
    if args.source in ("dart", "all"):
        logger.info("▶ [1/3] DART 공시 수집...")
        try:
            dart = DartCollector()
            df_dart = dart.collect(days=args.days, enrich=args.enrich)
            results["dart"] = df_dart
            logger.info(f"  → {len(df_dart)}건 수집")
        except Exception as e:
            logger.error(f"  ✗ DART 수집 실패: {e}")
            results["dart"] = pd.DataFrame()

    # ── 2. 세이브로 수집 ──────────────────────────────────────
    if args.source in ("seibro", "all"):
        logger.info("▶ [2/3] 세이브로 발행현황 수집...")
        try:
            seibro = SeibroCollector()
            df_seibro = seibro.collect(days=args.days)
            results["seibro"] = df_seibro
            logger.info(f"  → {len(df_seibro)}건 수집")
        except Exception as e:
            logger.error(f"  ✗ 세이브로 수집 실패: {e}")
            results["seibro"] = pd.DataFrame()

    # ── 3. 증권사별 수집 ──────────────────────────────────────
    if args.source in ("broker", "all"):
        logger.info("▶ [3/3] 증권사별 상품 수집...")
        try:
            broker = BrokerCollector()
            df_broker = broker.collect()
            results["broker"] = df_broker
            logger.info(f"  → {len(df_broker)}건 수집")
        except Exception as e:
            logger.error(f"  ✗ 증권사별 수집 실패: {e}")
            results["broker"] = pd.DataFrame()

    # ── 4. CSV 저장 (선택) ────────────────────────────────────
    if args.csv:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        for name, df in results.items():
            if not df.empty:
                path = f"output_{name}_{timestamp}.csv"
                df.to_csv(path, index=False, encoding="utf-8-sig")
                logger.info(f"CSV 저장: {path}")

    # ── 5. Google Sheets 업로드 ───────────────────────────────
    if not args.no_upload:
        logger.info("▶ Google Sheets 업로드...")
        try:
            uploader = SheetsUploader()
            if uploader.spreadsheet is None:
                logger.error("  ✗ Google Sheets 연결 실패")
            else:
                if "dart" in results and not results["dart"].empty:
                    uploader.upload_dart(results["dart"])

                if "seibro" in results and not results["seibro"].empty:
                    uploader.upload_seibro(results["seibro"])

                if "broker" in results and not results["broker"].empty:
                    uploader.upload_broker_comparison(results["broker"])

                logger.info("  ✓ Google Sheets 업로드 완료!")
        except Exception as e:
            logger.error(f"  ✗ Google Sheets 업로드 실패: {e}")

    # ── 6. 요약 ───────────────────────────────────────────────
    logger.info("=" * 60)
    logger.info("수집 결과 요약:")
    for name, df in results.items():
        source_name = {
            "dart": "DART 발행공시",
            "seibro": "세이브로 현황",
            "broker": "증권사별 상품",
        }.get(name, name)
        logger.info(f"  {source_name}: {len(df)}건")
    logger.info("=" * 60)
    logger.info("파이프라인 완료!")


if __name__ == "__main__":
    main()
