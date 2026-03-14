# from __future__ import annotations

# import os
# from contextlib import asynccontextmanager
# from typing import Any, Dict

# import uvicorn
# from fastapi import FastAPI
# from fastapi.middleware.cors import CORSMiddleware
# from fastapi.openapi.utils import get_openapi
# from fastapi.staticfiles import StaticFiles

# from app.configurations.config import settings
# from app.configurations.logging_config import configure_root_logging, logger

# # -----------------------------------------------------------------------------
# # Optional scheduler integration
# # -----------------------------------------------------------------------------
# # This keeps main.py lightweight. If scheduler.py is not fully implemented yet,
# # the application will still start normally.
# # -----------------------------------------------------------------------------
# try:
#     from app.scheduler import shutdown_scheduler, start_scheduler
# except Exception:  # pragma: no cover
#     start_scheduler = None
#     shutdown_scheduler = None


# # -----------------------------------------------------------------------------
# # Router imports
# # -----------------------------------------------------------------------------
# # Import only the routers that belong to the current cooperative project
# # structure.
# # -----------------------------------------------------------------------------
# from app.routes.auth_routes import router as auth_router
# from app.routes.user_routes import router as user_router
# from app.routes.role_routes import router as role_router

# from app.routes.cooperative_program_routes import router as cooperative_program_router
# from app.routes.cooperative_contributor_routes import router as cooperative_contributor_router
# from app.routes.bank_routes import router as bank_router
# from app.routes.currency_routes import router as currency_router
# # from app.routes.cooperative_contribution_routes import router as cooperative_contribution_router
# # from app.routes.cooperative_loan_routes import router as cooperative_loan_router
# # from app.routes.cooperative_withdrawal_routes import router as cooperative_withdrawal_router
# # from app.routes.cooperative_expense_routes import router as cooperative_expense_router
# # from app.routes.cooperative_income_routes import router as cooperative_income_router
# # from app.routes.cooperative_dividend_routes import router as cooperative_dividend_router
# # from app.routes.cooperative_profit_distribution_routes import (
# #     router as cooperative_profit_distribution_router,
# # )
# # from app.routes.cooperative_notification_routes import router as cooperative_notification_router
# # from app.routes.cooperative_request_routes import router as cooperative_request_router


# # -----------------------------------------------------------------------------
# # Logging bootstrap
# # -----------------------------------------------------------------------------
# configure_root_logging()
# logger.info("Starting Cooperative App...")


# # -----------------------------------------------------------------------------
# # Environment-driven runtime settings
# # -----------------------------------------------------------------------------
# APP_TIMEZONE = settings.APP_TIMEZONE
# API_PREFIX = settings.API_V1_PREFIX

# # Whether scheduler should run inside this process.
# # Recommended:
# # - API web process: false
# # - Dedicated scheduler worker: true
# SCHEDULER_ENABLED = settings.ENABLE_SCHEDULER

# # Static uploads directory
# UPLOADS_DIR = os.getenv("UPLOADS_DIR", "uploads")

# # Uvicorn launch configuration
# UVICORN_HOST = os.getenv("UVICORN_HOST", "0.0.0.0")
# UVICORN_PORT = int(os.getenv("UVICORN_PORT", "8000"))
# UVICORN_RELOAD = os.getenv("UVICORN_RELOAD", "true").strip().lower() in {"1", "true", "yes"}

# # CORS origins
# ALLOW_ORIGINS = settings.BACKEND_CORS_ORIGINS or ["*"]


# # -----------------------------------------------------------------------------
# # Lifespan
# # -----------------------------------------------------------------------------
# @asynccontextmanager
# async def lifespan(app: FastAPI):
#     """
#     FastAPI lifespan hook.

#     Purpose:
#     - optionally starts the scheduler in this process
#     - ensures clean shutdown logging
#     - keeps main.py free of direct job definitions

#     Best practice:
#     - API process: ENABLE_SCHEDULER=false
#     - scheduler worker: ENABLE_SCHEDULER=true
#     """
#     logger.info(
#         "[lifespan] Starting app lifespan. timezone=%s scheduler_enabled=%s",
#         APP_TIMEZONE,
#         SCHEDULER_ENABLED,
#     )

