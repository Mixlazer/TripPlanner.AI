import os


# Keep tests independent of developer secrets and live travel services.
os.environ.update(
    LOAD_ENV_FILE="false",
    APP_ENV="local",
    ENABLE_TELEGRAM_AUTH="false",
    ADMIN_USERNAME="admin",
    ADMIN_PASSWORD="admin",
    ADMIN_TOKEN="",
    OPENROUTER_API_KEY="",
    OLLAMA_API_KEY="",
    TRIPPLANNER_DISABLE_LLM="1",
    PROVIDER_MODE="demo",
)
