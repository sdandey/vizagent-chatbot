"""
Enhanced UI renderer with multi-task support for MAS V3 responses
Backward compatible with V2 single-task responses

V3 MULTI-TASK RESPONSE STRUCTURE (Official Format from viz_agent/multi-query-support):
----------------------------------------------------------------------------------

Multi-Query Response (V3):
{
  "summary": "LLM-generated comprehensive analysis combining all tasks...",
  "tasks": [
    {
      "task_id": 1,
      "task_description": "Top 10 customers by debit amount",
      "sql_query": "SELECT customer_name, SUM(debit_amount) as total_debit...",
      "data": [
        {"customer_name": "ABC Corp", "total_debit": 125000.50},
        {"customer_name": "XYZ Inc", "total_debit": 98000.25}
      ],
      "record_count": 10,
      "visualization": "/Volumes/cortex_dev/bi_agent/viz/task1_chart.png"  // Optional
    },
    {
      "task_id": 2,
      "task_description": "Monthly revenue trend analysis",
      "sql_query": "SELECT month, SUM(revenue) as monthly_revenue...",
      "data": [
        {"month": "2025-01", "monthly_revenue": 450000},
        {"month": "2025-02", "monthly_revenue": 520000}
      ],
      "record_count": 12,
      "visualization": "/Volumes/cortex_dev/bi_agent/viz/task2_chart.png"  // Optional
    }
  ],
  "total_tasks": 2,
  "sql_queries_generated": [
    "SELECT customer_name, SUM(debit_amount)...",
    "SELECT month, SUM(revenue)..."
  ]
}

Single-Query Response (V2 - Still Supported):
{
  "summary": "Analysis of transaction data...",
  "data": [
    {"customer": "ABC", "amount": 1000},
    {"customer": "XYZ", "amount": 2000}
  ],
  "sql_queries_generated": [
    "SELECT customer, amount FROM transactions LIMIT 100"
  ],
  "visualization": "/Volumes/cortex_dev/bi_agent/viz/chart.png"  // Optional
}

KEY FEATURES SUPPORTED:
- ✅ Per-task visualizations (each task can have its own chart)
- ✅ Record count badges (displayed in task tabs and headers)
- ✅ Auto-detection of V2 vs V3 format
- ✅ Backward compatibility with V2 single-task responses
- ✅ Bootstrap 5 tabbed interface for multi-task results
- ✅ AG Grid for interactive data tables

ARCHITECTURE ALIGNMENT:
This renderer is designed to match the official V3 multi-agent architecture
from sdandey/viz_agent (multi-query-support branch):
- Agent Flow: Query Rewriter → Planning → Supervisor → Data Agent → Viz Agent
- Sequential execution of subtasks (not parallel, despite summary text)
- Apache Arrow IPC data transfer (converted to JSON by backend)
- Visualization threshold: 2000 records (datasets above this skip viz)
"""
import json
import base64
import html
from typing import Dict, List, Any, Optional
from utils.logging import logger


def detect_response_version(result: Dict[str, Any]) -> str:
    """Detect if response is V2 (single-task) or V3 (multi-task)"""
    if "tasks" in result and isinstance(result.get("tasks"), list):
        return "v3"
    return "v2"


