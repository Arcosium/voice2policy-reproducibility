#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KOWEPS(한국복지패널)·NaSTaB(재정패널) 분석용 변수 추출.

설계서 모듈 B 분모/분자용:
  KOWEPS: 공적급여 수급 여부·소득·부채·가구특성 → take-up 학습 원자료
  NaSTaB: 근로장려금(EITC) 수혜 → 신청주의 행동 보조 검증

주의: koweps_hp*.dta는 1.4GB. columns= 인자로 필요한 변수만 읽고, chunksize로 청크 처리.
      변수 매칭은 코드북 라벨을 참고했으나 최종 확정은 KOWEPS 유저가이드와 대조 필요.

출력:
  2_수정데이터/koweps_household_extract_2006_2025.utf8.csv
  2_수정데이터/koweps_person_extract_2006_2025.utf8.csv
  2_수정데이터/nastab_household_eitc_w14_w17.utf8.csv
  2_수정데이터/nastab_person_income_w14_w17.utf8.csv
  3_메타데이터/microdata/extract_variable_manifest.csv (선정 변수와 라벨)
"""
import csv
import sys
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parents[1]
RAW = BASE / "1_원본데이터" / "microdata"
DEST = BASE / "2_수정데이터"
META = BASE / "3_메타데이터" / "microdata"
DEST.mkdir(parents=True, exist_ok=True)
META.mkdir(parents=True, exist_ok=True)

# ---- KOWEPS 가구파일 (long) ----
KOWEPS_H_PATH = RAW / "koweps" / "koweps_h01_20_long_260331.dta"
KOWEPS_H_COLS = [
    # ID/시간
    "h_merkey", "year", "wv",
    # 가중치
    "h_ws", "h_ws_all", "h_ws_n_all",
    # 지역
    "h_reg5", "h_reg7",
    # 균등화소득 카테고리
    "h_hc", "h_hc_all", "h_hc_n_all",
    # 소득
    "h_din", "h_cin", "h_flag",
    # 부채 (long 통합)
    "h09_1", "h09_5aq1", "h09_6", "h09_7",
    # 국민기초 신청·수급 (통합급여, 2020년 이전)
    "h12_1", "nh12_1", "h12_7", "nh12_7",
    # 국민기초 신청·수급 (맞춤형급여, 2021년~)
    "h12_2_11aq1", "h12_2_11aq2", "h12_2_11aq4",
    "h12_2_11aq13", "h12_2_11aq14",
    # 급여별 수급 여부 (7~12차)
    "h01_11aq1", "h01_11aq4", "h01_11aq7", "h01_11aq9",
    # 급여 총액
    "h08_11aq3", "h08_11aq5", "h08_11aq8", "h08_195",
]

# ---- KOWEPS 가구원파일 (1.4GB) ----
KOWEPS_HP_PATH = RAW / "koweps" / "koweps_hp01_20_long_260331.dta"
KOWEPS_HP_COLS = [
    "h_merkey", "h_pid", "year", "wv",
    # 근로소득 (개인)
    "h_pers_income1", "h_pers_income2", "h_pers_income3",
    "h_inc2", "h_inc3",
    "h_inc2_1", "h_inc2_2", "h_inc3_1", "h_inc3_2", "h_inc4_1", "h_inc4_2",
    # 근로장려세제 (개인)
    "h12_1_4aq1", "h12_1_4aq2", "h12_1_4aq3",
    "h12_1_5aq1", "h12_1_5aq2", "h12_1_5aq3", "h12_1_5aq4", "h12_1_5aq5",
    # 자녀장려세제
    "h12_1_11aq1",
]

# ---- NaSTaB 최근 4개 웨이브 ----
NASTAB_WAVES = [14, 15, 16, 17]

def nastab_h_cols(w: int) -> list[str]:
    return [
        f"hid{w:02d}", f"hid{w:02d}b",
        f"h{w:02d}cwt", f"h{w:02d}mcwt", f"h{w:02d}lwt",
        f"hs{w:02d}b10", f"hs{w:02d}b12",
        f"h{w:02d}inc", f"h{w:02d}inc_a", f"h{w:02d}inc_b",
        # EITC (Ha)
        f"h{w:02d}ha002", f"h{w:02d}ha003", f"h{w:02d}ha013",
        f"h{w:02d}ha004", f"h{w:02d}ha014",
        f"h{w:02d}ha006", f"h{w:02d}ha016",
        # 자녀장려금 (Hb)
        f"h{w:02d}hb001", f"h{w:02d}hb002",
    ]

def nastab_p_cols(w: int) -> list[str]:
    return [
        f"pid{w:02d}", f"hid{w:02d}",
        f"pw{w:02d}gen", f"pw{w:02d}byr", f"pw{w:02d}mar",
        f"p_{w:02d}_inc_all", f"p_{w:02d}_inc_ba3", f"p_{w:02d}_inc_bb1", f"p_{w:02d}_inc_bb2",
    ]

# ---- 유틸 ----
def read_stata_filtered(path: Path, cols: list[str], chunksize: int | None = None) -> pd.DataFrame:
    """존재하는 컬럼만 골라 읽는다(없는 컬럼은 무시)."""
    with pd.read_stata(path, iterator=True, convert_categoricals=False) as it:
        head = it.read(1)
        available = list(head.columns)
        labels = it.variable_labels()
    keep = [c for c in cols if c in available]
    missing = [c for c in cols if c not in available]
    if missing:
        print(f"  [{path.name}] 누락 컬럼(무시): {missing}")
    if chunksize:
        frames = []
        with pd.read_stata(path, columns=keep, chunksize=chunksize, convert_categoricals=False) as it2:
            for i, ch in enumerate(it2, 1):
                frames.append(ch)
                if i % 5 == 0:
                    print(f"    청크 {i} 누적 {sum(len(f) for f in frames):,} 행")
        df = pd.concat(frames, ignore_index=True)
    else:
        df = pd.read_stata(path, columns=keep, convert_categoricals=False)
    df.attrs["labels"] = {c: labels.get(c, "") for c in keep}
    df.attrs["missing"] = missing
    return df


def dump_labels(manifest_rows: list[tuple], src: str, df: pd.DataFrame):
    for c in df.columns:
        manifest_rows.append((src, c, df.attrs["labels"].get(c, "")))


def main():
    manifest_rows: list[tuple] = []

    # ---------- KOWEPS 가구 ----------
    print("[1/4] KOWEPS 가구 (long)")
    hh = read_stata_filtered(KOWEPS_H_PATH, KOWEPS_H_COLS)
    out = DEST / "koweps_household_extract_2006_2025.utf8.csv"
    hh.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"  → {out.name}: {len(hh):,} 행, {len(hh.columns)} 열")
    dump_labels(manifest_rows, "koweps_household", hh)

    # ---------- KOWEPS 가구원 (chunk) ----------
    print("[2/4] KOWEPS 가구원 (long, 1.4GB → 청크 읽기)")
    pp = read_stata_filtered(KOWEPS_HP_PATH, KOWEPS_HP_COLS, chunksize=100000)
    out = DEST / "koweps_person_extract_2006_2025.utf8.csv"
    pp.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"  → {out.name}: {len(pp):,} 행, {len(pp.columns)} 열")
    dump_labels(manifest_rows, "koweps_person", pp)

    # ---------- NaSTaB 가구 웨이브 통합 ----------
    print("[3/4] NaSTaB 가구 w14~w17 (EITC 중심)")
    frames = []
    for w in NASTAB_WAVES:
        p = RAW / "nastab" / "household" / f"NaSTaB{w:02d}H.dta"
        df = read_stata_filtered(p, nastab_h_cols(w))
        # 웨이브 인식용 컬럼 통일(rename 후 append)
        rename = {}
        for c in df.columns:
            for prefix, canon in [
                (f"hid{w:02d}b", "hid_before_split"),
                (f"hid{w:02d}", "hid"),
                (f"h{w:02d}cwt", "cwt_08panel"),
                (f"h{w:02d}mcwt", "cwt_21panel"),
                (f"h{w:02d}lwt", "lwt_08panel"),
                (f"hs{w:02d}b10", "sido_code"),
                (f"hs{w:02d}b12", "sigun_type"),
                (f"h{w:02d}inc_a", "hh_income_current"),
                (f"h{w:02d}inc_b", "hh_income_noncurrent"),
                (f"h{w:02d}inc", "hh_income_total"),
                (f"h{w:02d}ha002", "eitc_notice"),
                (f"h{w:02d}ha003", "eitc_apply_after_notice"),
                (f"h{w:02d}ha013", "eitc_apply_no_notice"),
                (f"h{w:02d}ha004", "eitc_received"),
                (f"h{w:02d}ha014", "eitc_denial_reason"),
                (f"h{w:02d}ha006", "eitc_amount_01"),
                (f"h{w:02d}ha016", "eitc_amount_02"),
                (f"h{w:02d}hb001", "ctc_received"),
                (f"h{w:02d}hb002", "ctc_amount"),
            ]:
                if c == prefix:
                    rename[c] = canon; break
        df = df.rename(columns=rename)
        df.insert(0, "wave", w)
        frames.append(df)
        dump_labels(manifest_rows, f"nastab_household_w{w}", df)
    nh = pd.concat(frames, ignore_index=True)
    out = DEST / "nastab_household_eitc_w14_w17.utf8.csv"
    nh.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"  → {out.name}: {len(nh):,} 행, {len(nh.columns)} 열")

    # ---------- NaSTaB 가구원 웨이브 통합 ----------
    print("[4/4] NaSTaB 가구원 w14~w17 (근로소득·EITC 배경)")
    frames = []
    for w in NASTAB_WAVES:
        p = RAW / "nastab" / "person" / f"NaSTaB{w:02d}P.dta"
        df = read_stata_filtered(p, nastab_p_cols(w))
        rename = {}
        for c in df.columns:
            for prefix, canon in [
                (f"pid{w:02d}", "pid"),
                (f"hid{w:02d}", "hid"),
                (f"pw{w:02d}gen", "gender"),
                (f"pw{w:02d}byr", "birth_year"),
                (f"pw{w:02d}mar", "marital_status"),
                (f"p_{w:02d}_inc_all", "person_income_total"),
                (f"p_{w:02d}_inc_ba3", "gov_cash_transfer"),
                (f"p_{w:02d}_inc_bb1", "labor_income"),
                (f"p_{w:02d}_inc_bb2", "business_income"),
            ]:
                if c == prefix:
                    rename[c] = canon; break
        df = df.rename(columns=rename)
        df.insert(0, "wave", w)
        frames.append(df)
        dump_labels(manifest_rows, f"nastab_person_w{w}", df)
    np_df = pd.concat(frames, ignore_index=True)
    out = DEST / "nastab_person_income_w14_w17.utf8.csv"
    np_df.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"  → {out.name}: {len(np_df):,} 행, {len(np_df.columns)} 열")

    # ---------- 변수 매니페스트 저장 ----------
    mp = META / "extract_variable_manifest.csv"
    with open(mp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source", "variable", "label"])
        w.writerows(manifest_rows)
    print(f"  → {mp.name}: {len(manifest_rows)} 변수")

    print("\n완료. 라벨 대조가 필요한 변수(예: 국민기초생활보장급여 신청/수급, 근로장려금 신청/수급)는 KOWEPS·NaSTaB 유저가이드로 최종 확인 요망.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
