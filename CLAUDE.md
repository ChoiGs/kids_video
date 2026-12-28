# kids_numbers

0부터 10까지 한 편에 숫자 하나씩, 11편으로 된 영유아(3~5세) 숫자 공부 영상 시리즈를 만들어 새 YouTube 채널에 아동용으로 올린다. Claude Code와 대화하며 대본을 써서 Notion에 올리고, 운영자가 승인한 편만 음성·그림·효과음으로 영상을 렌더링한다. YouTube에는 운영자가 손으로 올린다.

## 문서

- 요구사항: @docs/SPEC.md
- 진행 상황: @docs/TODO.md
- 원본 기획안: `기획안.md` (2026-12-21에 SPEC과 TODO로 옮겼다)

## 기술 스택

2026-12-21에 정했다. 선택 이유는 docs/SPEC.md "6. 기술 스택"에 있다.

- 언어·실행: Python 3.14 (uv로 관리). 예약 실행 없이 Claude Code 대화에서 실행한다
- 대본과 상태: Notion DB `영유아 숫자 시리즈`. Claude가 Notion 커넥터로 읽고 쓰며, 영상 코드는 Notion에 접속하지 않는다
- 음성·효과음·음악: ElevenLabs (뉴스와 같은 계정의 크레딧, 이 프로젝트용 API 키)
- 그림: OpenAI 이미지 API `gpt-image-2.6-sunburst` (배경이 투명한 PNG)
- 영상: 로컬 FFmpeg, 자막은 ASS
- 업로드: 운영자가 YouTube 스튜디오에서 손으로

## 명령어

- 준비: `brew install uv ffmpeg-full font-pretendard` (이 Mac에는 모두 설치돼 있다. 일반 `ffmpeg` 패키지에는 ASS 자막에 필요한 libass가 없다)
- 자막 폰트: Pretendard. FFmpeg에 `ass=자막.ass:fontsdir=$HOME/Library/Fonts`처럼 폰트 폴더를 꼭 지정한다 (지정하지 않으면 폰트를 못 찾고 오류 없이 다른 글꼴로 바뀐다)
- 설치: `uv sync`
- 키: `.env`에 넣는다 (만드는 방법은 `.env.example`)
- ElevenLabs MCP (대화로 목소리·효과음·음악 시험): 이 폴더에 등록돼 있다. 다시 등록하려면 `claude mcp add --transport http elevenlabs https://api.elevenlabs.io/v1/mcp`
- 테스트: `uv run pytest`
- 포맷·린트: `uv run ruff format`, `uv run ruff check`
- 그림: `uv run kids-numbers image <이름> "<그릴 것(영어)>"`. 사물·캐릭터는 배경 투명 1024×1024 한 장이고, `--background`를 붙이면 배경 16:9(2048×1152) 한 장이다. `--base assets/characters/puppy.png`를 붙이면 그 그림에 설명한 옷이나 소품만 더한다. `--model`, `--quality low|medium|high`(기본 medium). `output/images/`에 저장하고 장당 비용을 보여 준다. 운영자가 견본 페이지에서 고른 그림만 `assets/objects/`, `assets/characters/`, `assets/backgrounds/`로 복사한다
- 대본 검사: `uv run kids-numbers check output/scripts/<숫자>.json`. SPEC "4.3"의 규칙과, 대본에 쓴 그림·소리와 늘 쓰는 효과음(`pop`, `sparkle`)·배경 음악이 `assets/`에 있는지 본다. 어긋난 점을 한 줄씩 보여 주고 실패(종료 코드 1)로 끝난다
- 음성: `uv run kids-numbers speech output/scripts/<숫자>.json`. 대본을 먼저 검사하고, 장면마다 나레이션 음성(mp3)과 글자별 시각을 `output/voice/<숫자>/`에 저장한다. 나레이션이 그대로인 장면은 받아 둔 음성을 다시 쓴다. 목소리를 바꾸면 그 폴더를 지우고 만든다
- 영상: `uv run kids-numbers video output/scripts/<숫자>.json`. 대본 검사와 음성(받아 둔 것은 다시 쓴다)을 거쳐 가로 16:9 영상 `output/videos/<숫자>-16x9.mp4`를 만든다(이 Mac에서 1편에 약 30초). 2분을 넘으면 만들지 않는다. 사물 배치를 보는 정지 화면 한 장은 `video.still("16x9", 개수, 자막, PNG 경로)`로 만든다
- 실행 명령은 만들 때마다 여기에 적는다

