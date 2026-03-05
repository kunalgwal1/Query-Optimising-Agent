import logging
import os
import sqlglot
from sqlglot.errors import ParseError
from google.cloud import bigquery
from google.api_core.exceptions import GoogleAPICallError
from google.auth.exceptions import DefaultCredentialsError

logger = logging.getLogger(__name__)

# Error type returned to API: "syntax" | "forbidden"
def validate_query(query: str) -> tuple[str | None, str | None]:
    """
    Validates the query syntax and safety.

    Strategy:
    1. Safety Check: Ensure no DDL/DML (DELETE, DROP, etc.)
    2. Try BigQuery Dry Run (most accurate, requires credentials).
    3. If credentials are missing, fallback to SQLGlot (local parser).

    Returns:
        (None, None) if valid.
        (error_message, error_type) if invalid. error_type is "syntax" or "forbidden".
    """
    import re

    # 0. Safety Check (Rule-based)
    dangerous_keywords = ["DELETE", "DROP", "UPDATE", "INSERT", "ALTER", "TRUNCATE", "CREATE", "MERGE", "GRANT", "REVOKE"]
    upper_query = query.upper()

    for keyword in dangerous_keywords:
        if re.search(r'\b' + keyword + r'\b', upper_query):
            msg = f"Query contains forbidden keyword '{keyword}'."
            logger.warning(f"  [Safety] {msg}")
            return (msg, "forbidden")

    # 1. Try BigQuery Dry Run first
    try:
        if os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
            client = bigquery.Client()
            job_config = bigquery.QueryJobConfiguration(
                dry_run=True,
                use_query_cache=False
            )
            client.query(query, job_config=job_config)
            logger.info("  [BigQuery] Dry run validation successful")
            return (None, None)
        else:
            logger.info("  [BigQuery] No credentials found, skipping dry run.")

    except DefaultCredentialsError:
        logger.warning("  [BigQuery] Credentials not found (DefaultCredentialsError). Falling back to SQLGlot.")
    except GoogleAPICallError as e:
        err_msg = getattr(e, "message", None) or str(e)
        logger.warning(f"  [BigQuery] Validation failed: {err_msg}")
        return (err_msg or "BigQuery validation failed.", "syntax")
    except Exception as e:
        logger.warning(f"  [BigQuery] Dry run skipped due to error: {e}")

    # 2. Fallback to SQLGlot
    logger.info("  [SQLGlot] Attempting local validation...")
    try:
        sqlglot.transpile(query, read="bigquery")
        logger.info("  [SQLGlot] Validation successful")
        return (None, None)

    except ParseError as e:
        error_msg = str(e)
        if e.errors:
            first_error = e.errors[0]
            error_msg = f"Line {first_error.get('line', '?')}, col {first_error.get('col', '?')}: {first_error.get('description', 'Invalid syntax')}"
        logger.warning(f"  [SQLGlot] Validation failed: {error_msg}")
        return (error_msg, "syntax")

    except Exception as e:
        logger.error(f"  [SQLGlot] Unexpected error: {e}")
        return (str(e), "syntax")
