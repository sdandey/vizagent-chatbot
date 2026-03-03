"""
File upload service for Databricks Volumes.
Handles uploading user files to Unity Catalog volumes with user isolation.
"""

from databricks.sdk import WorkspaceClient
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime
import pandas as pd
import re
import csv
import io
from utils.logging import logger


class FileValidationError(Exception):
    """Custom exception for file validation errors with user-friendly messages."""
    pass


class VolumesUploader:
    """
    Manages file uploads to Databricks Volumes with user isolation.
    Files are organized by user email: /Volumes/{catalog}/{schema}/{volume}/{user_id}/
    """

    # File validation constants
    MAX_FILE_SIZE = 1024 * 1024 * 1024  # 1 GB in bytes
    ALLOWED_EXTENSIONS = {'.csv', '.xlsx', '.xls', '.json', '.parquet'}

    def __init__(self, base_path: str):
        """
        Initialize the uploader with base volumes path.

        Args:
            base_path: Base path like "/Volumes/main/bi_agent/user_uploads"
        """
        self.base_path = base_path.rstrip("/")

    def get_client(self, identity=None) -> WorkspaceClient:
        """
        Create WorkspaceClient with appropriate authentication.

        Args:
            identity: Optional Identity object with token_source for OBO auth

        Returns:
            WorkspaceClient configured for the user's authentication
        """
        if identity and identity.auth_type == "obo":
            # Use OBO token for user-specific permissions
            token = identity.token_source.bearer_token()
            if not token:
                raise ValueError("No OBO token available")

            # Get host from environment (automatically set by Databricks Apps)
            import os
            host = os.environ.get('DATABRICKS_HOST')

            logger.info(f"[VOLUMES] Creating WorkspaceClient with OBO token for {identity.email}")

            # CRITICAL: Temporarily unset M2M env vars to force token-only auth
            # The SDK ignores auth_type if it finds CLIENT_ID/SECRET in environment
            old_client_id = os.environ.pop('DATABRICKS_CLIENT_ID', None)
            old_client_secret = os.environ.pop('DATABRICKS_CLIENT_SECRET', None)

            try:
                # Create client with ONLY token auth - no M2M credentials available
                client = WorkspaceClient(host=host, token=token)
                logger.info(f"[VOLUMES] WorkspaceClient created successfully with OBO token")
                return client
            finally:
                # Restore environment variables for other uses
                if old_client_id:
                    os.environ['DATABRICKS_CLIENT_ID'] = old_client_id
                if old_client_secret:
                    os.environ['DATABRICKS_CLIENT_SECRET'] = old_client_secret
        else:
            # Fall back to default authentication (PAT or env vars)
            logger.info("[VOLUMES] Creating WorkspaceClient with default auth")
            return WorkspaceClient()

    def _sanitize_user_id(self, user_id: str) -> str:
        """
        Sanitize user ID for use in file paths.
        Converts email to safe directory name.

        Example: john.doe@company.com -> john_doe_company_com
        """
        # Replace special characters with underscores
        safe_id = re.sub(r'[^a-zA-Z0-9_-]', '_', user_id)
        # Remove consecutive underscores
        safe_id = re.sub(r'_+', '_', safe_id)
        # Remove leading/trailing underscores
        safe_id = safe_id.strip('_')
        return safe_id.lower()

    def _sanitize_filename(self, filename: str) -> str:
        """
        Sanitize filename to prevent path traversal and special characters.
        Preserves extension.
        """
        # Get extension
        path = Path(filename)
        name = path.stem
        ext = path.suffix

        # Remove dangerous characters
        safe_name = re.sub(r'[^a-zA-Z0-9_-]', '_', name)
        safe_name = re.sub(r'_+', '_', safe_name).strip('_')

        return f"{safe_name}{ext}".lower()

    def _validate_file(self, content: bytes, filename: str) -> None:
        """
        Validate file size and format.

        Args:
            content: File content as bytes
            filename: Original filename

        Raises:
            FileValidationError: If validation fails with user-friendly message
        """
        # Check file size
        file_size = len(content)
        if file_size == 0:
            raise FileValidationError(
                "❌ **Empty File**\n\n"
                "The uploaded file is empty. Please upload a file with content."
            )

        if file_size > self.MAX_FILE_SIZE:
            size_mb = file_size / (1024 * 1024)
            max_mb = self.MAX_FILE_SIZE / (1024 * 1024)
            raise FileValidationError(
                f"❌ **File Too Large**\n\n"
                f"File size: {size_mb:.1f} MB\n"
                f"Maximum allowed: {max_mb:.0f} MB\n\n"
                f"**Suggestion:** Try uploading a smaller file or sample of your data."
            )

        # Check file extension
        ext = Path(filename).suffix.lower()
        if ext not in self.ALLOWED_EXTENSIONS:
            allowed_list = ", ".join(sorted(self.ALLOWED_EXTENSIONS))
            raise FileValidationError(
                f"❌ **Unsupported File Format**\n\n"
                f"File extension: `{ext}`\n"
                f"Allowed formats: {allowed_list}\n\n"
                f"**Suggestion:** Convert your file to CSV, Excel, JSON, or Parquet format."
            )

        # Validate CSV structure if it's a CSV file
        if ext == '.csv':
            self._validate_csv_structure(content, filename)

    def _validate_csv_structure(self, content: bytes, filename: str) -> None:
        """
        Validate CSV file has proper structure.

        Args:
            content: File content as bytes
            filename: Original filename

        Raises:
            FileValidationError: If CSV is malformed
        """
        try:
            # Try to read first few rows to validate structure
            text_content = content.decode('utf-8', errors='replace')
            csv_reader = csv.reader(io.StringIO(text_content))

            # Read header
            try:
                header = next(csv_reader)
            except StopIteration:
                raise FileValidationError(
                    "❌ **Invalid CSV File**\n\n"
                    "The CSV file has no header row.\n\n"
                    "**Suggestion:** Ensure your CSV file has a header row with column names."
                )

            if len(header) == 0:
                raise FileValidationError(
                    "❌ **Invalid CSV File**\n\n"
                    "The CSV header is empty.\n\n"
                    "**Suggestion:** Ensure your CSV file has column names in the first row."
                )

            # Check for duplicate column names
            if len(header) != len(set(header)):
                raise FileValidationError(
                    "❌ **Invalid CSV File**\n\n"
                    "The CSV file has duplicate column names.\n\n"
                    "**Suggestion:** Ensure all column names are unique."
                )

            # Try to read at least one data row
            row_count = 0
            for row in csv_reader:
                row_count += 1
                if row_count >= 1:
                    break

            if row_count == 0:
                raise FileValidationError(
                    "❌ **Invalid CSV File**\n\n"
                    "The CSV file has no data rows (only header).\n\n"
                    "**Suggestion:** Ensure your CSV file contains data rows."
                )

            logger.info(f"CSV validation successful for {filename}: {len(header)} columns")

        except UnicodeDecodeError:
            raise FileValidationError(
                "❌ **Invalid CSV Encoding**\n\n"
                "The CSV file has invalid character encoding.\n\n"
                "**Suggestion:** Save your CSV file with UTF-8 encoding."
            )
        except csv.Error as e:
            raise FileValidationError(
                f"❌ **Invalid CSV Format**\n\n"
                f"Error: {str(e)}\n\n"
                f"**Suggestion:** Check that your CSV file is properly formatted with consistent delimiters."
            )

    def get_user_path(self, user_id: str) -> str:
        """Get the volumes path for a specific user."""
        safe_user = self._sanitize_user_id(user_id)
        return f"{self.base_path}/{safe_user}"

    def upload_csv(
        self,
        local_path: str,
        file_name: str,
        user_id: str,
        identity=None
    ) -> Dict:
        """
        Upload a CSV file to Databricks Volumes and return metadata.

        Args:
            local_path: Local path to the file
            file_name: Original filename
            user_id: User identifier (typically email)
            identity: Optional Identity object for OBO authentication

        Returns:
            Dict with metadata: name, volume_path, rows, columns, size, uploaded_at
        """
        try:
            # Sanitize names
            safe_filename = self._sanitize_filename(file_name)
            user_path = self.get_user_path(user_id)
            volume_path = f"{user_path}/{safe_filename}"

            logger.info(f"Uploading {file_name} to {volume_path}")

            # Read file content - handle both file paths and file-like objects
            if isinstance(local_path, (str, Path)):
                # It's a file path
                with open(local_path, 'rb') as f:
                    content = f.read()
            elif hasattr(local_path, 'read'):
                # It's a file-like object (BytesIO, etc.)
                if hasattr(local_path, 'seek'):
                    local_path.seek(0)  # Reset position
                content = local_path.read()
                if isinstance(content, str):
                    content = content.encode('utf-8')
            else:
                raise ValueError(f"Unsupported local_path type: {type(local_path)}")

            # Validate file before upload
            self._validate_file(content, file_name)

            # Upload to Volumes using Files API with user's authentication
            # Note: This creates the directory structure automatically
            client = self.get_client(identity)
            client.files.upload(volume_path, content, overwrite=True)

            metadata = {
                "name": file_name,
                "safe_name": safe_filename,
                "volume_path": volume_path,
                "size": len(content),
                "uploaded_at": datetime.utcnow().isoformat(),
                "user_id": user_id
            }

            logger.info(f"Successfully uploaded {file_name}: {len(content)} bytes to {volume_path}")
            return metadata

        except Exception as e:
            logger.error(f"Failed to upload {file_name}: {e}")
            raise

    def upload_file(
        self,
        local_path: str,
        file_name: str,
        user_id: str,
        file_type: str = "unknown",
        identity=None
    ) -> Dict:
        """
        Upload any file type to Databricks Volumes.

        Args:
            local_path: Local path to the file
            file_name: Original filename
            user_id: User identifier
            file_type: File type/mime type
            identity: Optional Identity object for OBO authentication

        Returns:
            Dict with metadata
        """
        try:
            safe_filename = self._sanitize_filename(file_name)
            user_path = self.get_user_path(user_id)
            volume_path = f"{user_path}/{safe_filename}"

            logger.info(f"Uploading {file_name} ({file_type}) to {volume_path}")

            # Read file content - handle both file paths and file-like objects
            if isinstance(local_path, (str, Path)):
                # It's a file path
                with open(local_path, 'rb') as f:
                    content = f.read()
            elif hasattr(local_path, 'read'):
                # It's a file-like object (BytesIO, etc.)
                if hasattr(local_path, 'seek'):
                    local_path.seek(0)  # Reset position
                content = local_path.read()
                if isinstance(content, str):
                    content = content.encode('utf-8')
            else:
                raise ValueError(f"Unsupported local_path type: {type(local_path)}")

            # Validate file before upload
            self._validate_file(content, file_name)

            # Upload to Volumes with user's authentication
            client = self.get_client(identity)
            client.files.upload(volume_path, content, overwrite=True)

            metadata = {
                "name": file_name,
                "safe_name": safe_filename,
                "volume_path": volume_path,
                "size": len(content),
                "file_type": file_type,
                "uploaded_at": datetime.utcnow().isoformat(),
                "user_id": user_id
            }

            logger.info(f"Successfully uploaded {file_name}: {len(content)} bytes")
            return metadata

        except Exception as e:
            logger.error(f"Failed to upload {file_name}: {e}")
            raise

    def list_user_files(self, user_id: str) -> List[Dict]:
        """
        List all files for a specific user.

        Args:
            user_id: User identifier

        Returns:
            List of file metadata dictionaries
        """
        try:
            user_path = self.get_user_path(user_id)

            # List files in user directory
            files = []
            try:
                file_infos = self.client.files.list_directory_contents(user_path)
                for file_info in file_infos:
                    if not file_info.is_directory:
                        files.append({
                            "name": file_info.name,
                            "path": file_info.path,
                            "size": file_info.file_size,
                            "modified_at": file_info.modification_time
                        })
            except Exception as e:
                # Directory might not exist yet
                logger.info(f"No files found for user {user_id}: {e}")

            return files

        except Exception as e:
            logger.error(f"Failed to list files for {user_id}: {e}")
            return []

    def delete_file(self, file_name: str, user_id: str) -> bool:
        """
        Delete a file from user's volumes directory.

        Args:
            file_name: Name of file to delete
            user_id: User identifier

        Returns:
            True if successful, False otherwise
        """
        try:
            safe_filename = self._sanitize_filename(file_name)
            user_path = self.get_user_path(user_id)
            volume_path = f"{user_path}/{safe_filename}"

            logger.info(f"Deleting {volume_path}")
            self.client.files.delete(volume_path)

            logger.info(f"Successfully deleted {file_name}")
            return True

        except Exception as e:
            logger.error(f"Failed to delete {file_name}: {e}")
            return False

    def get_file_path(self, file_name: str, user_id: str) -> str:
        """
        Get the full volumes path for a file.

        Args:
            file_name: Name of the file
            user_id: User identifier

        Returns:
            Full volumes path
        """
        safe_filename = self._sanitize_filename(file_name)
        user_path = self.get_user_path(user_id)
        return f"{user_path}/{safe_filename}"
