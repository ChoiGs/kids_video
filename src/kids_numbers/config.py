"""설정. 환경 변수와 프로젝트 루트의 `.env` 파일에서 읽는다."""

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# 다른 폴더에서 실행해도 같은 .env를 읽도록, 이 파일 위치로 프로젝트 루트를 찾는다.
# (src/kids_numbers/config.py → 두 단계 위가 프로젝트 루트)
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 그림 후보, 음성, 영상 같은 생성물을 저장하는 폴더. 커밋하지 않는다.
OUTPUT_DIR = PROJECT_ROOT / "output"

# 영상의 재료(그림, 효과음, 음악). 운영자가 고른 것만 두고 커밋한다.
ASSETS_DIR = PROJECT_ROOT / "assets"


class Settings(BaseSettings):
    """환경 변수 이름은 필드 이름을 대문자로 쓴 것이다 (예: OPENAI_API_KEY)."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        # .env.example을 복사한 뒤 `OPENAI_API_KEY=`처럼 비워 둔 값은 없는 것으로 본다.
        env_ignore_empty=True,
        extra="ignore",
    )

    openai_api_key: SecretStr | None = Field(
        default=None, description="OpenAI API 키 (사물·캐릭터·배경 그림)"
    )
    elevenlabs_api_key: SecretStr | None = Field(
        default=None, description="ElevenLabs API 키 (나레이션 음성)"
    )
    # 운영자가 2026-12-22에 고른 목소리 (docs/SPEC.md "10. 결정 기록")
    elevenlabs_voice_id: str = Field(
        default="k5siOxi4qsPS2kASoRt7", description="나레이션에 쓰는 ElevenLabs 목소리의 Voice ID"
    )
