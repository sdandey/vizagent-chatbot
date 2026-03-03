"""
Rich UI renderer using Bootstrap and AG Grid
"""
import json
import base64
import html
from typing import Dict, List, Any, Optional
from utils.logging import logger


def render_results_ui(result: Dict[str, Any], img_base64: Optional[str] = None) -> str:
    """
    Render MAS analysis results with Bootstrap tabs and AG Grid

    Args:
        result: Dictionary containing summary, data, sql_queries_generated, visualization
        img_base64: Base64-encoded image string (optional)

    Returns:
        HTML string with rich UI components (wrapped in markdown fence to trigger HTML rendering)
    """
    # Generate unique ID for this component instance
    import uuid
    component_id = str(uuid.uuid4())[:8]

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

    # Extract data
    summary = result.get("summary", "")
    data = result.get("data", [])
    sql_queries = result.get("sql_queries_generated", [])
    risk_badge = get_risk_badge(summary)

    # DEBUG: Log the actual sql_queries to verify count
    logger.info(f"[UI_RENDERER] sql_queries type: {type(sql_queries)}, length: {len(sql_queries) if isinstance(sql_queries, list) else 'N/A'}")
    logger.info(f"[UI_RENDERER] sql_queries content: {sql_queries}")

    # Prepare data for AG Grid
    grid_data = []
    column_defs = []

    if data and len(data) > 0:
        # Build column definitions
        first_row = data[0]
        for col_name in first_row.keys():
            column_defs.append({
                "field": col_name,
                "sortable": True,
                "filter": True,
                "resizable": True,
                "flex": 1
            })
        grid_data = data

    grid_data_json = json.dumps(grid_data)
    column_defs_json = json.dumps(column_defs)

    # Build SQL queries HTML with copy buttons
    sql_html = ""
    if sql_queries:
        for i, query in enumerate(sql_queries, 1):
            # Escape query for HTML attribute
            escaped_query = html.escape(query).replace("'", "&apos;")
            sql_html += f"""
            <div class="mb-3">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <h6 class="text-secondary mb-0">Query {i}:</h6>
                    <button class="btn btn-sm btn-outline-primary"
                            onclick="copyToClipboard_{component_id}_{i}()"
                            id="copy-btn-{component_id}-{i}">
                        📋 Copy SQL
                    </button>
                </div>
                <pre class="bg-light p-3 rounded border" id="sql-query-{component_id}-{i}"><code class="text-dark">{query}</code></pre>
            </div>
            """
    else:
        sql_html = '<p class="text-muted">No SQL queries generated.</p>'

    # Build visualization HTML
    viz_html = ""
    if img_base64:
        viz_html = f'<img src="data:image/png;base64,{img_base64}" class="img-fluid rounded shadow" style="max-width: 100%; height: auto;" />'
    else:
        viz_html = '<p class="text-muted">No visualization available.</p>'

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
        }}
        .nav-tabs .nav-link.active {{
            color: #0d6efd;
            font-weight: 600;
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
    </style>

    <div class="results-container-{component_id}">
        <!-- Header with Risk Badge -->
        <div class="d-flex justify-content-between align-items-center mb-3">
            <h4 class="mb-0">🎯 Analysis Results</h4>
            {risk_badge}
        </div>

        <!-- Tabs Navigation -->
        <ul class="nav nav-tabs" id="resultsTabs-{component_id}" role="tablist">
            <li class="nav-item" role="presentation">
                <button class="nav-link active" id="summary-tab-{component_id}" data-bs-toggle="tab"
                        data-bs-target="#summary-{component_id}" type="button" role="tab">
                    📄 Summary
                </button>
            </li>
            <li class="nav-item" role="presentation">
                <button class="nav-link" id="data-tab-{component_id}" data-bs-toggle="tab"
                        data-bs-target="#data-{component_id}" type="button" role="tab">
                    🗃️ Data Table ({len(data)} rows)
                </button>
            </li>
            <li class="nav-item" role="presentation">
                <button class="nav-link" id="sql-tab-{component_id}" data-bs-toggle="tab"
                        data-bs-target="#sql-{component_id}" type="button" role="tab">
                    🔍 SQL Queries ({len(sql_queries)})
                </button>
            </li>
            <li class="nav-item" role="presentation">
                <button class="nav-link" id="viz-tab-{component_id}" data-bs-toggle="tab"
                        data-bs-target="#viz-{component_id}" type="button" role="tab">
                    📊 Visualization
                </button>
            </li>
        </ul>

        <!-- Tab Content -->
        <div class="tab-content" id="resultsTabContent-{component_id}">
            <!-- Summary Tab -->
            <div class="tab-pane fade show active" id="summary-{component_id}" role="tabpanel">
                <div class="summary-content" id="summary-content-{component_id}">
                    <!-- Markdown will be rendered here -->
                </div>
            </div>

            <!-- Data Table Tab -->
            <div class="tab-pane fade" id="data-{component_id}" role="tabpanel">
                <div id="dataGrid-{component_id}" class="ag-theme-quartz" style="height: 500px; width: 100%;"></div>
            </div>

            <!-- SQL Tab -->
            <div class="tab-pane fade" id="sql-{component_id}" role="tabpanel">
                {sql_html}
            </div>

            <!-- Visualization Tab -->
            <div class="tab-pane fade" id="viz-{component_id}" role="tabpanel">
                <div class="text-center">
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
        // Render markdown in summary tab
        const summaryMarkdown = {json.dumps(summary)};
        const summaryContent = document.getElementById('summary-content-{component_id}');
        summaryContent.innerHTML = marked.parse(summaryMarkdown);

        // Initialize AG Grid when data tab is shown
        document.getElementById('data-tab-{component_id}').addEventListener('shown.bs.tab', function (e) {{
            const gridDiv = document.querySelector('#dataGrid-{component_id}');

            // Only initialize once
            if (!gridDiv.classList.contains('ag-initialized')) {{
                const gridOptions = {{
                    columnDefs: {column_defs_json},
                    rowData: {grid_data_json},
                    defaultColDef: {{
                        sortable: true,
                        filter: true,
                        resizable: true
                    }},
                    pagination: true,
                    paginationPageSize: 20,
                    domLayout: 'normal'
                }};

                agGrid.createGrid(gridDiv, gridOptions);
                gridDiv.classList.add('ag-initialized');
            }}
        }});

        // Copy to clipboard functions for SQL queries
        {_generate_copy_functions(component_id, len(sql_queries) if sql_queries else 0)}
    </script>
    """

    return html_content

def _generate_copy_functions(component_id, num_queries):
    """Generate JavaScript copy functions for each SQL query"""
    if num_queries == 0:
        return ""

    functions = []
    for i in range(1, num_queries + 1):
        functions.append(f"""
        function copyToClipboard_{component_id}_{i}() {{
            const queryElement = document.getElementById('sql-query-{component_id}-{i}');
            const button = document.getElementById('copy-btn-{component_id}-{i}');
            const queryText = queryElement.textContent;

            navigator.clipboard.writeText(queryText).then(function() {{
                // Show success feedback
                const originalText = button.innerHTML;
                button.innerHTML = '✓ Copied!';
                button.classList.remove('btn-outline-primary');
                button.classList.add('btn-success');

                // Reset after 2 seconds
                setTimeout(function() {{
                    button.innerHTML = originalText;
                    button.classList.remove('btn-success');
                    button.classList.add('btn-outline-primary');
                }}, 2000);
            }}).catch(function(err) {{
                // Show error feedback
                const originalText = button.innerHTML;
                button.innerHTML = '✗ Failed';
                button.classList.remove('btn-outline-primary');
                button.classList.add('btn-danger');

                setTimeout(function() {{
                    button.innerHTML = originalText;
                    button.classList.remove('btn-danger');
                    button.classList.add('btn-outline-primary');
                }}, 2000);
            }});
        }}
        """)

    return "\n".join(functions)
