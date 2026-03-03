import chainlit as cl
from utils.logging import logger
from auth.ensure_identity import ensure_identity
from services.mas_client import MASChatClient
from services.mas_normalizer import normalize
from services.renderer import ChainlitStream
from services.volumes_uploader import VolumesUploader
from services.ui_renderer_v3 import render_results_ui_v3
from config import settings
import pandas as pd

mas_client = MASChatClient()
volumes_uploader = VolumesUploader(settings.volumes_base_path)

HIST_MAX_TURNS = settings.history_max_turns
HIST_MAX_CHARS = settings.history_max_chars

# Testing flag - set to True to use hardcoded response
USE_MOCK_RESPONSE = False

def _msg_char_len(msg: dict) -> int:
    """Heuristic length of a message's content; works for string content."""
    c = msg.get("content", "")
    if isinstance(c, str):
        return len(c)
    # If your MAS uses the newer content blocks [{type,text}, ...], sum lengths
    try:
        return sum(len(block.get("text", "")) for block in c if isinstance(c, list))
    except Exception:
        return 0

def _build_messages_with_history(user_text: str, uploaded_files: list = None) -> list[dict]:
    """
    Build OpenAI-style messages with a trimmed history:
      - Keep the earliest system message (if present)
      - Keep up to HIST_MAX_TURNS most recent non-system turns
      - Enforce a coarse HIST_MAX_CHARS budget
      - Append the current user message last
      - Include uploaded file context if present
    """
    history = cl.chat_context.to_openai() or []

    # 1) Extract and keep at most one system message (the first system in history)
    system_msgs = [m for m in history if m.get("role") == "system"]

    # No system prompt needed - MAS agent has its own prompts configured
    # File paths are passed via custom_inputs, not in system message
    system_prefix = []

    # Get uploaded files count for logging
    all_files = cl.user_session.get("uploaded_files", [])

    # 2) Non-system messages, newest → oldest
    # Filter out messages with empty content (from file uploads without text)
    non_system = [m for m in history if m.get("role") != "system" and m.get("content", "").strip()]

    # Keep last N turns
    recent = non_system[-HIST_MAX_TURNS:] if len(non_system) > HIST_MAX_TURNS else non_system[:]

    # 3) Enforce a rough char budget (walk from the end backwards)
    budget = HIST_MAX_CHARS
    trimmed: list[dict] = []
    for m in reversed(recent):
        l = _msg_char_len(m)
        if l > budget and trimmed:
            break
        budget -= l
        trimmed.append(m)
    trimmed.reverse()  # restore chronological order

    # 4) Append current user message
    current = {"role": "user", "content": user_text}

    messages = [*system_prefix, *trimmed, current]

    # Optional observability
    logger.info(
        "history_built",
        extra={
            "system": len(system_prefix),
            "kept_turns": len(trimmed),
            "total_chars": sum(_msg_char_len(m) for m in trimmed),
            "files_count": len(all_files) if all_files else 0,
        },
    )
    return messages

@cl.set_starters
async def set_starters():
    starters = []
    for starter in settings.chat_starter_messages:
        starter_obj = cl.Starter(
            label=starter["label"], 
            message=starter["message"]
        )
        # Add optional fields if they exist
        if "command" in starter:
            starter_obj.command = starter["command"]
        if "icon" in starter:
            starter_obj.icon = starter["icon"]
        starters.append(starter_obj)
    return starters