#     if SCHEDULER_ENABLED and start_scheduler:
#         try:
#             start_scheduler()
#             logger.info("[lifespan] Scheduler started successfully.")
#         except Exception as exc:  # pragma: no cover
#             logger.exception("[lifespan] Failed to start scheduler: %s", exc)

#     try:
#         yield
#     finally:
#         if SCHEDULER_ENABLED and shutdown_scheduler:
#             try:
#                 shutdown_scheduler()
#                 logger.info("[lifespan] Scheduler shut down successfully.")
#             except Exception as exc:  # pragma: no cover
#                 logger.exception("[lifespan] Failed to shut down scheduler: %s", exc)

#         logger.info("[lifespan] App shutdown complete.")


# # -----------------------------------------------------------------------------
# # FastAPI application
# # -----------------------------------------------------------------------------
# app = FastAPI(
#     title=settings.APP_NAME,
#     version=settings.APP_VERSION,
#     description=(
#         "APIs for managing cooperative programs, contributors, contributions, "
#         "loans, withdrawals, notifications, and related workflows."
#     ),
#     debug=settings.APP_DEBUG,
#     lifespan=lifespan,
# )


# # -----------------------------------------------------------------------------
# # Static files
# # -----------------------------------------------------------------------------
# # Only mount uploads if the directory exists, so startup doesn't fail in clean
# # environments.
# # -----------------------------------------------------------------------------
# if os.path.isdir(UPLOADS_DIR):
#     app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")
#     logger.info("Mounted uploads directory at '/uploads' from '%s'.", UPLOADS_DIR)
# else:
#     logger.warning(
#         "Uploads directory '%s' not found. Skipping StaticFiles mount.",
#         UPLOADS_DIR,
#     )


# # -----------------------------------------------------------------------------
# # Middleware
# # -----------------------------------------------------------------------------
# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=ALLOW_ORIGINS,
#     allow_credentials=True,
#     allow_methods=["*"],
#     allow_headers=["*"],
# )


# # -----------------------------------------------------------------------------
# # Root / health endpoints
# # -----------------------------------------------------------------------------
# @app.get("/", tags=["Root"])
# async def read_root() -> Dict[str, Any]:
#     """
#     Basic root endpoint exposing app metadata.
#     """
#     return {
#         "message": "Welcome to the Cooperative App APIs!",
#         "app_name": app.title,
#         "version": app.version,
#         "environment": settings.APP_ENV,
#         "timezone": APP_TIMEZONE,
#         "scheduler_enabled_in_this_process": SCHEDULER_ENABLED,
#     }


# @app.get("/health", tags=["Health"])
# async def health_check() -> Dict[str, str]:
#     """
#     Lightweight health endpoint for load balancers, uptime checks, and probes.
#     """
#     return {"status": "ok"}


# # -----------------------------------------------------------------------------
# # Router registration
# # -----------------------------------------------------------------------------
# # Core identity / access
# app.include_router(auth_router, prefix=API_PREFIX, tags=["Authentication"])
# app.include_router(user_router, prefix=API_PREFIX, tags=["Users"])
# app.include_router(role_router, prefix=API_PREFIX, tags=["Roles"])
# #Lookups
# app.include_router(bank_router, prefix=API_PREFIX,tags=["Banks"])
# app.include_router(currency_router, prefix=API_PREFIX, tags=["Currency"])
# # Cooperative domain
# app.include_router(cooperative_program_router, prefix=API_PREFIX, tags=["Cooperative: Programs"])
# app.include_router(cooperative_contributor_router, prefix=API_PREFIX, tags=["Cooperative: Contributors"])

# # app.include_router(cooperative_contribution_router, prefix=API_PREFIX, tags=["Cooperative: Contributions"])
# # app.include_router(cooperative_loan_router, prefix=API_PREFIX, tags=["Cooperative: Loans"])
# # app.include_router(cooperative_withdrawal_router, prefix=API_PREFIX, tags=["Cooperative: Withdrawals"])
# # app.include_router(cooperative_expense_router, prefix=API_PREFIX, tags=["Cooperative: Expenses"])
# # app.include_router(cooperative_income_router, prefix=API_PREFIX, tags=["Cooperative: Income"])
# # app.include_router(cooperative_dividend_router, prefix=API_PREFIX, tags=["Cooperative: Dividends"])
# # app.include_router(
# #     cooperative_profit_distribution_router,
# #     prefix=API_PREFIX,
# #     tags=["Cooperative: Profit Distribution"],
# # )
# # app.include_router(cooperative_notification_router, prefix=API_PREFIX, tags=["Cooperative: Notifications"])
# # app.include_router(cooperative_request_router, prefix=API_PREFIX, tags=["Cooperative: Requests"])


