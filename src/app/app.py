# Fix for Windows: psycopg (async PostgreSQL driver) requires WindowsSelectorEventLoopPolicy
# This must be set BEFORE any asyncio operations (including chainlit import)
import sys
import asyncio
if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import chainlit as cl
import logging
from typing import Optional, Dict
from data import layer
from auth import header, password_auth
import routes

# Middleware removed - not needed since header_auth_callback handles fresh tokens
# The header_auth_callback in auth/header.py receives fresh headers on every request
