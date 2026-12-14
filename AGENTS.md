# 떡상레이더 작업 안내

## 현재 제품과 범위

공개용 스냅샷에서는 운영 자격 증명·데이터·원격 배포 설정을 보관하지 않는다.

사용자 전용 비공개 쇼츠 리서치 도구다. `RADAR_MODE=private`에서 정책 정비 전 화면과 자체 점수·소재 유사도·대본·기존 수집을 제공한다. 2026-11-15 사용자의 명시적 재개 요청이 이전 공식 전용 제한을 대체한다.

- 기존 세로형9:16 카드·사이드바·메뉴·필터·사용자 저장 흐름을 보존한다. 정책 변경을 이유로 전면 재디자인하지 않는다.
- 기본 모드(환경변수 미설정)는 `official`. 개인용 경로는 명시적 설정으로만 활성화한다.
- private HTTP: `server/server.py`의 기존 분석 API, `private-index.html`, `app.js`, `style.css`.
- 수집: `deploy/cycle.sh`20분마다, 발행 `deploy/publish.sh`매시. private는 `collector/radar.py`, official은 `collector/official.py`.
- Instagram/TikTok은 기존 Apify Free 소량 표본만 제공. 새로운 유료·자동 수집 승인이 아니다.
- 키워드 추적(private 전용): 화면에서 고른 키워드를 `focus.db`(serve.db 옆, 최대 30개)에 두고 `collector/focus_seeds.py`가 한 바퀴마다 씨앗(`fsearch`·`fhashtag`)으로 맞춘다. 추적 씨앗은 찾기 차례에서 먼저 돌 뿐 요청 수·API 몫은 늘리지 않는다. 추천 키워드·업로드 패턴은 수집 표본을 센 값이며 전체 유튜브 순위·인과로 표현하지 않는다.
- 자체 점수·유사도는 수집된 표본의 참고 순위다. 영상 장면 분석·국내 최초·전체 플랫폼 순위로 표현하지 않는다.

## 데이터와 비밀

- 수집 `radar.db`, 원자 발행 `serve.db`, 독립 `overseas.db`, `social.db`를 사용한다.
- `focus.db`(사용자가 고른 추적 키워드) 삭제·덮어쓰기 금지. 쓰기 요청은 화면 머리글 `X-Radar-Focus`와 같은 출처 확인을 거친다.
- `notes.db` 삭제·덮어쓰기 금지. 사용자 ID·메모·시각 보존. 영상·대본은 조회 시 결합하고 메모DB와 분리한다.
- `deploy/local.env`는 gitignore·권한600. 키·토큰·서버 계정을 로그·보고서에 출력하지 않는다.
- 참고함은 `X-Radar-Notes-Token` 헤더를 사용한다. `Authorization`을 덮으면 사이트 Basic 인증과 충돌한다.
- 브라우저 검증 인증은 권한600 `RADAR_BROWSER_AUTH_FILE` JSON 경로를 사용한다.

## 할당량

- 모든 공식API 요청은 동일한 `RADAR_OFFICIAL_QUOTA_DB`를 사용한다. 전환할 때 기존 ledger를 유지하고 초기화하지 않는다.
- Pacific 일자8000단위·검색48회 상한. 요청 전 예약, 실패 요청도 소모. 추가 키·프로젝트로 우회 금지.
- 기존 수집기의 `api_used`는 보조 기록이며 공용 ledger가 우선이다. 초기 seed는 이미 쓴 당일 사용량 이상으로 보수적으로 설정한다.
- 수집 성공과 공급자 허용 여부는 별개이며, 개인용 비공개 운영이 API·플랫폼 조건 면제를 뜻하지 않는다.

## 검증

2. `python3 -m pytest -q tests`.
3. private 실제자료: `tests/verify_refresh.cjs`, `tests/verify_materials.cjs`, `tests/verify_private.cjs`. 키워드 추적·업로드 패턴·CSV·필터 접기는 `tests/verify_focus.cjs`(키워드를 넣고 빼므로 `RADAR_FOCUS_DB`를 따로 둔 미리보기 서버에만 돌린다). official 회귀는 `test_policy_server.py`에 남긴다.