## 작업 방식

- docs/TODO.md의 순서대로 한 단계씩 진행한다.
- 한 단계를 마치면 docs/TODO.md에서 해당 항목을 `[x]`로 바꾼다.
- 요구사항이 모호하거나 docs/SPEC.md와 다르게 해야 하면 진행하기 전에 먼저 묻는다.
- 요구사항이 바뀌면 docs/SPEC.md도 함께 고치고, 정한 내용은 "10. 결정 기록"에 남긴다.
- 그림, 소리, 영상 견본은 파일 경로만 알려 주지 말고 본인만 볼 수 있는 페이지로 보여 준다. 운영자는 밖에서 다른 컴퓨터나 휴대폰으로 작업할 때가 많아 이 Mac의 파일을 열 수 없다.
- 답변과 문서는 한국어로 쓴다.

## 주의 사항

- 뉴스 DB `경제_부동산_쇼츠_파이프라인`은 건드리지 않는다. 그 DB의 항목이 `제작승인`이 되면 20분 안에 YouTube와 Instagram에 공개로 올라간다. Notion 커넥터는 어느 폴더에서나 그 DB를 볼 수 있으므로, 이 프로젝트의 Notion 작업은 DB `영유아 숫자 시리즈`와 벤치마킹 페이지에서만 한다.
- `social_links` 폴더(`/Users/choigwangseon/workspace/gsworkspace/social_links`)의 파일은 읽기만 하고 고치지 않는다. 필요한 코드는 복사해 온다. 그 폴더의 명령은 실행하지 않고, `.env`의 키도 가져오지 않는다.
- 운영자가 `승인`하지 않은 편은 영상을 만들지 않는다. 렌더링 직전에 Notion에서 `상태`를 확인하고 `대본_JSON`을 다시 읽는다.
- YouTube에는 운영자가 손으로 올린다. Claude는 올리지 않는다.
- 대사의 숫자는 한글로 쓴다. 셀 때는 "하나. 둘. 세 개"처럼 마침표로 나누고(쉼표로 이으면 너무 빨리 읽는다), 숫자 이름은 "숫자 삼"으로 쓴다. 화면에는 숫자를 크게 보여 준다.
- 인기 영상은 구조·호흡·반복 패턴만 참고한다. 캐릭터, 대사, 그림, 음원은 새로 만들고, 기존 영상의 문장과 고유 명사를 옮기거나 유명 캐릭터를 흉내 내지 않는다.
- 사용료가 드는 실행(ElevenLabs, OpenAI 그림)은 가장 작은 단위로 시험하고 비용을 보고한다. 큰 실행은 먼저 묻는다. ElevenLabs 크레딧은 뉴스와 함께 써서 바닥나면 뉴스 자동 발행도 멈추므로, 큰 실행 전에 남은 크레딧을 확인한다.
- API 키 같은 비밀 값은 `.env`에 두고 커밋하지 않는다.
- 저장소는 GitHub 공개 저장소 `ChoiGs/kids_video`다(https://github.com/ChoiGs/kids_video , `origin`의 `main`). 올린 파일은 누구나 보고 내려받으므로, 커밋하기 전에 비밀 값과 개인 정보가 들어가지 않았는지 본다. `assets/`의 효과음·음악까지 공개되면 약관에 어긋날 수 있다는 것을 운영자가 알고 공개로 정했다(2026-12-24, SPEC "10. 결정 기록").

## 코딩 규칙

- 의존성은 uv로 관리한다(`uv add`, 개발용은 `uv add --dev`). `pip`로 직접 설치하지 않는다.
- 코드는 `src/kids_numbers/` 아래에 둔다. 새 명령은 `cli.py`에 하위 명령으로 추가한다.
- 설정과 비밀 값은 `config.py`의 `Settings`로 읽는다. 환경 변수를 추가하면 `.env.example`에도 적는다.
- 영상의 재료인 그림, 효과음, 음악은 `assets/`에 두고 커밋한다. 대본 사본, 음성, 영상 같은 생성물은 `output/`에 두고 커밋하지 않는다.
- 작업을 마치기 전에 `uv run ruff format`, `uv run ruff check`, `uv run pytest`를 통과시킨다.
- 타입 힌트를 붙이고, 주석과 docstring은 한국어로 쓴다.
