# Omnia Analyze AI

AI-powered analytics assistant built on Databricks, providing intelligent data analysis and insights through a conversational interface.

## Overview

Omnia Analyze AI is an enterprise-grade AI assistant that helps users analyze data, generate insights, and make data-driven decisions. Built on Databricks platform with integration to Multi-Agent Supervisor (MAS) for advanced reasoning capabilities.

### Key Features

- 🤖 **AI-Powered Analysis** - Natural language queries for data exploration and analysis
- 📊 **Interactive Results** - Rich visualizations with Bootstrap tabs (Summary, Data Table, Charts, SQL)
- 📁 **File Upload Support** - Upload CSV, Excel, JSON files for analysis
- 🎨 **Professional UI** - Clean, modern interface with markdown rendering
- 🔐 **Enterprise Security** - On-Behalf-Of (OBO) authentication with Databricks
- 💾 **Session Persistence** - Optional chat history via Lakebase PostgreSQL

## Architecture

```
┌─────────────────────────────────────────────┐
│          Chainlit Web Interface             │
│     (Bootstrap UI + Markdown Rendering)     │
└──────────────────┬──────────────────────────┘
                   │
┌──────────────────▼──────────────────────────┐
│           Authentication Layer              │
│    (OBO Tokens / Service Principal)         │
└──────────────────┬──────────────────────────┘
                   │
┌──────────────────▼──────────────────────────┐
│          MAS Client (Reasoning)             │
│    Multi-Agent Supervisor Integration       │
└──────────────────┬──────────────────────────┘
                   │
        ┌──────────┴──────────┐
        │                     │
┌───────▼────────┐   ┌────────▼─────────┐
│  Databricks    │   │    Volumes       │
│  Unity Catalog │   │  (File Storage)  │
└────────────────┘   └──────────────────┘
```

## Prerequisites

- Databricks workspace (AWS/Azure/GCP)
- Databricks CLI configured
- Python 3.9+
- Multi-Agent Supervisor (MAS) serving endpoint
- (Optional) Lakebase PostgreSQL instance for chat history

## Quick Start

### 1. Configure Environment

Update `src/app/app.yaml` with your environment settings:

```yaml
env:
  - name: SERVING_ENDPOINT
    value: "your-mas-endpoint-name"

  - name: VOLUMES_CATALOG
    value: "your_catalog"

  - name: VOLUMES_SCHEMA
    value: "your_schema"

  - name: VOLUMES_NAME
    value: "your_volume"
```

### 2. Update Bundle Configuration

Edit `databricks.yml`:
- Set workspace host
- Update user permissions
- Configure resource names

### 3. Deploy to Databricks

```bash
# Validate configuration
databricks bundle validate

# Deploy app
databricks bundle deploy

# App will be available at your Databricks Apps URL
```

## Local Development

### Setup

```bash
cd src/app

# Install dependencies
pip install -r requirements.txt

# Create .env file with required variables
# Edit with your settings
```

### Environment Variables

Required for local development:

```bash
DATABRICKS_HOST=https://your-workspace.cloud.databricks.com
DATABRICKS_TOKEN=your-personal-access-token
SERVING_ENDPOINT=your-mas-endpoint
VOLUMES_CATALOG=your_catalog
VOLUMES_SCHEMA=your_schema
VOLUMES_NAME=your_volume

# Auth mode for local dev
ENABLE_HEADER_AUTH=false
ENABLE_PASSWORD_AUTH=false
```

### Run Locally

```bash
chainlit run app.py -w
```

Access at http://localhost:8000

## Project Structure

```
omnia-analyze-ai/
├── databricks.yml              # Databricks Asset Bundle configuration
├── src/
│   ├── app/
│   │   ├── app.py             # Main application entry point
│   │   ├── app.yaml           # Databricks App runtime config
│   │   ├── config.py          # Application settings
│   │   ├── routes.py          # Chainlit event handlers
│   │   ├── requirements.txt   # Python dependencies
│   │   ├── auth/              # Authentication modules
│   │   ├── data/              # Data persistence layer
│   │   ├── services/          # Core services
│   │   ├── .chainlit/         # Chainlit configuration
│   │   └── public/            # Static assets
│   └── scripts/               # Utility scripts
└── README.md
```

## Key Components

### UI Renderer (services/ui_renderer.py)

Generates rich, interactive results with:
- **Summary Tab** - Markdown-rendered analysis overview
- **Data Table** - AG Grid with sorting, filtering, pagination
- **Chart Tab** - Visualizations
- **SQL Queries** - Syntax-highlighted SQL code

### MAS Client (services/mas_client.py)

- Dual transport mode (PAT for local, OBO for production)
- Streaming support via Server-Sent Events (SSE)
- Event normalization for consistent handling

### Authentication (auth/)

Three modes:
1. **OBO (Production)** - User identity via Databricks Apps headers
2. **PAT (Development)** - Personal Access Token
3. **No Auth (Local)** - Development without authentication

### File Upload (services/volumes_uploader.py)

- Uploads to Databricks Volumes
- Supports CSV, Excel, JSON, PDF formats
- Integration with MAS for file-based analysis

## Configuration

### Chat Starter Messages

Customize in `src/app/config.py`:

```python
chat_starter_messages = [
    {"label": "Analyze Data", "message": "Help me analyze my uploaded dataset"},
    {"label": "Generate Report", "message": "Create a summary report of key metrics"}
]
```

### Branding

- **Logo**: Replace `src/app/public/images/logo.svg`
- **CSS**: Edit `src/app/public/css/custom-branding.css`
- **App Name**: Update `src/app/.chainlit/config.toml`

## Deployment

### Databricks Bundle Deployment

```bash
# Validate bundle
databricks bundle validate

# Deploy to dev environment
databricks bundle deploy

# Check app status
databricks apps get omnia-analyze-ai

# View logs
databricks apps logs omnia-analyze-ai
```

### Restarting the App

```bash
# Stop app
databricks apps stop omnia-analyze-ai

# Start app
databricks apps start omnia-analyze-ai
```

## Troubleshooting

### Authentication Issues

- **403 errors**: Check OBO token scope and endpoint permissions
- **401 errors**: Verify service principal has required permissions
- **Token expiry**: Tokens auto-refresh, but check Lakebase credential provider

### File Upload Issues

- Verify Volumes path
- Check service principal permissions
- Validate file format

### Streaming Issues

- For OBO mode, ensure SSE transport is used
- Check MAS endpoint is accessible
- Verify network connectivity

## Support

For issues or questions:
1. Check troubleshooting section above
2. Review Databricks Apps documentation
3. Contact your Databricks administrator

## License

Internal company use only. Not for public distribution.

---

**Built with Databricks, Chainlit, Bootstrap 5, AG Grid, and Marked.js**
