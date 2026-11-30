from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parent
ENV_FILE = SERVICE_DIR / ".env"
DEFAULT_DATABASE_URL = f"sqlite:///{SERVICE_DIR / 'registry.db'}"


class Settings(BaseSettings):
    """registry-service settings. An environment variable wins over .env, and .env over the default."""

    # extra="ignore": .env may hold variables this class does not define.
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    # A plain str, not validated here: a pydantic error would print the value, password included.
    # db.parse_database_url checks it with a fixed error message.
    database_url: str = DEFAULT_DATABASE_URL

    # Where plot photos are stored. Empty by default, so the rest of the service works without
    # them; the photo routes answer 503 until both are set. AWS credentials never go here:
    # boto3 finds them by itself (~/.aws/credentials locally, the instance's IAM role on EC2).
    aws_s3_bucket: str = ""
    aws_region: str = ""

    @field_validator("database_url")
    @classmethod
    def empty_means_default(cls, value: str) -> str:
        # An empty value, even one exported in the environment, means the default SQLite file (JL-010).
        return value or DEFAULT_DATABASE_URL
