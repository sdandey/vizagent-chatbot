"""
Rich UI display utilities for MAS agent responses.
Provides professional styling and interactive components for audit analysis results.
"""

import chainlit as cl
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from typing import Dict, List, Optional, Any
from utils.logging import logger


def format_risk_badge(summary: str) -> str:
    """
    Extract risk level from summary and return a colored badge.

    Args:
        summary: The analysis summary text

    Returns:
        HTML badge string with appropriate color
    """
    summary_lower = summary.lower()

    if "high risk" in summary_lower:
        return "🔴 **HIGH RISK**"
    elif "medium risk" in summary_lower or "medium to high risk" in summary_lower:
        return "🟠 **MEDIUM RISK**"
    elif "low risk" in summary_lower:
        return "🟢 **LOW RISK**"
    else:
        return "⚪ **RISK ASSESSMENT PENDING**"


def format_summary_section(summary: str) -> str:
    """
    Format the summary with better structure and visual hierarchy.

    Args:
        summary: The raw summary text

    Returns:
        Formatted markdown string
    """
    lines = summary.split('\n')
    formatted_lines = []

    for line in lines:
        # Enhance headers
        if line.startswith('### '):
            formatted_lines.append(f"\n{line}\n")
        elif line.startswith('## '):
            formatted_lines.append(f"\n{line}\n")
        # Add bullet point styling
        elif line.strip().startswith('-'):
            formatted_lines.append(f"   {line}")
        # Add numbered list styling
        elif line.strip() and line.strip()[0].isdigit() and '. ' in line:
            formatted_lines.append(f"   **{line.strip()}**")
        else:
            formatted_lines.append(line)

    return '\n'.join(formatted_lines)


def create_key_metrics_table(data: List[Dict]) -> Optional[pd.DataFrame]:
    """
    Extract key metrics from data for quick insights.

    Args:
        data: List of data records

    Returns:
        DataFrame with key metrics or None
    """
    if not data or len(data) == 0:
        return None

    # Show top 5 and summary stats
    df = pd.DataFrame(data)

    # Create metrics summary
    if len(df) > 5:
        return df.head(10)  # Show top 10 for key insights

    return df


def create_interactive_chart(data: List[Dict], viz_type: str = "auto") -> Optional[go.Figure]:
    """
    Create an interactive Plotly chart from data.

    Args:
        data: List of data records
        viz_type: Type of chart ("bar", "line", "scatter", "auto")

    Returns:
        Plotly Figure object or None
    """
    if not data or len(data) < 2:
        return None

    df = pd.DataFrame(data)

    # Auto-detect best chart type
    if viz_type == "auto":
        # If there's a date column, use line chart
        date_cols = [col for col in df.columns if 'date' in col.lower() or 'time' in col.lower()]
        if date_cols:
            viz_type = "line"
        # If there's a count/amount column, use bar chart
        elif any(col for col in df.columns if any(term in col.lower() for term in ['count', 'amount', 'total', 'volume'])):
            viz_type = "bar"
        else:
            viz_type = "bar"

    # Determine x and y axes
    if len(df.columns) >= 2:
        x_col = df.columns[0]
        y_col = df.columns[1]
    else:
        return None

    # Create chart based on type
    try:
        if viz_type == "line":
            fig = px.line(df, x=x_col, y=y_col,
                         title=f"{y_col} over {x_col}",
                         markers=True)
        elif viz_type == "scatter":
            fig = px.scatter(df, x=x_col, y=y_col,
                            title=f"{y_col} vs {x_col}")
        else:  # bar chart
            fig = px.bar(df, x=x_col, y=y_col,
                        title=f"{y_col} by {x_col}")

        # Enhance layout
        fig.update_layout(
            template="plotly_white",
            hovermode='x unified',
            showlegend=True,
            height=400,
            margin=dict(l=50, r=50, t=80, b=50)
        )

        # Add gridlines
        fig.update_xaxes(showgrid=True, gridwidth=1, gridcolor='LightGray')
        fig.update_yaxes(showgrid=True, gridwidth=1, gridcolor='LightGray')

        return fig
    except Exception as e:
        logger.error(f"[VIZ] Failed to create Plotly chart: {e}")
        return None


