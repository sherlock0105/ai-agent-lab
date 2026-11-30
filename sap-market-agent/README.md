# SAP 개발자 채용시장 브리핑 비서

기존 `job-list-agent`의 공고 알림, `job-hunter-agent`의 채용 분석 실습을 확장한 **Codex + Firecrawl + Python** 프로젝트입니다. 국내 SAP 개발 공고를 확인하고, 어떤 기술과 업무 경험을 쌓을지 판단할 자료를 날짜별로 축적합니다.

## 역할

| 담당 | 하는 일 |
|---|---|
| Codex 예약 작업 | 한국 시간 월~금 오전 9시에 이 대화에서 작업 실행 |
| Firecrawl 연결 도구 | 검색과 공고 본문 확인, 접수 상태·요건 추출 |
| Codex | 필수/우대 구분, 근거 확인, 표본을 바탕으로 한국어 해석 |
| Python `main.py` | URL 중복 제거, 마감일 검증, 기술·모듈 빈도, 이전 기록 비교, JSON/Markdown 저장 |
| GitHub | `sap-market-agent/reports/YYYY-MM-DD.json`과 `.md` 이력 보관 |

독립 실행형 CrewAI 프로그램은 아닙니다. Python만 실행하면 새 공고를 수집하거나 AI 분석을 호출하지 않습니다. 현재 연결된 Codex/Firecrawl이 조사하고 Python에 JSON을 전달합니다. ChatGPT 계정 연결을 Python의 OpenAI API 키로 전용하지 않습니다.

Python 3.12 이상, 표준 라이브러리만 사용합니다. 별도 Python 패키지, OpenAI API 키, Firecrawl API 키가 필요하지 않습니다. Codex 사용량과 연결된 Firecrawl의 크레딧은 사용합니다. 유료 플랜·자동 충전·외부 유료 제공자는 사용하지 않고 Firecrawl 잔여 한도를 확인합니다.

## 기록과 보고서

- `reports/`: 공개 공고를 요약한 날짜별 기록. 첫 실제 수집 결과도 포함합니다.
- 같은 날짜를 다시 실행해 내용이 바뀌면 `reports/revisions/`에 이전 JSON을 보존합니다.
- 진행 공고만 필수/우대 기술과 모듈별로 집계합니다. 서로 다른 고용형태와 공고의 상세 경력을 함께 표시합니다.
- 처음 관측한 공고를 '신규 등록'으로 표현하지 않습니다. 재관측하지 못한 공고를 마감으로 추정하지 않습니다.
- 검색 순위·수집 한도·접근 제한 때문에 표본이 달라질 수 있습니다. 수집 건수 변화를 전체 시장의 증감으로 해석하지 않습니다.
- 공고 원문의 추천 공고·회사 소개에 있는 기술을 해당 포지션의 필수 조건으로 집계하지 않습니다.
- 원문 전체 복제, 담당자 연락처, 이력서, 개인 적합도 평가, 비밀키는 저장하지 않습니다. 공개 저장소에는 공개 시장 자료와 일반 학습 방향만 남깁니다.

## 수동 실행

Codex가 [RUNBOOK.md](RUNBOOK.md)에 따라 확인한 결과를 `work/snapshot.json`에 작성한 뒤 실행합니다. 예시 구조는 실제 날짜별 JSON의 `jobs` 필드를 참고하세요. 합성 테스트 공고는 `test_main.py`에만 있습니다.

```powershell
python main.py --input work/snapshot.json
python -m unittest -v
```

입력은 `checked_at`(시간대 포함 ISO 날짜/시간), `coverage`(`complete`, `partial`, `failed`), `collection_notes`, `analysis`, `jobs`입니다. 각 공고에는 `url`, `employer`, `title`, `status`(`open`, `closed`, `unverified`), `evidence`, `deadline`(ISO 날짜 또는 null), `required_skills`, `preferred_skills`, `modules`, `experience`, `employment_type`, `location`, `salary`, `notes`를 넣습니다. 알려지지 않은 배열은 `[]`, 날짜는 null, 나머지는 `미공개`로 둡니다. 공고별 기술과 모듈 배열은 실제 포지션 요건에 한정합니다.

`--archive-dir`로 별도 결과 폴더를 지정할 수 있습니다. stdin을 사용할 때는 `--input -`를 전달합니다. 네트워크 호출이나 Discord 전송을 하지 않으므로 기존 프로젝트의 알림 설정에 영향을 주지 않습니다.

## 예약 실행과 비용

Codex의 이 대화에 연결된 예약 작업으로 실행합니다. 로컬 예약은 이 PC와 Codex 실행 환경이 사용 가능해야 하므로 항상 켜진 서버처럼 실행을 보장하지 않습니다. 컴퓨터가 꺼져 있어도 실행하는 GitHub Actions 방식은 별도 인증·실행 환경을 설계해야 하며 이번에는 추가하지 않습니다.

회당 검색 최대 3회(각 5개 이하), 본문 최대 8회, 총 사용량 상한 20 Firecrawl credits를 운영 규칙으로 둡니다. 잔여 크레딧이 20 미만이거나 요금/비용이 불명확하면 조회를 멈추고 사유를 보고합니다. 이 상한은 계정의 결제 차단 장치가 아니라 비서의 실행 규칙입니다. 실제 사용량은 응답을 확인합니다. 추가 크레딧 구매나 자동 충전을 설정하지 않습니다.

예약은 업무일(Mon~Fri) 기준이며 한국 공휴일을 자동 제외하지 않습니다. 결과는 Codex 브리핑과 GitHub 기록으로 남깁니다. Discord·메일 발송은 이번 범위에 포함하지 않습니다.

## 검증

중복 URL, 기술 중복 집계, 지난 마감일, 누락과 마감의 구별, 수집 실패, 접수 상태 근거 누락, 한국 날짜 변환, 동일 날짜 재실행, URL 인증정보 거부를 테스트합니다. 실제 첫 수집은 공고별 본문을 다시 가져와 접수기간을 확인했습니다. 장기간의 예약 실행 안정성은 이후 실제 실행 이력으로 확인해야 합니다.
