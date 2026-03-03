from pydantic_settings import BaseSettings
from utils.logging import logger
from dotenv import load_dotenv
from typing import Optional, List, Dict

import os
load_dotenv()


class Settings(BaseSettings):
    enable_header_auth: bool = False
    enable_password_auth: bool = True

    # Lakebase
    pg_database_instance: Optional[str] = None
    pg_host: Optional[str] = None
    pg_port: int = 5432
    pg_user: Optional[str] = None
    pg_database: Optional[str] = None
    pg_sslmode: Optional[str] = "require"

    @property
    def pg_connection_string(self) -> str:
        return f"postgresql+psycopg://{self.pg_user}:@{self.pg_host}:{self.pg_port}/{self.pg_database}?sslmode={self.pg_sslmode}"

    logger.info(f"Database Instance: {pg_database_instance}") 

    # Workspace
    databricks_host: Optional[str] = None

    # Serving Endopints
    agent_endpoint: Optional[str] = None
    @property
    def agent_base_url(self) -> str:
        if self.databricks_host.startswith("https://"):
            return f"{self.databricks_host}/serving-endpoints"
        else:
            return f"https://{self.databricks_host}/serving-endpoints"
        return f"{self.databricks_host}/serving-endpoints"

    # Chat
    history_max_turns: int = 10
    history_max_chars: int = 120000

    chat_starter_messages: List[Dict[str, str]] = [
        {"label": "Transaction Distribution", "message": "Show me distribution of transactions by date with a line chart"},
        {"label": "Data Quality Check", "message": "How many records are in the file AND show me min/max dates for all date columns"},
        {"label": "Top Records Analysis", "message": "Show me top 100 records ordered by amount"},
        {"label": "User Activity Analysis", "message": "Show me transaction count by user with a visualization"},
        {"label": "Custom Analysis", "message": "Analyze my data and provide key insights"}
    ]

    # Databricks Volumes for file uploads
    volumes_catalog: str = "main"
    volumes_schema: str = "bi_agent"
    volumes_name: str = "user_uploads"

    @property
    def volumes_base_path(self) -> str:
        return f"/Volumes/{self.volumes_catalog}/{self.volumes_schema}/{self.volumes_name}"

    # Local Only
    pat: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        if self.enable_header_auth and self.enable_password_auth:
            logger.error(
                "Both header and password auth cannot be enabled simultaneously")
            return False
        # Allow both auth methods to be disabled for local development
        return True

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if not self.is_valid:
            raise ValueError(
                "Invalid auth configuration: Either enable_header_auth or enable_password_auth must be enabled, but not both"
            )


# Helper to convert string to boolean
def str_to_bool(value: Optional[str]) -> Optional[bool]:
    if value is None:
        return None
    return value.lower() in ('true', '1', 'yes')

# Create settings instance with environment variables
env_vars = {
    'enable_header_auth': str_to_bool(os.getenv("ENABLE_HEADER_AUTH")),
    'enable_password_auth': str_to_bool(os.getenv("ENABLE_PASSWORD_AUTH")),
    'pg_database_instance': os.getenv("DATABASE_INSTANCE"),
    'pg_host': os.getenv("PGHOST"),
    'pg_port': int(os.getenv("PGPORT", 5432)),
    'pg_user': os.getenv("PGUSER"),
    'pg_database': os.getenv("PGDATABASE"),
    'pg_sslmode': os.getenv("PGSSLMODE", "require"),
    'databricks_host': os.getenv("DATABRICKS_HOST"),
    'agent_endpoint': os.getenv("SERVING_ENDPOINT"),
    # Volumes
    'volumes_catalog': os.getenv("VOLUMES_CATALOG"),
    'volumes_schema': os.getenv("VOLUMES_SCHEMA"),
    'volumes_name': os.getenv("VOLUMES_NAME"),
    # Local Only
    'pat': os.getenv("DATABRICKS_TOKEN"),
}

print(f"Environment Variables: {env_vars}")

# Filter out None values to use defaults
filtered_vars = {k: v for k, v in env_vars.items() if v is not None}

settings = Settings(
    **filtered_vars
)

logger.info(f"Settings: {settings}")