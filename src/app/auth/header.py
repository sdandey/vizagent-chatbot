import chainlit as cl
from config import settings
from typing import Dict, Optional
from utils.logging import logger
from auth.identity import OboTokenSource, Identity
import jwt
import datetime


if settings.enable_header_auth:
    @cl.header_auth_callback
    def auth_from_header(headers: Dict[str, str]) -> Optional[cl.User]:
        token = headers.get("x-forwarded-access-token")
        email = headers.get(
            "x-forwarded-email") or headers.get("x-forwarded-user")
        if token and email:
            logger.info(f"[AUTH] Header auth callback invoked for: {email}")

            # Decode and check token expiry
            decoded = jwt.decode(token, options={"verify_signature": False})
            exp = datetime.datetime.fromtimestamp(
                decoded["exp"], datetime.timezone.utc)
            time_left = (
                exp - datetime.datetime.now(datetime.timezone.utc)).total_seconds()

            # Reject expired tokens immediately
            if time_left <= 0:
                logger.error(f"[AUTH] Fresh token is already expired {abs(time_left)} seconds ago - rejecting")
                return None

            logger.info(
                f"[AUTH] Header auth success: {email}, {time_left:.0f} seconds left (expires at {exp.isoformat()})")

            # ALWAYS create fresh user with current token
            # Even if a session exists, Chainlit will update it with this fresh data
            user = cl.User(
                identifier=email,
                metadata={"auth_type": "obo", "obo_token": token,
                          "obo_token_expiry": exp.isoformat(), "headers": dict(headers),
                          "token_refreshed_at": datetime.datetime.now(datetime.timezone.utc).isoformat()},
                display_name=email.split("@")[0],
                email=email,
                provider="obo"
            )

            logger.info(f"[AUTH] Returning fresh user object - Chainlit will update/create session")
            return user

        logger.warning(
            "[AUTH] Header auth failed — no OBO headers found in request")
        return None  # No fallback inside Databricks app

else:
    logger.info("Not running on Databricks — skipping header auth")