# # -----------------------------------------------------------------------------
# # OpenAPI customization
# # -----------------------------------------------------------------------------
# def custom_openapi():
#     """
#     Generate and cache a custom OpenAPI schema.

#     Why customize?
#     - ensures consistent application branding in Swagger/OpenAPI docs
#     - defines the OAuth2 password flow token URL explicitly
#     - avoids regenerating schema on every request
#     """
#     if app.openapi_schema:
#         return app.openapi_schema

#     try:
#         openapi_schema = get_openapi(
#             title=settings.APP_NAME,
#             version=settings.APP_VERSION,
#             description=app.description,
#             routes=app.routes,
#         )

#         openapi_schema.setdefault("components", {})
#         openapi_schema["components"].setdefault("securitySchemes", {})
#         openapi_schema["components"]["securitySchemes"]["OAuth2PasswordBearer"] = {
#             "type": "oauth2",
#             "flows": {
#                 "password": {
#                     "tokenUrl": f"{API_PREFIX}/auth/login",
#                     "scopes": {},
#                 }
#             },
#         }

#         app.openapi_schema = openapi_schema
#         return app.openapi_schema

#     except Exception as exc:  # pragma: no cover
#         logger.exception("Failed to generate custom OpenAPI schema: %s", exc)
#         return get_openapi(
#             title=settings.APP_NAME,
#             version=settings.APP_VERSION,
#             description=app.description,
#             routes=app.routes,
#         )


# app.openapi = custom_openapi


# # -----------------------------------------------------------------------------
# # Local development entrypoint
# # -----------------------------------------------------------------------------
# if __name__ == "__main__":
#     logger.info(
#         "Starting Uvicorn server on %s:%s (reload=%s)",
#         UVICORN_HOST,
#         UVICORN_PORT,
#         UVICORN_RELOAD,
#     )
#     uvicorn.run(
#         "app.main:app",
#         host=UVICORN_HOST,
#         port=UVICORN_PORT,
#         reload=UVICORN_RELOAD,
#     )





#app/main.py
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any, Dict

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.staticfiles import StaticFiles

from app.configurations.config import settings
from app.configurations.logging_config import configure_root_logging, logger

# -----------------------------------------------------------------------------
# Optional scheduler integration
# -----------------------------------------------------------------------------
# This keeps main.py lightweight. If scheduler.py is not fully implemented yet,
# the application will still start normally.
# -----------------------------------------------------------------------------
try:
    from app.scheduler import shutdown_scheduler, start_scheduler
except Exception:  # pragma: no cover
    start_scheduler = None
    shutdown_scheduler = None


# -----------------------------------------------------------------------------
# Router imports
# -----------------------------------------------------------------------------
# Import only the routers that belong to the current cooperative project
# structure.
# -----------------------------------------------------------------------------
from app.routes.auth_routes import router as auth_router
from app.routes.user_routes import router as user_router
from app.routes.role_routes import router as role_router
from app.routes.cooperative_program_routes import router as cooperative_program_router
from app.routes.cooperative_contributor_routes import router as cooperative_contributor_router
from app.routes.bank_routes import router as bank_router
from app.routes.currency_routes import router as currency_router
from app.routes.cooperative_expense_category_routes import router as cooperative_expense_category_router
from app.routes.cooperative_expense_routes import router as cooperative_expense_router
from app.routes.cooperative_loan_type_routes import router as cooperative_loan_type_router

from app.routes.cooperative_contribution_routes import router as cooperative_contribution_router
from app.routes.cooperative_loan_routes import router as cooperative_loan_router
from app.routes.cooperative_withdrawal_routes import router as cooperative_withdrawal_router
# from app.routes.cooperative_expense_routes import router as cooperative_expense_router
# from app.routes.cooperative_income_routes import router as cooperative_income_router
from app.routes.cooperative_dividend_routes import router as cooperative_dividend_router
# from app.routes.cooperative_profit_distribution_routes import (
#     router as cooperative_profit_distribution_router,
# )
# from app.routes.cooperative_notification_routes import router as cooperative_notification_router
from app.routes.cooperative_request_routes import router as cooperative_request_router
from app.routes.cooperative_income_transaction_routes import router as cooperative_income_transaction_router
from app.routes.cooperative_report_routes import router as cooperative_report_router
from app.routes.cooperative_profit_distribution_routes import router as cooperative_profit_distribution_router
from app.routes.cooperative_request_routes import router as cooperative_request_router
# -----------------------------------------------------------------------------
# Logging bootstrap
# -----------------------------------------------------------------------------
configure_root_logging()
logger.info("Starting Cooperative App...")


