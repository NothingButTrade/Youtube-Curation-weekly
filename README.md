# YouTube Monitoring Personal Agent (GCP Edition)

유튜브 주요 채널의 신규 영상을 매시간 자동 감지하여, **Gemini API**로 본문 요약(500자 이내: Executive Summary + 개조식 주요 주제 + 추천 시청 구간)을 생성하고 **텔레그램**으로 발송하는 오케스트레이터 기반 Personal Agent 프로젝트입니다.

## 아키텍처 (Google Cloud)

- **Cloud Scheduler**: 매시간 정각(`0 * * * *`, `Asia/Seoul`) Cloud Run Job 트리거
- **Cloud Run Job**: 컨테이너화된 `orchestrator.py` 실행 (서버리스, 유휴 비용 0원)
- **Cloud Storage (GCS)**: 처리된 영상 ID 상태(`state/processed_videos.json`) 영구 저장
- **Secret Manager**: `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN` 안전 보관
- **Domain Agent YAML (`agents/economy.yaml`)**: 1호 에이전트(`경제 유튜브 요약`) 설정. 새 주제 에이전트는 YAML 파일만 추가하면 확장 가능.

## 1호 에이전트 모니터링 대상 (`agents/economy.yaml`)

1. **Yardeni Research** (`@YardeniResearch`)
2. **Aswath Damodaran** (`@AswathDamodaranonValuation`)
3. **Oaktree Capital** (`@oaktreecapital`)
4. **Goldman Sachs** (`@GoldmanSachs`)
5. **삼성증권 Tech Talk** (`@samsungsecurities` — 제목에 `Tech Talk` 또는 `테크톡`이 포함된 영상만 필터링)

## 로컬 실행 및 테스트

```powershell
# 1. 가상환경 생성 및 패키지 설치
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 2. .env 파일에 GEMINI_API_KEY 입력 후 텔레그램 연동 테스트
.\.venv\Scripts\python main.py --test-telegram

# 3. 최신 영상 1개만 Dry-Run 요약 테스트 (텔레그램 발송 X, 콘솔 출력)
.\.venv\Scripts\python main.py --agent economy --dry-run --max-videos 1 --lookback-hours 0

# 4. 초기 시딩 (기존 영상을 모두 '처리 완료'로 기록하여 첫 실행 시 폭탄 발송 방지)
.\.venv\Scripts\python main.py --agent economy --seed-only
```

## Google Cloud 원클릭 배포

```powershell
# GCP 로그인 (최초 1회)
gcloud auth login

# Cloud Run Job + Cloud Scheduler + GCS + Secret Manager 일괄 배포
.\deploy_gcp.ps1 -ProjectId "<YOUR_GCP_PROJECT_ID>" -Region "asia-northeast3" -GeminiApiKey "<YOUR_GEMINI_API_KEY>"
```

## 향후 새 에이전트 추가 방법

`agents/` 폴더에 `tech.yaml`, `ai.yaml` 등 새 YAML 파일을 추가하고 `channel_id`(또는 `@handle`)와 `persona`만 작성하면, 코드 수정 없이 오케스트레이터가 자동으로 함께 실행합니다.
