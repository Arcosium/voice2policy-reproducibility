#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""마이크로데이터(KOWEPS·NaSTaB) 변수 사전·인벤토리 생성.
헤더만 읽어(전체 로드 없이) 변수명·라벨·형과 파일 인벤토리를 3_메타데이터/microdata에 쓴다.
"""
import csv, os, glob
from pathlib import Path
import pandas as pd

BASE = Path(__file__).resolve().parents[1]
RAW = BASE / "1_원본데이터" / "microdata"
OUT = BASE / "3_메타데이터" / "microdata"
OUT.mkdir(parents=True, exist_ok=True)

def header(path):
    with pd.read_stata(path, iterator=True, convert_categoricals=False) as r:
        head = r.read(1)
        labels = r.variable_labels()
    return list(head.columns), {c: str(t) for c, t in head.dtypes.items()}, labels

def write_dict(path, name):
    cols, dtypes, labels = header(path)
    fp = OUT / f"{name}_dictionary.csv"
    with open(fp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(["변수명", "라벨", "형"])
        for c in cols:
            w.writerow([c, labels.get(c, ""), dtypes.get(c, "")])
    return len(cols), fp.name

# 대표 파일 전체 변수 사전
reps = [
    (RAW/"koweps/koweps_h01_20_long_260331.dta", "koweps_household"),
    (RAW/"koweps/koweps_hp01_20_long_260331.dta", "koweps_person"),
    (RAW/"nastab/household/NaSTaB17H.dta", "nastab_household_w17"),
    (RAW/"nastab/person/NaSTaB17P.dta", "nastab_person_w17"),
]
print("=== 대표 파일 변수 사전 ===")
for p, n in reps:
    nv, fn = write_dict(p, n)
    print(f"  {fn}: {nv}개 변수")

# 전체 인벤토리 (파일별 변수수·용량)
print("=== 인벤토리 ===")
inv = []
for p in sorted(glob.glob(str(RAW/"**/*.dta"), recursive=True)):
    rel = os.path.relpath(p, RAW)
    size_mb = round(os.path.getsize(p)/1024/1024, 1)
    cols, _, _ = header(p)
    grp = rel.split(os.sep)[0] if os.sep in rel else "-"
    inv.append([rel.replace(os.sep, "/"), grp, len(cols), size_mb])
with open(OUT/"microdata_inventory.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f); w.writerow(["파일", "그룹", "변수수", "용량_MB"])
    w.writerows(inv)
print(f"  총 {len(inv)}개 파일, 합계 {round(sum(r[3] for r in inv)/1024,2)} GB")
print("saved to", OUT)