@cl.on_chat_start
async def on_chat_start():
    # Check for expired OBO token and block session if expired
    user = cl.context.session.user if cl.context.session else None
    if user and user.metadata:
        stored_token = user.metadata.get("obo_token")
        if stored_token:
            try:
                import jwt
                import datetime
                decoded = jwt.decode(stored_token, options={"verify_signature": False})
                exp = datetime.datetime.fromtimestamp(decoded["exp"], datetime.timezone.utc)
                time_left = (exp - datetime.datetime.now(datetime.timezone.utc)).total_seconds()

                if time_left <= 0:
                    logger.error(f"[AUTH] Token expired {abs(time_left):.0f}s ago - blocking chat start")
                    await cl.ErrorMessage(
                        content="🔒 **Session Expired**\n\n"
                        "Your authentication token expired (1 hour lifetime).\n\n"
                        "**Click the Logout button** in the top-right corner to renew your session."
                    ).send()
                    return
            except Exception as e:
                logger.error(f"[AUTH] Error checking token: {e}")

    identity = await ensure_identity()
    logger.info("Chat started")

    # Get user's display name
    user_name = identity.display_name.split()[0] if identity.display_name else "there"

    # Send welcome message
    welcome_text = f"""👋 Hi **{user_name}**! Welcome to AI Assistant.

I can help you search, summarize, and analyze data within your Omnia engagement.

**Quick tips:**
- Upload a CSV file to get started
- Ask questions about your data
- Request visualizations and summaries

**Disclaimer:** AI Assistant responses are produced by AI and could be inaccurate, unclear, or incomplete. Results should not be used as a basis for any documentation. Professional judgment should be used to assess the accuracy, relevance, and completeness of the results."""

    await cl.Message(content=welcome_text).send()