# -----------------------------------------------------------------------------
# Environment-driven runtime settings
# -----------------------------------------------------------------------------
APP_TIMEZONE = settings.APP_TIMEZONE
API_PREFIX = settings.API_V1_PREFIX

# Whether scheduler should run inside this process.
# Recommended:
# - API web process: false
# - Dedicated scheduler worker: true
SCHEDULER_ENABLED = settings.ENABLE_SCHEDULER

# Static uploads directory
UPLOADS_DIR = os.getenv("UPLOADS_DIR", "uploads")

# Uvicorn launch configuration
UVICORN_HOST = os.getenv("UVICORN_HOST", "0.0.0.0")
UVICORN_PORT = int(os.getenv("UVICORN_PORT", "8005"))
UVICORN_RELOAD = os.getenv("UVICORN_RELOAD", "true").strip().lower() in {
    "1",
    "true",
    "yes",
}

# CORS origins
ALLOW_ORIGINS = settings.BACKEND_CORS_ORIGINS or ["*"]


# -----------------------------------------------------------------------------
# Lifespan
# -----------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan hook.

    Purpose:
    - optionally starts the scheduler in this process
    - ensures clean shutdown logging
    - keeps main.py free of direct job definitions

    Best practice:
    - API process: ENABLE_SCHEDULER=false
    - scheduler worker: ENABLE_SCHEDULER=true
    """
    logger.info(
        "[lifespan] Starting app lifespan. timezone=%s scheduler_enabled=%s",
        APP_TIMEZONE,
        SCHEDULER_ENABLED,
    )

    if SCHEDULER_ENABLED and start_scheduler:
        try:
            start_scheduler()
            logger.info("[lifespan] Scheduler started successfully.")
        except Exception as exc:  # pragma: no cover
            logger.exception("[lifespan] Failed to start scheduler: %s", exc)

    try:
        yield
    finally:
        if SCHEDULER_ENABLED and shutdown_scheduler:
            try:
                shutdown_scheduler()
                logger.info("[lifespan] Scheduler shut down successfully.")
            except Exception as exc:  # pragma: no cover
                logger.exception("[lifespan] Failed to shut down scheduler: %s", exc)

        logger.info("[lifespan] App shutdown complete.")


# -----------------------------------------------------------------------------
# FastAPI application
# -----------------------------------------------------------------------------
base_description = (
    "APIs for managing cooperative programs, contributors, contributions, "
    "loans, withdrawals, notifications, and related workflows."
)

auth_flow_description = f"""
Authentication flow
-------------------
This application uses a **2-step OTP authentication flow** instead of a classic
OAuth2 password grant.

1. Call `POST {API_PREFIX}/auth/login` with identifier and password.
2. The API returns a `challenge_id` and sends an OTP to the user.
3. Call `POST {API_PREFIX}/auth/verify-otp` with this JSON payload:

```json
{{
  "challenge_id": 1,
  "otp": "483901"
}}
The API returns:

access_token

refresh_token

token_type = "bearer"

Use the returned access token in the Swagger Authorize dialog as:
Bearer <access_token>

Important

The Swagger Authorize button does not submit the OTP JSON body directly.
It is only used to attach the bearer access token returned after successful OTP
verification.
""".strip()

app = FastAPI(
title=settings.APP_NAME,
version=settings.APP_VERSION,
description=f"{base_description}\n\n{auth_flow_description}",
debug=settings.APP_DEBUG,
lifespan=lifespan,
)

#-----------------------------------------------------------------------------
#Static files
#-----------------------------------------------------------------------------
#Only mount uploads if the directory exists, so startup doesn't fail in clean
#environments.
#-----------------------------------------------------------------------------

if os.path.isdir(UPLOADS_DIR):
    app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")
    logger.info("Mounted uploads directory at '/uploads' from '%s'.", UPLOADS_DIR)
else:
    logger.warning(
    "Uploads directory '%s' not found. Skipping StaticFiles mount.",
    UPLOADS_DIR,
    )

#-----------------------------------------------------------------------------
#Middleware
#-----------------------------------------------------------------------------

app.add_middleware(
CORSMiddleware,
allow_origins=ALLOW_ORIGINS,
allow_credentials=True,
allow_methods=[""],
allow_headers=[""],
)

#-----------------------------------------------------------------------------
#Root / health endpoints
#-----------------------------------------------------------------------------

@app.get("/", tags=["Root"])
async def read_root() -> Dict[str, Any]:
    """
    Basic root endpoint exposing app metadata.
    """
    return {
    "message": "Welcome to the Cooperative App APIs!",
    "app_name": app.title,
    "version": app.version,
    "environment": settings.APP_ENV,
    "timezone": APP_TIMEZONE,
    "scheduler_enabled_in_this_process": SCHEDULER_ENABLED,
    }

@app.get("/health", tags=["Health"])
async def health_check() -> Dict[str, str]:

    '''
    Lightweight health endpoint for load balancers, uptime checks, and probes.

        '''
    return {"status": "ok"}

#-----------------------------------------------------------------------------
#Router registration
#-----------------------------------------------------------------------------
#Core identity / access

app.include_router(auth_router, prefix=API_PREFIX, tags=["Authentication"])
app.include_router(user_router, prefix=API_PREFIX, tags=["Users"])
app.include_router(role_router, prefix=API_PREFIX, tags=["Roles"])

#Lookups

app.include_router(bank_router, prefix=API_PREFIX, tags=["Banks"])
app.include_router(currency_router, prefix=API_PREFIX, tags=["Currencies"])
app.include_router(cooperative_expense_category_router, prefix=API_PREFIX, tags=["Cooperative: Expense Categories"])
app.include_router(cooperative_expense_router, prefix=API_PREFIX, tags=["Cooperative: Expense"])
app.include_router(cooperative_request_router, prefix=API_PREFIX, tags=["Cooperative: Requests / Workflow"])
app.include_router(cooperative_expense_category_router,prefix=API_PREFIX,tags=['Cooperative: Expense Categories'])
app.include_router(cooperative_loan_type_router,prefix=API_PREFIX,tags=['Cooperative: Loan Types'])
app.include_router(cooperative_loan_router,prefix=API_PREFIX,tags=['Cooperative: Loans'])

#Cooperative domain

app.include_router(cooperative_program_router,prefix=API_PREFIX,tags=["Cooperative: Programs"])
app.include_router(cooperative_contributor_router,prefix=API_PREFIX,tags=["Cooperative: Contributors"],)
app.include_router(cooperative_contribution_router, prefix=API_PREFIX, tags=["Cooperative: Contributions"])
app.include_router(cooperative_income_transaction_router, prefix=API_PREFIX, tags=["Cooperative: Income Transactions"])
app.include_router(cooperative_report_router, prefix=API_PREFIX, tags=["Cooperative: Reports"])
app.include_router(cooperative_profit_distribution_router, prefix=API_PREFIX, tags=["Cooperative: Profit Distributions"])
app.include_router(cooperative_request_router, prefix=API_PREFIX, tags=["Cooperative: Requests"])

def _replace_operation_security_scheme(
    schema: Dict[str, Any],
    old_name: str,
    new_name: str,
) -> None:
    """
    Replace operation-level OpenAPI security references from one scheme name to another.

    Purpose
    -------
    FastAPI may generate protected endpoints with operation-level security
    requirements such as:

        [{"OAuth2PasswordBearer": []}]

    This helper rewrites those requirements to:

        [{"BearerAuth": []}]

    so secured endpoints are documented as requiring a JWT bearer token.

    Notes
    -----
    - Only operation-level security is modified here.
    - Public endpoints are not forced to become secured.
    - The schema is modified in place.
    """
    if not isinstance(schema, dict):
        logger.warning(
            "OpenAPI schema is not a dictionary. Cannot replace '%s' with '%s'.",
            old_name,
            new_name,
        )
        return

    if not old_name or not new_name:
        logger.warning(
            "Security scheme replacement skipped because old_name='%s' or new_name='%s' is invalid.",
            old_name,
            new_name,
        )
        return

    paths = schema.get("paths")
    if not isinstance(paths, dict):
        logger.warning(
            "OpenAPI schema does not contain a valid 'paths' object. Cannot replace '%s' with '%s'.",
            old_name,
            new_name,
        )
        return

    valid_http_methods = {
        "get",
        "post",
        "put",
        "patch",
        "delete",
        "options",
        "head",
        "trace",
    }

    replacements_made = 0

    for path, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue

        for method_name, operation in path_item.items():
            if method_name.lower() not in valid_http_methods:
                continue
            if not isinstance(operation, dict):
                continue

            security = operation.get("security")
            if security is None:
                continue

            if not isinstance(security, list):
                logger.warning(
                    "Skipping invalid 'security' definition for %s %s because it is not a list.",
                    method_name.upper(),
                    path,
                )
                continue

            updated_security = []
            seen_signatures = set()
            operation_changed = False

            for requirement in security:
                if not isinstance(requirement, dict):
                    updated_security.append(requirement)
                    continue

                new_requirement = dict(requirement)

                if old_name in new_requirement:
                    scopes = new_requirement.pop(old_name, [])
                    if not isinstance(scopes, list):
                        scopes = []

                    existing_new_scopes = new_requirement.get(new_name, [])
                    if not isinstance(existing_new_scopes, list):
                        existing_new_scopes = []

                    new_requirement[new_name] = existing_new_scopes or scopes
                    operation_changed = True

                try:
                    signature = tuple(
                        sorted(
                            (
                                key,
                                tuple(value) if isinstance(value, list) else value,
                            )
                            for key, value in new_requirement.items()
                        )
                    )
                except TypeError:
                    updated_security.append(new_requirement)
                    continue

                if signature not in seen_signatures:
                    seen_signatures.add(signature)
                    updated_security.append(new_requirement)

            if operation_changed:
                operation["security"] = updated_security
                replacements_made += 1

    logger.info(
        "Replaced operation-level security scheme '%s' with '%s' in %d OpenAPI operation(s).",
        old_name,
        new_name,
        replacements_made,
    )


def _patch_verify_otp_endpoint(schema: Dict[str, Any]) -> None:
    """
    Patch the OpenAPI docs for the OTP verification endpoint.

    `/auth/verify-otp` is a public endpoint. It accepts OTP payload in the JSON
    request body and returns JWT tokens. The docs must make it explicit that the
    returned `access_token` is what must be used for secured endpoints.

    Important
    ---------
    Swagger UI does not automatically copy the returned access token into the
    Authorize dialog. The user must copy the token manually.
    """
    verify_otp_path = f"{API_PREFIX}/auth/verify-otp"
    paths = schema.setdefault("paths", {})
    path_item = paths.get(verify_otp_path)

    if not isinstance(path_item, dict):
        logger.warning(
            "OpenAPI path '%s' not found or invalid. Skipping verify-otp patch.",
            verify_otp_path,
        )
        return

    post_op = path_item.get("post")
    if not isinstance(post_op, dict):
        logger.warning(
            "POST operation for path '%s' not found. Skipping verify-otp patch.",
            verify_otp_path,
        )
        return

    post_op["summary"] = "Verify OTP and issue JWT access/refresh tokens"
    post_op["description"] = (
        "Second step of the authentication flow. Submit the OTP challenge ID and "
        "OTP code in the JSON request body. If verification succeeds, the API returns "
        "a JWT `access_token` and `refresh_token`.\n\n"
        "After a successful response:\n"
        "1. Copy the returned `access_token`\n"
        "2. Click Swagger **Authorize**\n"
        "3. Paste only the raw access token there\n\n"
        "Do not paste the OTP JSON payload into the Authorize dialog.\n"
        "Do not paste `Bearer YOUR_ACCESS_TOKEN` into the field.\n"
        "Paste only `YOUR_ACCESS_TOKEN` because Swagger adds the `Bearer` prefix automatically."
    )
    post_op["tags"] = post_op.get("tags", ["Authentication"])
    post_op["security"] = []

    request_body = post_op.setdefault("requestBody", {})
    request_body["required"] = True

    content = request_body.setdefault("content", {})
    json_content = content.setdefault("application/json", {})

    existing_schema = json_content.get("schema")
    if not isinstance(existing_schema, dict) or not existing_schema:
        json_content["schema"] = {"$ref": "#/components/schemas/OtpVerifyRequest"}

    json_content["example"] = {
        "challenge_id": 1,
        "otp": "483901",
    }
    json_content["examples"] = {
        "otpVerification": {
            "summary": "Sample OTP verification request",
            "description": "Use the challenge_id returned from the login endpoint.",
            "value": {
                "challenge_id": 1,
                "otp": "483901",
            },
        }
    }

    responses = post_op.setdefault("responses", {})
    success_response = responses.setdefault("200", {})
    if isinstance(success_response, dict):
        success_response["description"] = (
            "OTP verified successfully. JWT access and refresh tokens returned."
        )
        response_content = success_response.setdefault("content", {})
        response_json = response_content.setdefault("application/json", {})
        response_json["example"] = {
            "message": "OTP verification successful.",
            "access_token": "YOUR_ACCESS_TOKEN",
            "refresh_token": "YOUR_REFRESH_TOKEN",
            "token_type": "bearer",
        }


def _patch_login_endpoint(schema: Dict[str, Any]) -> None:
    """
    Patch the OpenAPI docs for the login endpoint.

    `/auth/login` starts the OTP flow. It validates identifier and password and
    returns a challenge. It does not return the JWT access token yet.
    """
    login_path = f"{API_PREFIX}/auth/login"
    paths = schema.setdefault("paths", {})
    path_item = paths.get(login_path)

    if not isinstance(path_item, dict):
        logger.warning(
            "OpenAPI path '%s' not found or invalid. Skipping login patch.",
            login_path,
        )
        return

    post_op = path_item.get("post")
    if not isinstance(post_op, dict):
        logger.warning(
            "POST operation for path '%s' not found. Skipping login patch.",
            login_path,
        )
        return

    post_op["summary"] = "Authenticate user and create OTP challenge"
    post_op["description"] = (
        "First step of the authentication flow. Submit the user's identifier and "
        "password. If valid, the API creates an OTP challenge and sends the OTP "
        "through the configured delivery channel.\n\n"
        "This endpoint does not return the JWT access token.\n"
        f"Call `POST {API_PREFIX}/auth/verify-otp` next."
    )
    post_op["tags"] = post_op.get("tags", ["Authentication"])
    post_op["security"] = []

    request_body = post_op.setdefault("requestBody", {})
    request_body["required"] = True

    content = request_body.setdefault("content", {})
    json_content = content.setdefault("application/json", {})

    existing_schema = json_content.get("schema")
    if not isinstance(existing_schema, dict) or not existing_schema:
        json_content["schema"] = {"$ref": "#/components/schemas/LoginRequest"}

    json_content["example"] = {
        "identifier": "user@example.com",
        "password": "StrongPassword123!",
    }
    json_content["examples"] = {
        "standardLogin": {
            "summary": "Sample login request",
            "value": {
                "identifier": "user@example.com",
                "password": "StrongPassword123!",
            },
        }
    }

    responses = post_op.setdefault("responses", {})
    success_response = responses.setdefault("200", {})
    if isinstance(success_response, dict):
        success_response["description"] = (
            "Login successful. OTP challenge created; verify the OTP to obtain JWT tokens."
        )
        response_content = success_response.setdefault("content", {})
        response_json = response_content.setdefault("application/json", {})
        response_json["example"] = {
            "message": "OTP sent successfully.",
            "challenge_id": 1,
            "expires_at": "2026-03-11T19:30:00Z",
        }


def custom_openapi() -> Dict[str, Any]:
    """
    Generate and cache a customized OpenAPI schema.

    Goal
    ----
    Ensure secured endpoints are documented as requiring a JWT bearer token,
    while login/OTP endpoints remain public.

    Represented flow
    ----------------
    1. POST `/auth/login`
    2. Receive `challenge_id`
    3. POST `/auth/verify-otp`
    4. Receive `access_token`
    5. Paste only the raw `access_token` into Swagger Authorize
    6. Call secured endpoints like `/auth/me`

    Important
    ---------
    Swagger UI does not automatically extract `access_token` from the
    `/auth/verify-otp` response. These schema changes only make the docs correct.
    """
    if app.openapi_schema:
        return app.openapi_schema

    try:
        openapi_schema = get_openapi(
            title=settings.APP_NAME,
            version=settings.APP_VERSION,
            description=f"{base_description}\n\n{auth_flow_description}",
            routes=app.routes,
        )

        components = openapi_schema.setdefault("components", {})
        security_schemes = components.setdefault("securitySchemes", {})
        schemas = components.setdefault("schemas", {})
        openapi_schema.setdefault("paths", {})

        security_schemes.pop("OAuth2PasswordBearer", None)

        security_schemes["BearerAuth"] = {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": (
                "JWT bearer authentication for secured endpoints.\n\n"
                f"First call `POST {API_PREFIX}/auth/verify-otp`.\n"
                "Then copy the returned `access_token` and paste only that raw token here.\n\n"
                "Correct value to paste into this dialog:\n"
                "`YOUR_ACCESS_TOKEN`\n\n"
                "Do not paste:\n"
                "- the OTP JSON payload\n"
                "- `Bearer YOUR_ACCESS_TOKEN`\n\n"
                "Swagger will automatically send:\n"
                "`Authorization: Bearer YOUR_ACCESS_TOKEN`"
            ),
        }

        otp_schema = schemas.setdefault("OtpVerifyRequest", {})
        otp_schema.setdefault("title", "OtpVerifyRequest")
        otp_schema["type"] = "object"
        otp_schema["required"] = ["challenge_id", "otp"]
        otp_schema["properties"] = {
            "challenge_id": {
                "type": "integer",
                "title": "Challenge Id",
                "minimum": 1,
                "description": "Database ID of the OTP challenge returned from login.",
            },
            "otp": {
                "type": "string",
                "title": "Otp",
                "minLength": 4,
                "maxLength": 10,
                "description": "One-time password sent to the user.",
                "example": "483901",
            },
        }
        otp_schema["example"] = {
            "challenge_id": 1,
            "otp": "483901",
        }

        login_schema = schemas.setdefault("LoginRequest", {})
        if not login_schema:
            login_schema.update(
                {
                    "title": "LoginRequest",
                    "type": "object",
                    "required": ["identifier", "password"],
                    "properties": {
                        "identifier": {
                            "type": "string",
                            "title": "Identifier",
                            "description": "Email, username, employee number, or other login identifier.",
                        },
                        "password": {
                            "type": "string",
                            "title": "Password",
                            "format": "password",
                            "description": "User password.",
                        },
                    },
                    "example": {
                        "identifier": "user@example.com",
                        "password": "StrongPassword123!",
                    },
                }
            )

        _replace_operation_security_scheme(
            openapi_schema,
            old_name="OAuth2PasswordBearer",
            new_name="BearerAuth",
        )

        _patch_login_endpoint(openapi_schema)
        _patch_verify_otp_endpoint(openapi_schema)

        public_auth_paths = {
            f"{API_PREFIX}/auth/login",
            f"{API_PREFIX}/auth/verify-otp",
            f"{API_PREFIX}/auth/refresh-token",
            f"{API_PREFIX}/auth/resend-otp",
        }

        valid_http_methods = {
            "get",
            "post",
            "put",
            "patch",
            "delete",
            "options",
            "head",
            "trace",
        }

        for path in public_auth_paths:
            path_item = openapi_schema.get("paths", {}).get(path)
            if not isinstance(path_item, dict):
                continue

            for method_name, operation in path_item.items():
                if method_name.lower() in valid_http_methods and isinstance(operation, dict):
                    operation["security"] = []

        app.openapi_schema = openapi_schema
        return app.openapi_schema

    except Exception as exc:  # pragma: no cover
        logger.exception("Failed to generate custom OpenAPI schema: %s", exc)
        return get_openapi(
            title=settings.APP_NAME,
            version=settings.APP_VERSION,
            description=f"{base_description}\n\n{auth_flow_description}",
            routes=app.routes,
        )
    
app.openapi = custom_openapi

# -----------------------------------------------------------------------------
# Local development entrypoint
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    logger.info(
        "Starting Uvicorn server on %s:%s (reload=%s)",
        UVICORN_HOST,
        UVICORN_PORT,
        UVICORN_RELOAD,
    )
    uvicorn.run(
        "app.main:app",
        host=UVICORN_HOST,
        port=UVICORN_PORT,
        reload=UVICORN_RELOAD,
    )
