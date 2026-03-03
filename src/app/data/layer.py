import chainlit as cl
from config import settings

# Only set up data layer if Lakebase is configured
if hasattr(settings, 'pg_host') and settings.pg_host and settings.pg_host != "your-instance.cloud.databricks.com":
    from .lakebase import create_chainlit_data_layer

    @cl.data_layer
    def get_data_layer():
        data_layer = create_chainlit_data_layer()
        return data_layer
else:
    # No data layer - chat history will be in-memory only
    pass