@cl.on_message
async def on_message(message: cl.Message):
    identity = await ensure_identity()
    logger.info(f"Identity: {identity}")

    # Handle file uploads
    uploaded_files_metadata = []
    if message.elements:
        # Create placeholder message for file processing cards
        upload_msg = await cl.Message(content="").send()

        for element in message.elements:
            try:
                logger.info(f"Processing file: {element.name} (type: {element.mime})")

                # Get file size for display
                import os
                file_size = os.path.getsize(element.path) if os.path.exists(element.path) else 0
                file_size_mb = file_size / (1024 * 1024)
                file_size_kb = file_size / 1024
                size_display = f"{file_size_mb:.2f} MB" if file_size_mb >= 1 else f"{file_size_kb:.2f} KB"

                # Show processing card with spinner (blue theme)
                processing_card = f"""
<div style="padding: 12px; background: #eff6ff; border-radius: 8px; border-left: 3px solid #3b82f6; margin-bottom: 12px;">
    <div style="display: flex; align-items: center; gap: 10px;">
        <div class="file-spinner" style="
            border: 2px solid #dbeafe;
            border-top: 2px solid #3b82f6;
            border-radius: 50%;
            width: 20px;
            height: 20px;
            animation: spin 1s linear infinite;
        "></div>
        <div style="flex: 1;">
            <div style="font-weight: 600; color: #1e40af;">📄 {element.name}</div>
            <div style="font-size: 11px; color: #1d4ed8; margin-top: 2px;">
                {size_display} • Validating and uploading...
            </div>
        </div>
    </div>
</div>
<style>
    @keyframes spin {{
        0% {{ transform: rotate(0deg); }}
        100% {{ transform: rotate(360deg); }}
    }}
</style>
"""
                await upload_msg.stream_token(processing_card)
                await upload_msg.update()

                # Validate CSV files only (MAS agent only supports CSV format)
                if element.mime not in ["text/csv", "application/vnd.ms-excel"]:
                    error_card = f"""
<div style="padding: 12px; background: #fef2f2; border-radius: 8px; border-left: 3px solid #ef4444; margin-bottom: 12px;">
    <div style="display: flex; align-items: start; gap: 10px;">
        <div style="font-size: 18px;">⚠️</div>
        <div style="flex: 1;">
            <div style="font-weight: 600; color: #991b1b;">Unsupported File Type</div>
            <div style="font-size: 12px; color: #b91c1c; margin-top: 4px;">
                <strong>{element.name}</strong><br/>
                File type: {element.mime}<br/>
                Only CSV files (.csv) are supported.
            </div>
        </div>
    </div>
</div>
"""
                    # Replace processing card with error
                    upload_msg.content = upload_msg.content.replace(processing_card, error_card)
                    await upload_msg.update()
                    continue

                # Check if we have valid identity for OBO uploads
                if not identity:
                    error_card = f"""
<div style="padding: 12px; background: #fef2f2; border-radius: 8px; border-left: 3px solid #ef4444; margin-bottom: 12px;">
    <div style="display: flex; align-items: start; gap: 10px;">
        <div style="font-size: 18px;">❌</div>
        <div style="flex: 1;">
            <div style="font-weight: 600; color: #991b1b;">Authentication Expired</div>
            <div style="font-size: 12px; color: #b91c1c; margin-top: 4px;">
                Cannot upload <strong>{element.name}</strong><br/>
                Please refresh the page to re-authenticate.
            </div>
        </div>
    </div>
</div>
"""
                    upload_msg.content = upload_msg.content.replace(processing_card, error_card)
                    await upload_msg.update()
                    continue

                # Get user identifier
                user_id = identity.email or identity.display_name or "unknown_user"

                # Upload CSV file
                metadata = volumes_uploader.upload_csv(
                    element.path,
                    element.name,
                    user_id,
                    identity=identity  # Pass identity for OBO authentication
                )

                uploaded_files_metadata.append(metadata)

                # Build success card (green theme with details)
                success_card = f"""
<div style="padding: 12px; background: #f0fdf4; border-radius: 8px; border-left: 3px solid #10b981; margin-bottom: 12px;">
    <div style="display: flex; align-items: start; gap: 10px;">
        <div style="font-size: 18px;">✅</div>
        <div style="flex: 1;">
            <div style="font-weight: 600; color: #065f46;">{metadata['name']}</div>
            <div style="font-size: 11px; color: #047857; margin-top: 4px; line-height: 1.4;">
                <strong>Size:</strong> {size_display} ({metadata['size']:,} bytes)<br/>
                <strong>Uploaded by:</strong> {user_id}<br/>
                <strong>Status:</strong> ✓ Upload Complete
            </div>
        </div>
    </div>
</div>
"""
                # Replace processing card with success card
                upload_msg.content = upload_msg.content.replace(processing_card, success_card)
                await upload_msg.update()

            except Exception as e:
                from services.volumes_uploader import FileValidationError

                # Handle validation errors with user-friendly messages
                if isinstance(e, FileValidationError):
                    logger.warning(f"File validation failed for {element.name}: {e}")
                    error_card = f"""
<div style="padding: 12px; background: #fef2f2; border-radius: 8px; border-left: 3px solid #ef4444; margin-bottom: 12px;">
    <div style="display: flex; align-items: start; gap: 10px;">
        <div style="font-size: 18px;">⚠️</div>
        <div style="flex: 1;">
            <div style="font-weight: 600; color: #991b1b;">Validation Failed</div>
            <div style="font-size: 12px; color: #b91c1c; margin-top: 4px;">
                {str(e).replace(chr(10), '<br/>')}
            </div>
        </div>
    </div>
</div>
"""
                else:
                    logger.error(f"Failed to upload {element.name}: {e}", exc_info=True)
                    error_card = f"""
<div style="padding: 12px; background: #fef2f2; border-radius: 8px; border-left: 3px solid #ef4444; margin-bottom: 12px;">
    <div style="display: flex; align-items: start; gap: 10px;">
        <div style="font-size: 18px;">❌</div>
        <div style="flex: 1;">
            <div style="font-weight: 600; color: #991b1b;">Upload Failed</div>
            <div style="font-size: 12px; color: #b91c1c; margin-top: 4px;">
                <strong>{element.name}</strong><br/>
                Error: {type(e).__name__}: {str(e)}
            </div>
        </div>
    </div>
</div>
"""
                # Replace processing card with error card
                upload_msg.content = upload_msg.content.replace(processing_card, error_card)
                await upload_msg.update()

        # No completion header needed - just show the file cards

        # Store in session (append to existing files)
        existing_files = cl.user_session.get("uploaded_files", [])
        existing_files.extend(uploaded_files_metadata)
        cl.user_session.set("uploaded_files", existing_files)

        # Also store file paths in thread metadata for persistence
        thread = cl.user_session.get("thread")
        if thread:
            thread_metadata = thread.metadata or {}
            thread_files = thread_metadata.get("uploaded_files", [])
            thread_files.extend(uploaded_files_metadata)
            thread_metadata["uploaded_files"] = thread_files
            thread.metadata = thread_metadata
            logger.info(f"Stored {len(uploaded_files_metadata)} files in thread metadata")

        logger.info(f"Total files in session: {len(existing_files)}")

    # Check if MAS endpoint is configured
    if not settings.agent_endpoint:
        # MAS not configured - send error message only if no files were uploaded
        if not uploaded_files_metadata:
            await cl.Message(content="⚠️ **MAS endpoint not configured.** Please configure `SERVING_ENDPOINT` in your environment to enable AI queries.").send()
        # If files were uploaded, the upload confirmation message was already sent above
        return

    # If user only uploaded files without text, don't send to Foundation Model
    # The upload confirmation message was already sent above
    if not message.content or not message.content.strip():
        logger.info("File uploaded without text message - skipping Foundation Model call")
        return

    # Build messages with only current user message (no history)
    messages = [{"role": "user", "content": message.content}]
    logger.info(f"[DEBUG] Messages built: {len(messages)} messages total (current message only, no history)")

    # MAS is configured - proceed with normal flow
    renderer = ChainlitStream()
    await renderer.start()

    # Show progress indicator with animated spinner
    progress_html = """
<div style="display: flex; align-items: center; gap: 12px; padding: 16px; background: #f0f9ff; border-radius: 8px; border-left: 4px solid #2563eb;">
    <div class="spinner" style="
        border: 3px solid #dbeafe;
        border-top: 3px solid #2563eb;
        border-radius: 50%;
        width: 24px;
        height: 24px;
        animation: spin 1s linear infinite;
    "></div>
    <div>
        <strong>Analyzing your request...</strong>
    </div>
</div>
<style>
    @keyframes spin {
        0% { transform: rotate(0deg); }
        100% { transform: rotate(360deg); }
    }
</style>
"""
    progress_msg = cl.Message(content=progress_html)
    await progress_msg.send()

    # Build custom_inputs for MAS agents that need session_id and file_path
    custom_inputs = {}

    # 1. Session ID: Use Chainlit's thread_id for conversation context
    if cl.context.session and hasattr(cl.context.session, 'thread_id'):
        custom_inputs["session_id"] = cl.context.session.thread_id
        logger.info(f"[MAS] Using session_id: {custom_inputs['session_id']}")

    # 2. File Path: Use the most recently uploaded file
    all_files = cl.user_session.get("uploaded_files", [])
    if all_files:
        # Use the most recent file (last in the list)
        most_recent_file = all_files[-1]
        custom_inputs["file_path"] = most_recent_file["volume_path"]
        logger.info(f"[MAS] Using file_path: {custom_inputs['file_path']}")
        logger.info(f"[MAS] Total files in session: {len(all_files)}")
    else:
        # No files uploaded - this MAS agent requires file_path
        # Inform user they need to upload a file for data analysis
        await progress_msg.remove()
        await cl.Message(content="""👋 Hello! I'm your BI Analysis Assistant.

I'm specialized in analyzing data from CSV files. To get started, please **upload a CSV file** using the attachment button, and I'll help you analyze it.

**What I can do:**
- 📊 Analyze data patterns and trends
- 📈 Generate visualizations
- 🔍 Run SQL queries on your data
- 💡 Provide insights and recommendations

**To upload a file:**
1. Click the 📎 attachment button below
2. Select your CSV file
3. Ask me questions about your data!""").send()
        return

    try:
        # Mock response for testing UI
        if USE_MOCK_RESPONSE:
            logger.info("[MOCK] Using hardcoded response for testing")
            import json

            result = {
                "summary": "### Analysis Scope\n\nThe analysis focused on categorizing and counting distinct `account_number` entries within the dataset retrieved from the file `coa_7.csv`. The dataset was grouped by the `account_grouping_1` column, which represents high-level financial categories (e.g., Assets, Liabilities). A total of 146 unique `account_number` records were identified across five categories: Assets, Liabilities, Revenue, Expenses, and Equity. The data was sorted in descending order of account counts for each category to highlight the most significant groupings.\n\n### Detailed Observations\n\n1. **Dominance of Asset Accounts**  \n   The \"Assets\" category contains the highest number of distinct accounts, with 64 unique `account_number` entries, representing **43.8%** of the total accounts in the dataset.\n\n2. **Liabilities as the Second-Largest Group**  \n   The \"Liabilities\" category accounts for 34 unique `account_number` entries, making up **23.3%** of the total accounts.\n\n3. **Revenue and Expense Accounts**  \n   - The \"Revenue\" category includes 28 unique accounts, contributing **19.2%** to the total.  \n   - The \"Expenses\" category has 12 unique accounts, representing **8.2%** of the total.\n\n4. **Equity Accounts as the Smallest Group**  \n   The \"Equity\" category contains only 8 unique accounts, which is **5.5%** of the total dataset. This is significantly lower than the other categories.\n\n5. **Skewed Distribution**  \n   The distribution of accounts is heavily skewed toward the \"Assets\" category, which has nearly double the number of accounts compared to the next largest category (\"Liabilities\"). The \"Equity\" category, in contrast, has the fewest accounts, with only 12.5% of the count in the \"Assets\" category.\n\n6. **Visualization Insights**  \n   A bar chart visualization (linked) confirms the disproportionate distribution of accounts across categories, with a steep drop-off in account counts after the \"Assets\" and \"Liabilities\" categories.\n\n### Risk Assessment\n\nThe analysis indicates a **low risk** in terms of data completeness, as all categories appear to be represented. However, the skewed distribution of accounts may suggest potential over-reliance on certain categories (e.g., \"Assets\") or underrepresentation of others (e.g., \"Equity\"). This could warrant further investigation into the appropriateness of the account structure and its alignment with organizational financial reporting needs.\n\n### Next Steps\n\n1. **Investigate Category Definitions**  \n   Review the definitions and criteria for assigning accounts to the \"Equity\" and \"Expenses\" categories to ensure completeness and accuracy.\n\n2. **Perform Trend Analysis**  \n   Conduct a temporal analysis of account activity within each category to identify any shifts or trends that may explain the observed distribution.",
                "data": [
                    {"account_grouping_1": "Assets", "account_count": 64},
                    {"account_grouping_1": "Liabilities", "account_count": 34},
                    {"account_grouping_1": "Revenue", "account_count": 28},
                    {"account_grouping_1": "Expenses", "account_count": 12},
                    {"account_grouping_1": "Equity", "account_count": 8}
                ],
                "sql_queries_generated": [
                    "SELECT `account_grouping_1`, COUNT(DISTINCT `account_number`) AS account_count FROM read_files('/Volumes/cortex_dev_catalog/0000_ram/omniaje/local_user_localhost/coa_7.csv', format => 'csv', header => 'true', inferColumnTypes => 'true') GROUP BY `account_grouping_1` ORDER BY account_count DESC"
                ],
                "visualization": "https://adb-270181971930646.6.azuredatabricks.net/api/2.0/fs/files/Volumes/cortex_dev_catalog/deloitte_analyze_ai/generated_images/plot_20251005T014040.png"
            }

            logger.info(f"[MOCK] Using mock result with keys: {list(result.keys())}")

            # Fetch visualization if present
            img_base64 = None
            if "visualization" in result and result["visualization"]:
                viz_url = result["visualization"]
                logger.info(f"[VIZ] Fetching visualization from: {viz_url}")

                try:
                    import httpx
                    import base64
                    bearer = identity.token_source.bearer_token()

                    async with httpx.AsyncClient(timeout=30) as http:
                        resp = await http.get(
                            viz_url,
                            headers={"Authorization": f"Bearer {bearer}"}
                        )

                        if resp.status_code == 200:
                            img_base64 = base64.b64encode(resp.content).decode('utf-8')
                            logger.info(f"[VIZ] Image fetched successfully, size: {len(resp.content)} bytes")
                        else:
                            logger.error(f"[VIZ] Failed to fetch image: {resp.status_code}")
                except Exception as e:
                    logger.error(f"[VIZ] Error fetching visualization: {e}", exc_info=True)

            # Render results using Bootstrap UI in an iframe
            import tempfile
            import os

            html_content = render_results_ui_v3(result, img_base64)

            # Save HTML to a temporary file with a unique name
            temp_html_filename = f"results_{cl.user_session.get('id', 'default')}.html"
            temp_html_path = os.path.join("public", temp_html_filename)

            with open(temp_html_path, 'w', encoding='utf-8') as f:
                f.write(html_content)

            # Remove progress indicator
            await progress_msg.remove()

            # Create action button for fullscreen view
            actions = [
                cl.Action(
                    name="view_fullscreen",
                    payload={"url": f"/public/{temp_html_filename}"},
                    label="🔍 Open Fullscreen",
                    description="Open analysis in new tab"
                ),
            ]

            # Send iframe pointing to the HTML file with action button
            iframe_html = f'<iframe src="/public/{temp_html_filename}" width="100%" height="800px" frameborder="0" style="border: none;"></iframe>'
            msg = cl.Message(content=iframe_html, actions=actions)
            await msg.send()

        else:
            raw_events = mas_client.stream_raw(identity, messages, custom_inputs)

            # Track if we've received first response
            first_response = True

            async for event in normalize(raw_events):
                # Remove progress indicator on first response
                if first_response:
                    await progress_msg.remove()
                    first_response = False

                # Handle custom MAS complete response (non-streaming)
                if event["type"] == "mas.complete":
                    raw_result = event["result"]
                    logger.info(f"[MAS] Received complete response with keys: {list(raw_result.keys())}")

                    # Extract actual result from wrapped response
                    # MAS response format: {output: [{type: 'message', content: [{text: '{...JSON...}'}]}]}
                    if "output" in raw_result:
                        output_list = raw_result["output"]
                        logger.info(f"[MAS] Extracted from 'output' key, type: {type(output_list)}")

                    # Extract from list structure
                    if isinstance(output_list, list) and len(output_list) > 0:
                        message = output_list[0]
                        if "content" in message and len(message["content"]) > 0:
                            text_field = message["content"][0].get("text", "")
                            logger.info(f"[MAS] Found text field, length: {len(text_field)}")

                            # Parse the JSON string
                            import json
                            try:
                                result = json.loads(text_field)
                                logger.info(f"[MAS] Parsed JSON successfully, keys: {list(result.keys())}")
                            except json.JSONDecodeError as e:
                                logger.error(f"[MAS] Failed to parse JSON: {e}")
                                result = {"error": "Failed to parse response"}
                        else:
                            result = message
                    else:
                        result = output_list
                elif "custom_outputs" in raw_result:
                    result = raw_result["custom_outputs"]
                    logger.info(f"[MAS] Extracted from 'custom_outputs' key, type: {type(result)}")
                else:
                    result = raw_result

                logger.info(f"[MAS] Final result keys: {list(result.keys()) if isinstance(result, dict) else 'not a dict'}")

                # DEBUG: Log sql_queries_generated details
                if isinstance(result, dict):
                    sql_queries_debug = result.get("sql_queries_generated", [])
                    logger.info(f"[MAS] sql_queries_generated type: {type(sql_queries_debug)}, length: {len(sql_queries_debug) if isinstance(sql_queries_debug, list) else 'N/A'}")
                    if isinstance(sql_queries_debug, list) and len(sql_queries_debug) > 0:
                        logger.info(f"[MAS] First query: {sql_queries_debug[0][:100] if sql_queries_debug[0] else 'empty'}")
                        if len(sql_queries_debug) > 1:
                            logger.info(f"[MAS] FOUND MULTIPLE QUERIES! Total count: {len(sql_queries_debug)}")

                # Check if this is a conversational response (no meaningful data analysis)
                is_conversational = False
                if isinstance(result, dict):
                    data = result.get("data", [])
                    sql_queries = result.get("sql_queries_generated", [])

                    # Conversational if no data AND no SQL queries
                    if (not data or len(data) == 0) and (not sql_queries or len(sql_queries) == 0):
                        is_conversational = True
                        logger.info("[MAS] Detected conversational response (no data/SQL)")

                # Handle conversational responses with simple text
                if is_conversational:
                    await progress_msg.remove()

                    # Just show the summary as plain text
                    summary = result.get("summary", "No response available")
                    msg = cl.Message(content=summary)
                    await msg.send()
                    continue

                # Handle data analysis responses with rich UI
                # Fetch visualization if present
                img_base64 = None
                if "visualization" in result and result["visualization"]:
                    viz_url = result["visualization"]
                    logger.info(f"[VIZ] Fetching visualization from: {viz_url}")

                    try:
                        import httpx
                        import base64
                        bearer = identity.token_source.bearer_token()

                        async with httpx.AsyncClient(timeout=30) as http:
                            resp = await http.get(
                                viz_url,
                                headers={"Authorization": f"Bearer {bearer}"}
                            )

                            if resp.status_code == 200:
                                img_base64 = base64.b64encode(resp.content).decode('utf-8')
                                logger.info(f"[VIZ] Image fetched successfully, size: {len(resp.content)} bytes")
                            else:
                                logger.error(f"[VIZ] Failed to fetch image: {resp.status_code}")
                    except Exception as e:
                        logger.error(f"[VIZ] Error fetching visualization: {e}", exc_info=True)

                # Render results using Bootstrap UI in an iframe
                import tempfile
                import os

                html_content = render_results_ui_v3(result, img_base64)

                # Save HTML to a temporary file with a unique name
                temp_html_filename = f"results_{cl.user_session.get('id', 'default')}.html"
                temp_html_path = os.path.join("public", temp_html_filename)

                with open(temp_html_path, 'w', encoding='utf-8') as f:
                    f.write(html_content)

                # Remove progress indicator
                await progress_msg.remove()

                # Create action button for fullscreen view
                actions = [
                    cl.Action(
                        name="view_fullscreen",
                        payload={"url": f"/public/{temp_html_filename}"},
                        label="🔍 Open Fullscreen",
                        description="Open analysis in new tab"
                    ),
                ]

                # Send iframe pointing to the HTML file with action button
                iframe_html = f'<iframe src="/public/{temp_html_filename}" width="100%" height="800px" frameborder="0" style="border: none;"></iframe>'
                msg = cl.Message(content=iframe_html, actions=actions)
                await msg.send()
                continue

            # Handle standard streaming events
            if event["type"] == "response.created":
                # Acknowledge the response.created event
                logger.info(f"[DEBUG] Acknowledged response.created event")
            elif event["type"] == "text.delta":
                await renderer.on_text_delta(event["delta"])
            elif event["type"] == "text.done":
                await renderer.on_text_done(event["text"])
            elif event["type"] == "tool.call":
                await renderer.on_tool_call(event["name"], event["args"])
            elif event["type"] == "tool.output":
                await renderer.on_tool_output(event["name"], event["output"])
    except Exception as e:
        logger.error(f"Error in message handling: {e}", exc_info=True)

        # Remove progress indicator if still showing
        try:
            await progress_msg.remove()
        except:
            pass

        # Determine error type and provide helpful guidance
        error_type = type(e).__name__
        error_msg = str(e)

        # Check for connection/timeout errors that need special handling
        is_connection_error = (
            "RemoteProtocolError" in error_type or
            "peer closed connection" in error_msg.lower() or
            "incomplete chunked read" in error_msg.lower() or
            "ConnectionResetError" in error_type or
            "ReadTimeout" in error_type
        )

        if is_connection_error:
            # User-friendly message for connection issues (known Databricks limitation)
            friendly_msg = """⚠️ **Response Too Large**

The analysis generated a response that is too large to display.

**Please try asking more specific questions, such as:**
- "How many rows and columns are in the file?"
- "Show me the first 10 rows"
- "What are the column names?"
- "Show me summary statistics for column X"
- "What are the unique values in the Status column?\""""

        elif "timeout" in error_msg.lower() or "timed out" in error_msg.lower():
            friendly_msg = "⚠️ **Request Timed Out**\n\n"
            friendly_msg += "The analysis is taking longer than expected.\n\n"
            friendly_msg += "**Suggestions:**\n"
            friendly_msg += "- Your query may be too complex. Try breaking it into smaller parts.\n"
            friendly_msg += "- Check if the data file is very large (try with a smaller sample).\n"

        elif "authentication" in error_msg.lower() or "token" in error_msg.lower():
            friendly_msg = "🔒 **Authentication Issue**\n\n"
            friendly_msg += "**Suggestions:**\n"
            friendly_msg += "- Your session may have expired. Try refreshing the page.\n"
            friendly_msg += "- Check that you have proper permissions to access the data.\n"

        elif "file" in error_msg.lower() or "path" in error_msg.lower():
            friendly_msg = "📁 **File Access Issue**\n\n"
            friendly_msg += "**Suggestions:**\n"
            friendly_msg += "- Make sure you've uploaded a file before querying.\n"
            friendly_msg += "- Check that the file format is supported (CSV).\n"
            friendly_msg += "- Verify the file path is correct.\n"

        elif "json" in error_msg.lower() or "parse" in error_msg.lower() or "not JSON serializable" in error_msg:
            friendly_msg = "📄 **Response Format Issue**\n\n"
            if "date is not JSON serializable" in error_msg:
                friendly_msg += "- The AI agent returned date values that need formatting.\n"
                friendly_msg += "- **Workaround:** Try asking the agent to return dates as strings.\n"
            else:
                friendly_msg += "- The AI response was malformed. Please try rephrasing your question.\n"
                friendly_msg += "- Try a simpler query to test the connection.\n"

        else:
            # Generic error with technical details hidden
            friendly_msg = "⚠️ **Something Went Wrong**\n\n"
            friendly_msg += "We encountered an unexpected issue while processing your request.\n\n"
            friendly_msg += "**Suggestions:**\n"
            friendly_msg += "- Try simplifying your query.\n"
            friendly_msg += "- Check that your data file is valid and accessible.\n"
            friendly_msg += "- Refresh the page and try again.\n"

        friendly_msg += "\n\n💡 **Need Help?** Contact your administrator if the problem persists."

        await cl.Message(content=friendly_msg).send()