def format_sql_queries(queries: List[str]) -> str:
    """
    Format SQL queries with syntax highlighting and copy buttons.

    Args:
        queries: List of SQL query strings

    Returns:
        Formatted markdown string
    """
    if not queries:
        return ""

    formatted = "\n## 📝 SQL Queries Executed\n\n"

    for i, query in enumerate(queries, 1):
        # Clean up the query formatting
        cleaned_query = query.replace("\\'", "'")
        formatted += f"**Query {i}:**\n```sql\n{cleaned_query}\n```\n\n"

    return formatted


async def display_complete_audit_report(response: Dict[str, Any]) -> None:
    """
    Display a complete audit report with rich formatting and interactive elements.

    Args:
        response: MAS agent response with summary, data, sql_queries_generated, visualization
    """
    elements = []

    # Extract components
    summary = response.get("summary", "")
    data = response.get("data", [])
    sql_queries = response.get("sql_queries_generated", [])
    viz_url = response.get("visualization")

    # 1. Build header with risk badge
    risk_badge = format_risk_badge(summary)
    header = f"# 📊 Analysis Report\n\n{risk_badge}\n\n---\n\n"

    # 2. Format summary
    formatted_summary = format_summary_section(summary)

    # 3. SQL Queries section
    sql_section = format_sql_queries(sql_queries)

    # 4. Build main content
    content_parts = [header, formatted_summary, sql_section]

    # 5. Data table using DataFrame element
    if data and len(data) > 0:
        content_parts.append("\n## 📈 Results\n")

        df = pd.DataFrame(data)

        # Show summary stats if dataset is large
        if len(df) > 20:
            content_parts.append(f"\n**Dataset:** {len(df)} rows × {len(df.columns)} columns\n")
            content_parts.append("*Showing first 20 rows:*\n")

        # Add DataFrame as Chainlit element
        elements.append(
            cl.Dataframe(
                name="results_data",
                data=df.head(20).to_dict('records'),
                display="inline"
            )
        )

    # 6. Create interactive visualization
    if data and len(data) >= 2:
        try:
            fig = create_interactive_chart(data)
            if fig:
                elements.append(
                    cl.Plotly(
                        name="interactive_chart",
                        figure=fig,
                        display="inline",
                        size="large"
                    )
                )
                logger.info("[VIZ] Created interactive Plotly chart")
        except Exception as e:
            logger.error(f"[VIZ] Failed to create interactive chart: {e}")

    # 7. Fallback to static image if provided and no Plotly chart created
    if viz_url and not any(isinstance(el, cl.Plotly) for el in elements):
        content_parts.append("\n## 📊 Visualization\n")
        # Keep the existing image fetch logic from routes.py
        # This will be handled in routes.py

    # 8. Send the message with all elements
    full_content = "\n".join(content_parts)
    msg = cl.Message(content=full_content, elements=elements)

    return msg


async def display_data_summary(data: List[Dict]) -> None:
    """
    Display a quick data summary with key statistics.

    Args:
        data: List of data records
    """
    if not data:
        return

    df = pd.DataFrame(data)

    summary_text = f"""
## 📊 Data Summary

**Records:** {len(df)} rows
**Columns:** {len(df.columns)}
**Columns:** {', '.join(df.columns)}

"""

    # Add numeric column statistics
    numeric_cols = df.select_dtypes(include=['number']).columns
    if len(numeric_cols) > 0:
        summary_text += "\n### Numeric Columns\n\n"
        for col in numeric_cols:
            summary_text += f"- **{col}**: min={df[col].min()}, max={df[col].max()}, mean={df[col].mean():.2f}\n"

    await cl.Message(content=summary_text).send()
