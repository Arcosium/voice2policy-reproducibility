# Voice2Policy — 정책금융 재정의 사각지대 진단 (재현성 패키지)

**[2026] 대학(원)생 재정데이터 분석 경진대회** 출품작 「정책금융 재정의 사각지대 진단 — 집행률을 넘어 도달률로」의 **분석 코드·집계 산출물 재현성 패키지**입니다. 팀 Voice2Policy.

> 이 저장소는 **재현성 검증**을 위한 것입니다. 원자료(마이크로데이터)는 제공기관 이용약관상 재배포가 금지되어 **포함하지 않으며**, 아래 안내대로 각자 신청·다운로드해야 합니다. 스크립트를 받아 동일 절차로 실행하면 `outputs/`의 집계 산출물이 재현됩니다.

## 구성

```
scripts/   분석 스크립트 (Python) — 모듈 A(재정 집행/레버리지)·B(자격 시뮬레이션·미수급 로짓·EITC)·C(공간·모형기반 CGI)·D(ITS)·E(몬테카를로)
outputs/   집계 산출물 CSV (원자료 아님) — 09~25 번호 체계
charts/    최종 보고서 그림 (PNG)
docs/      데이터 안내
```

## 데이터 출처와 획득 방법

### 공개 데이터 (스크립트가 API/다운로드로 자동 수집 — 키만 발급받으면 재현 가능)
| 출처 | 내용 | 획득 |
|---|---|---|
| 열린재정 OpenAPI | 세부사업 예산·집행 패널 | openfiscaldata.go.kr (무료 인증키) |
| 공공데이터포털 | 서금원 실적·미소금융·복지목록 | data.go.kr (`DATA_GO_KR_SERVICE_KEY`) |
| KOSIS | 인구·자산부채·자영업 등 | kosis.kr (`KOSIS_API_KEY`) |
| 전국은행연합회 | 은행 사회공헌 보고서(햇살론15 건수) | 보고서 PDF |
| 알리오 / 복권위원회 | 서금원 재무·복권기금 집행 | 수동 조회 |

> API 키는 모두 **환경변수**로 주입됩니다(코드에 하드코딩 없음). `.env` 예시는 각 `download_*.py` 상단 주석 참조.

### 신청이 필요한 마이크로데이터 (⚠️ 본 저장소 미포함 — 재배포 금지)
| 데이터 | 용도 | 신청처 |
|---|---|---|
| 한국복지패널(KOWEPS) | 미수급 결정요인 로짓·XGBoost (모듈 B) | koweps.re.kr — 회원가입 후 이용신청 |
| 가계금융복지조사(SFLC) 공공용 | 상품별 자격 가구 추정 (모듈 B) | mdis.kostat.go.kr — 이용신청 |
| 재정패널(NaSTaB) | EITC 신청주의 퍼널 (모듈 B) | 조세재정연구원 panel.kipf.re.kr — 이용신청 |

각 원자료는 신청·승인 후 내려받아 `data/finance_contest/2_수정데이터/`에 두면 스크립트가 참조합니다(경로는 각 `run_module_*.py` 상단 참조).

## 재현 절차
```bash
pip install -r requirements.txt          # pandas, numpy, statsmodels, scikit-learn, xgboost, shap, python-docx, matplotlib
# 1) 공개 데이터 수집 (API 키 환경변수 설정 후)
python scripts/download_public_data.py
python scripts/download_kosis_data.py
python scripts/download_openfiscal_execution.py
# 2) 마이크로데이터 추출 (신청·다운로드 후)
python scripts/extract_koweps_nastab.py
# 3) 모듈별 분석
python scripts/run_contest_analysis.py           # 모듈 A·C·E 통합
python scripts/run_module_b_takeup.py            # 모듈 B (자격·로짓·EITC)
python scripts/run_module_b_variance_decomp.py   # 분산분해 + 몬테카를로 민감도
python scripts/simulate_poyong_signal.py         # 포용이 신호 시뮬레이션
python scripts/simulate_poyong_bias.py           # 자기선택 편향 + MRP 보정
```
난수를 쓰는 모든 단계(몬테카를로·순열검정·교차검증)는 seed가 고정되어 동일 결과가 재현됩니다.

## 라이선스·인용
분석 코드는 재현성 검증 목적으로 공개합니다. 마이크로데이터는 각 제공기관 약관을 따르며 본 저장소에 포함되지 않습니다. 인용 시 팀 Voice2Policy 및 본 대회 출품작을 밝혀 주십시오.