@cl.action_callback("view_fullscreen")
async def on_view_fullscreen(action: cl.Action):
    """Handle view fullscreen action - auto-opens report in new tab"""
    url = action.payload.get("url")

    # Create HTML with a link that opens in new tab
    html_content = f'''
<div style="padding: 16px; background: #eff6ff; border-radius: 8px; border-left: 4px solid #3b82f6; margin: 12px 0;">
    <p style="margin: 0 0 12px 0; font-weight: 600; color: #1e40af;">🔍 Opening Fullscreen View</p>
    <a href="{url}" target="_blank" rel="noopener noreferrer"
       style="display: inline-block; padding: 10px 20px; background: #3b82f6; color: white;
              text-decoration: none; border-radius: 6px; font-weight: 600;">
        Click here to open in new tab →
    </a>
</div>
'''

    await cl.Message(
        content=html_content,
        author="System"
    ).send()


@cl.on_chat_resume
async def on_chat_resume(thread):
    identity = await ensure_identity()
    logger.info(f"Identity: {identity}")
    logger.info("Chat resumed")

    # Restore uploaded files from thread metadata
    if thread.get("metadata") and "uploaded_files" in thread["metadata"]:
        uploaded_files = thread["metadata"]["uploaded_files"]
        cl.user_session.set("uploaded_files", uploaded_files)
        logger.info(f"Restored {len(uploaded_files)} files from thread metadata")
        # Files are now silently available in the session for the agent to use