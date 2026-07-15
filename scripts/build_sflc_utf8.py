#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SFLC(가계금융복지조사) 마이크로데이터 정제.

입력: 1_원본데이터/microdata/sflc/{household_master, member}/YYYY_*.csv (CP949)
출력:
  2_수정데이터/sflc_household_master_2017_2025.utf8.csv (연도 통합 union)
  2_수정데이터/sflc_member_2017_2025.utf8.csv
  3_메타데이터/microdata/sflc_household_master_dictionary.csv (연도별 presence)
  3_메타데이터/microdata/sflc_member_dictionary.csv
  3_메타데이터/microdata/microdata_inventory.csv (append SFLC 항목)

가구-가구원 결합 키: MD제공용_가구고유번호 (member 파일에 있는 MD제공용_가구원고유번호는 개인 식별)
"""
import csv
import os
import re
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
RAW = BASE / "1_원본데이터" / "microdata" / "sflc"
DEST_CLEAN = BASE / "2_수정데이터"
DEST_META = BASE / "3_메타데이터" / "microdata"
DEST_CLEAN.mkdir(parents=True, exist_ok=True)
DEST_META.mkdir(parents=True, exist_ok=True)

SRC_ENC = "cp949"
DST_ENC = "utf-8-sig"

GROUPS = {
    "household_master": {
        "src_dir": RAW / "household_master",
        "clean_csv": DEST_CLEAN / "sflc_household_master_2017_2025.utf8.csv",
        "dict_csv": DEST_META / "sflc_household_master_dictionary.csv",
    },
    "member": {
        "src_dir": RAW / "member",
        "clean_csv": DEST_CLEAN / "sflc_member_2017_2025.utf8.csv",
        "dict_csv": DEST_META / "sflc_member_dictionary.csv",
    },
}


def year_of(fn: str) -> str:
    m = re.match(r"(\d{4})_", fn)
    return m.group(1) if m else "unknown"


def build_group(name: str, src_dir: Path, clean_csv: Path, dict_csv: Path):
    files = sorted(p for p in src_dir.iterdir() if p.suffix.lower() == ".csv")
    # 1) 헤더 수집
    per_year_header: dict[str, list[str]] = {}
    for p in files:
        y = year_of(p.name)
        with open(p, "r", encoding=SRC_ENC, newline="") as f:
            per_year_header[y] = next(csv.reader(f))
    years_sorted = sorted(per_year_header)
    # 2) union (첫 등장 순서 보존)
    union_cols: list[str] = []
    seen: set[str] = set()
    for y in years_sorted:
        for c in per_year_header[y]:
            if c not in seen:
                seen.add(c); union_cols.append(c)

    # 3) union CSV 작성
    n_rows = 0
    with open(clean_csv, "w", encoding=DST_ENC, newline="") as fo:
        w = csv.writer(fo)
        w.writerow(union_cols)
        for p in files:
            y = year_of(p.name)
            header = per_year_header[y]
            idx = {c: i for i, c in enumerate(header)}
            with open(p, "r", encoding=SRC_ENC, newline="") as fi:
                r = csv.reader(fi)
                next(r)  # skip header
                for row in r:
                    if len(row) < len(header):
                        row = row + [""] * (len(header) - len(row))
                    out = [row[idx[c]] if c in idx else "" for c in union_cols]
                    w.writerow(out)
                    n_rows += 1
    print(f"[{name}] wrote {clean_csv.name}: {n_rows} rows, {len(union_cols)} cols")

    # 4) 변수 사전 (연도별 presence)
    with open(dict_csv, "w", encoding=DST_ENC, newline="") as fo:
        w = csv.writer(fo)
        w.writerow(["변수명", "첫등장연도", "마지막연도"] + [f"y{y}" for y in years_sorted])
        for c in union_cols:
            years_with = [y for y in years_sorted if c in per_year_header[y]]
            first = years_with[0] if years_with else ""
            last = years_with[-1] if years_with else ""
            row = [c, first, last] + ["1" if c in per_year_header[y] else "0" for y in years_sorted]
            w.writerow(row)
    print(f"[{name}] wrote {dict_csv.name}: {len(union_cols)} vars, years {years_sorted[0]}~{years_sorted[-1]}")
    return {"rows": n_rows, "union_cols": len(union_cols), "years": years_sorted, "size_mb": round(clean_csv.stat().st_size / 1024 / 1024, 1)}


def append_inventory(stats: dict):
    inv = DEST_META / "microdata_inventory.csv"
    lines = inv.read_text(encoding="utf-8-sig").splitlines() if inv.exists() else ["파일,그룹,변수수,용량_MB"]
    existing = {ln.split(",")[0] for ln in lines[1:]}
    for grp, s in stats.items():
        rel_dir = f"sflc/{grp}"
        # 각 원본 파일도 인벤토리에 반영
        for p in sorted((RAW / grp).iterdir()):
            key = f"sflc/{grp}/{p.name}".replace(",", "_")
            if key in existing:
                continue
            with open(p, "r", encoding=SRC_ENC, newline="") as f:
                cols = next(csv.reader(f))
            size_mb = round(p.stat().st_size / 1024 / 1024, 1)
            lines.append(f'{key},sflc_{grp},{len(cols)},{size_mb}')
    inv.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    print(f"appended inventory rows to {inv.name}")


def main():
    stats = {}
    for name, cfg in GROUPS.items():
        stats[name] = build_group(name, cfg["src_dir"], cfg["clean_csv"], cfg["dict_csv"])
    append_inventory(stats)
    # 요약
    print("=== SFLC 요약 ===")
    for name, s in stats.items():
        print(f'  {name}: {s["rows"]} rows / {s["union_cols"]} cols / {s["size_mb"]}MB / {s["years"][0]}~{s["years"][-1]}')


if __name__ == "__main__":
    main()
