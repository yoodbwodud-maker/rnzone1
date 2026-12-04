# RN Zone — 휴대폰만으로 알림 받기 (PC 불필요, 무료)

GitHub 서버가 장중 5분마다 대신 실행해서 ntfy로 폰에 푸시합니다.

## 설정 (폰에서 10분, 한 번만)

1. 폰에 **ntfy** 앱 설치 → 구독(+) → 주제 이름을 아무거나 길게 정함 (예: `rnzone-kim-8f3k2a`)
2. github.com 가입 (무료) → 우상단 **+ → New repository** → 이름 `rnzone`, **Private** 선택 → Create
3. **Add file → Upload files** → 이 폴더의 파일 전부 업로드 (`.github` 폴더 포함) → Commit
   - 폰 브라우저에서 폴더 업로드가 안 되면: 파일 4개를 각각 **Add file → Create new file** 로 만들고 내용 붙여넣기.
     `.github/workflows/rnzone.yml` 은 파일명 칸에 경로 그대로 입력하면 폴더가 생김
4. `config.json` 열기 → 연필(편집) → `ntfy_topic` 을 1번의 주제 이름으로 바꾸고 Commit
5. 저장소 **Settings → Actions → General → Workflow permissions → "Read and write permissions"** 체크 → Save
6. **Actions 탭 → RN Zone → Run workflow → test_push 체크 → Run** → 폰에 테스트 알림 오면 완료

이후 장중 자동 실행. 아무것도 켜둘 필요 없음.

## 범위 바꾸기
폰에서 `config.json` 편집 → Commit. 다음 실행부터 반영.
- arm_lo / arm_hi : 위 RN선 아래쪽/위쪽 %
- fire_lo / fire_hi : 아래 RN선 아래쪽/위쪽 % (알림)
- top_n : 시장별 시총 상위 종목수
- extra_codes : 추가 종목코드 예 ["005930","000660"]

## 알림 기록
`state.json` 의 `alerts` 에 쌓임. Actions 탭에서 매 실행 로그도 확인 가능.

## 한계
- GitHub 스케줄은 5분 간격이 최소이고 혼잡 시 몇 분 늦을 수 있음 → "틱 단위 실시간"은 아님
- 무료 한도: Private 저장소 월 2,000분. 실행당 약 1분 × 하루 80회 × 21일 ≈ 1,700분. 
  넉넉하지 않으니 초과가 걱정되면 저장소를 **Public** 으로 만들면 무제한 (설정값이 공개됨, 계좌정보 등은 없음)