def render_results_ui_v3(result: Dict[str, Any], img_base64: Optional[str] = None) -> str:
    """
    Render MAS analysis results with multi-task support

    Args:
        result: Dictionary containing either:
            V2: summary, data, sql_queries_generated, visualization
            V3: summary, tasks[], total_tasks, sql_queries_generated
        img_base64: Base64-encoded image string (optional)

    Returns:
        HTML string with rich UI components
    """
    import uuid
    component_id = str(uuid.uuid4())[:8]

    # Detect response version
    version = detect_response_version(result)
    logger.info(f"[UI_RENDERER_V3] Detected response version: {version}")

    # Log the exact response structure for debugging
    logger.info(f"[UI_RENDERER_V3] Response keys: {list(result.keys())}")
    if version == "v3":
        logger.info(f"[UI_RENDERER_V3] Number of tasks: {len(result.get('tasks', []))}")
        for i, task in enumerate(result.get('tasks', []), 1):
            logger.info(f"[UI_RENDERER_V3] Task {i} keys: {list(task.keys())}")

    # Optionally log full response (comment out for production)
    logger.debug(f"[UI_RENDERER_V3] Full response: {json.dumps(result, indent=2, default=str)}")

    # Helper function for risk badge
    def get_risk_badge(summary: str) -> str:
        summary_lower = summary.lower()
        if "high risk" in summary_lower:
            return '<span class="badge bg-danger fs-6">🔴 HIGH RISK</span>'
        elif "medium risk" in summary_lower or "medium to high risk" in summary_lower:
            return '<span class="badge bg-warning text-dark fs-6">🟠 MEDIUM RISK</span>'
        elif "low risk" in summary_lower:
            return '<span class="badge bg-success fs-6">🟢 LOW RISK</span>'
        return ""

    # Extract common fields
    summary = result.get("summary", "")
    risk_badge = get_risk_badge(summary)

    # Normalize data structure for V2/V3 compatibility
    tasks = []
    if version == "v3":
        tasks = result.get("tasks", [])
        total_tasks = result.get("total_tasks", len(tasks))
        logger.info(f"[UI_RENDERER_V3] Processing {total_tasks} tasks")
    else:
        # Convert V2 to V3-like structure
        data = result.get("data", [])
        sql_queries = result.get("sql_queries_generated", [])

        # Create a single task from V2 data
        if data or sql_queries:
            task = {
                "task_id": 1,
                "task_description": "Analysis Results",
                "sql_query": sql_queries[0] if sql_queries else "",
                "data": data,
                "record_count": len(data)
            }
            tasks = [task]
        logger.info(f"[UI_RENDERER_V3] Converted V2 response to {len(tasks)} task(s)")

    # Build task tabs HTML
    task_nav_html = ""
    task_content_html = ""

    for i, task in enumerate(tasks):
        task_id = task.get("task_id", i + 1)
        task_desc = task.get("task_description", f"Task {task_id}")
        task_data = task.get("data", [])
        task_sql = task.get("sql_query", "")
        record_count = task.get("record_count", len(task_data))

        # Truncate long descriptions for tab labels
        tab_label = task_desc if len(task_desc) <= 30 else task_desc[:27] + "..."

        # Build navigation tab
        active_class = "active" if i == 0 else ""
        task_nav_html += f"""
        <li class="nav-item" role="presentation">
            <button class="nav-link {active_class}" id="task-{task_id}-tab-{component_id}"
                    data-bs-toggle="tab" data-bs-target="#task-{task_id}-{component_id}"
                    type="button" role="tab" title="{html.escape(task_desc)}">
                📋 Task {task_id}: {html.escape(tab_label)}
                <span class="badge bg-secondary ms-2">{record_count} rows</span>
            </button>
        </li>
        """

        # Prepare data for AG Grid
        grid_data = []
        column_defs = []

        if task_data and len(task_data) > 0:
            # Build column definitions
            first_row = task_data[0]
            for col_name in first_row.keys():
                # Format numeric columns with proper formatting
                col_def = {
                    "field": col_name,
                    "sortable": True,
                    "filter": True,
                    "resizable": True,
                    "flex": 1
                }

                # Check if column contains numeric data
                first_value = first_row[col_name]
                if isinstance(first_value, (int, float)):
                    col_def["valueFormatter"] = "params.value ? params.value.toLocaleString() : ''"

                column_defs.append(col_def)
            grid_data = task_data

        grid_data_json = json.dumps(grid_data)
        column_defs_json = json.dumps(column_defs)

        # Escape SQL for display
        escaped_sql = html.escape(task_sql) if task_sql else "No SQL query available"

        # Check for per-task visualization
        task_viz = task.get("visualization")
        task_viz_html = ""
        if task_viz and task_viz not in ["No visualization", None]:
            task_viz_html = f"""
            <!-- Task Visualization Section -->
            <div class="viz-section mb-4">
                <h6 class="text-secondary mb-3">Visualization:</h6>
                <div class="text-center">
                    <img src="{task_viz}" class="img-fluid rounded shadow" style="max-width: 100%; height: auto;" alt="Task visualization">
                </div>
            </div>
            """

        # Build tab content
        show_class = "show active" if i == 0 else ""
        task_content_html += f"""
        <div class="tab-pane fade {show_class}" id="task-{task_id}-{component_id}" role="tabpanel">
            <div class="task-header mb-4">
                <h5 class="text-primary">📋 {html.escape(task_desc)}</h5>
                <p class="text-muted">Records: {record_count}</p>
            </div>

            {task_viz_html}

            <!-- SQL Query Section -->
            <div class="sql-section mb-4">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <h6 class="text-secondary">SQL Query:</h6>
                    <button class="btn btn-sm btn-outline-primary"
                            onclick="copyTaskSQL_{component_id}_{task_id}()"
                            id="copy-sql-{component_id}-{task_id}">
                        📋 Copy SQL
                    </button>
                </div>
                <pre class="bg-light p-3 rounded border" id="sql-{component_id}-{task_id}"><code class="text-dark">{escaped_sql}</code></pre>
            </div>

            <!-- Data Grid -->
            <div class="data-section">
                <h6 class="text-secondary mb-3">Data Table:</h6>
                <div id="dataGrid-{component_id}-{task_id}" class="ag-theme-quartz" style="height: 500px; width: 100%;"></div>
            </div>

            <script>
                // Initialize AG Grid for task {task_id}
                (function() {{
                    const gridData = {grid_data_json};
                    const columnDefs = {column_defs_json};

                    const gridOptions_{task_id} = {{
                        columnDefs: columnDefs,
                        rowData: gridData,
                        pagination: true,
                        paginationPageSize: 50,
                        enableCellTextSelection: true,
                        ensureDomOrder: true,
                        suppressMenuHide: true,
                        animateRows: true,
                        defaultColDef: {{
                            sortable: true,
                            filter: true,
                            resizable: true,
                            minWidth: 100
                        }}
                    }};

                    // Wait for DOM to be ready
                    if (document.readyState === 'loading') {{
                        document.addEventListener('DOMContentLoaded', function() {{
                            const gridDiv = document.querySelector('#dataGrid-{component_id}-{task_id}');
                            if (gridDiv) {{
                                new agGrid.Grid(gridDiv, gridOptions_{task_id});
                            }}
                        }});
                    }} else {{
                        setTimeout(() => {{
                            const gridDiv = document.querySelector('#dataGrid-{component_id}-{task_id}');
                            if (gridDiv) {{
                                new agGrid.Grid(gridDiv, gridOptions_{task_id});
                            }}
                        }}, 100);
                    }}
                }})();

                // Copy SQL function for task {task_id}
                function copyTaskSQL_{component_id}_{task_id}() {{
                    const sqlElement = document.querySelector('#sql-{component_id}-{task_id} code');
                    const sqlText = sqlElement ? sqlElement.textContent : '';

                    navigator.clipboard.writeText(sqlText).then(() => {{
                        const btn = document.getElementById('copy-sql-{component_id}-{task_id}');
                        const originalText = btn.innerHTML;
                        btn.innerHTML = '✅ Copied!';
                        btn.classList.remove('btn-outline-primary');
                        btn.classList.add('btn-success');

                        setTimeout(() => {{
                            btn.innerHTML = originalText;
                            btn.classList.remove('btn-success');
                            btn.classList.add('btn-outline-primary');
                        }}, 2000);
                    }}).catch(err => {{
                        console.error('Failed to copy:', err);
                        alert('Failed to copy SQL query');
                    }});
                }}
            </script>
        </div>
        """

    # Build visualization HTML (single viz for all tasks or none)
    viz_html = ""
    if img_base64:
        viz_html = f'<img src="data:image/png;base64,{img_base64}" class="img-fluid rounded shadow" style="max-width: 100%; height: auto;" />'
    else:
        viz_html = '<p class="text-muted text-center">No visualization available for this analysis.</p>'

    # Build complete HTML
    html_content = f"""
    <!-- Bootstrap CSS -->
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">

    <!-- AG Grid CSS -->
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/ag-grid-community@31/styles/ag-grid.css">
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/ag-grid-community@31/styles/ag-theme-quartz.css">

    <!-- Marked.js for Markdown rendering -->
    <script src="https://cdn.jsdelivr.net/npm/marked@11.0.0/marked.min.js"></script>

    <style>
        .results-container-{component_id} {{
            margin: 20px 0;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
        }}
        .nav-tabs .nav-link {{
            color: #495057;
            font-weight: 500;
            border: 1px solid transparent;
        }}
        .nav-tabs .nav-link.active {{
            color: #0d6efd;
            font-weight: 600;
            background: #f8f9fa;
        }}
        .nav-tabs .nav-link:hover {{
            border-color: #e9ecef;
        }}
        .tab-content {{
            background: #fff;
            border: 1px solid #dee2e6;
            border-top: none;
            border-radius: 0 0 0.375rem 0.375rem;
            padding: 1.5rem;
        }}
        .summary-content {{
            font-size: 1rem;
            line-height: 1.6;
            color: #212529;
        }}
        .task-tabs {{
            background: #f8f9fa;
            border-radius: 0.375rem;
            padding: 1rem;
            margin-top: 1rem;
        }}
        .task-header {{
            border-bottom: 2px solid #e9ecef;
            padding-bottom: 1rem;
        }}
        .sql-section, .data-section {{
            margin-top: 1.5rem;
        }}
        pre {{
            max-height: 300px;
            overflow-y: auto;
        }}
        .badge {{
            font-weight: 500;
        }}
    </style>

    <div class="results-container-{component_id}">
        <!-- Header with Risk Badge -->
        <div class="d-flex justify-content-between align-items-center mb-3">
            <div>
                <h4 class="mb-0">🎯 Analysis Results</h4>
            </div>
            {risk_badge}
        </div>

        <!-- Main Tabs Navigation -->
        <ul class="nav nav-tabs" id="mainTabs-{component_id}" role="tablist">
            <li class="nav-item" role="presentation">
                <button class="nav-link active" id="summary-tab-{component_id}" data-bs-toggle="tab"
                        data-bs-target="#summary-{component_id}" type="button" role="tab">
                    📄 Summary
                </button>
            </li>
            <li class="nav-item" role="presentation">
                <button class="nav-link" id="tasks-tab-{component_id}" data-bs-toggle="tab"
                        data-bs-target="#tasks-{component_id}" type="button" role="tab">
                    🗂️ Tasks ({len(tasks)})
                </button>
            </li>
            <li class="nav-item" role="presentation">
                <button class="nav-link" id="viz-tab-{component_id}" data-bs-toggle="tab"
                        data-bs-target="#viz-{component_id}" type="button" role="tab">
                    📊 Visualization
                </button>
            </li>
        </ul>

        <!-- Main Tab Content -->
        <div class="tab-content" id="mainTabContent-{component_id}">
            <!-- Summary Tab -->
            <div class="tab-pane fade show active" id="summary-{component_id}" role="tabpanel">
                <div class="summary-content" id="summary-content-{component_id}">
                    <!-- Summary will be rendered here -->
                </div>
            </div>

            <!-- Tasks Tab -->
            <div class="tab-pane fade" id="tasks-{component_id}" role="tabpanel">
                {f'''
                <div class="task-tabs">
                    <h5 class="mb-3">📋 Analysis Tasks</h5>

                    <!-- Task Sub-tabs -->
                    <ul class="nav nav-pills mb-3" id="taskTabs-{component_id}" role="tablist">
                        {task_nav_html}
                    </ul>

                    <!-- Task Content -->
                    <div class="tab-content" id="taskContent-{component_id}">
                        {task_content_html}
                    </div>
                </div>
                ''' if tasks else '<p class="text-muted text-center mt-4">No task data available.</p>'}
            </div>

            <!-- Visualization Tab -->
            <div class="tab-pane fade" id="viz-{component_id}" role="tabpanel">
                <div class="text-center p-4">
                    {viz_html}
                </div>
            </div>
        </div>
    </div>

    <!-- Bootstrap JS -->
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>

    <!-- AG Grid JS -->
    <script src="https://cdn.jsdelivr.net/npm/ag-grid-community@31/dist/ag-grid-community.min.js"></script>

    <script>
        // Render markdown summary
        document.addEventListener('DOMContentLoaded', function() {{
            const summaryContent = {json.dumps(summary)};
            const summaryElement = document.getElementById('summary-content-{component_id}');
            if (summaryElement && summaryContent) {{
                summaryElement.innerHTML = marked.parse(summaryContent);
            }}
        }});
    </script>
    """

    return html_content