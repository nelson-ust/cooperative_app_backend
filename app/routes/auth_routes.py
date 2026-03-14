

# from __future__ import annotations

# from fastapi import APIRouter, Depends, HTTPException, Request, status
# from sqlalchemy.orm import Session

# from app.auth.dependencies import get_current_active_user
# from app.db.database import get_db
# from app.models.all_models import User
# from app.repositories.auth_repository import AuthRepository
# from app.schemas.auth_schemas import (
#     AuthMeResponse,
#     LoginChallengeResponse,
#     LoginRequest,
#     OtpVerifyRequest,
#     RefreshTokenRequest,
#     ResendOtpRequest,
#     ResendOtpResponse,
#     TokenResponse,
# )
# from app.services.auth_service import AuthService

# router = APIRouter(prefix="/auth", tags=["Authentication"])


# def get_auth_service(db: Session = Depends(get_db)) -> AuthService:
#     """
#     Dependency factory for AuthService.
#     """
#     repository = AuthRepository(db)
#     return AuthService(repository)


# @router.post(
#     "/login",
#     response_model=LoginChallengeResponse,
#     status_code=status.HTTP_200_OK,
#     summary="Login with identifier and password, then trigger OTP",
# )
# def login(
#     payload: LoginRequest,
#     request: Request,
#     service: AuthService = Depends(get_auth_service),
# ):
#     """
#     First authentication step.

#     Validates:
#     - email/phone
#     - password

#     Then:
#     - revokes any existing active challenge in same context
#     - creates a new OTP challenge
#     - sends OTP through best available delivery channel
#     """
#     try:
#         return service.login_with_password(
#             payload,
#             requested_ip=request.client.host if request.client else None,
#             requested_user_agent=request.headers.get("user-agent"),
#         )
#     except ValueError as exc:
#         raise HTTPException(
#             status_code=status.HTTP_401_UNAUTHORIZED,
#             detail=str(exc),
#         ) from exc


# @router.post(
#     "/verify-otp",
#     response_model=TokenResponse,
#     status_code=status.HTTP_200_OK,
#     summary="Verify OTP and issue access/refresh tokens",
# )
# def verify_otp_login(
#     payload: OtpVerifyRequest,
#     service: AuthService = Depends(get_auth_service),
# ):
#     """
#     Second authentication step.

#     Validates OTP against the challenge and, if successful:
#     - marks challenge as used
#     - issues JWT access token
#     - issues JWT refresh token
#     """
#     try:
#         return service.verify_login_otp(payload)
#     except LookupError as exc:
#         raise HTTPException(
#             status_code=status.HTTP_404_NOT_FOUND,
#             detail=str(exc),
#         ) from exc
#     except ValueError as exc:
#         raise HTTPException(
#             status_code=status.HTTP_400_BAD_REQUEST,
#             detail=str(exc),
#         ) from exc


# @router.post(
#     "/refresh-token",
#     response_model=TokenResponse,
#     status_code=status.HTTP_200_OK,
#     summary="Refresh access token using a valid refresh token",
# )
# def refresh_token(
#     payload: RefreshTokenRequest,
#     service: AuthService = Depends(get_auth_service),
# ):
#     """
#     Exchange a refresh token for a new access/refresh token pair.
#     """
#     try:
#         return service.refresh_access_token(payload)
#     except LookupError as exc:
#         raise HTTPException(
#             status_code=status.HTTP_404_NOT_FOUND,
#             detail=str(exc),
#         ) from exc
#     except ValueError as exc:
#         raise HTTPException(
#             status_code=status.HTTP_401_UNAUTHORIZED,
#             detail=str(exc),
#         ) from exc


# @router.post(
#     "/resend-otp",
#     response_model=ResendOtpResponse,
#     status_code=status.HTTP_200_OK,
#     summary="Resend OTP for an existing challenge context",
# )
# def resend_otp(
#     payload: ResendOtpRequest,
#     request: Request,
#     service: AuthService = Depends(get_auth_service),
# ):
#     """
#     Revoke active challenge in the same context and send a fresh OTP,
#     subject to resend cooldown rules.
#     """
#     try:
#         return service.resend_login_otp(
#             payload,
#             requested_ip=request.client.host if request.client else None,
#             requested_user_agent=request.headers.get("user-agent"),
#         )
#     except LookupError as exc:
#         raise HTTPException(
#             status_code=status.HTTP_404_NOT_FOUND,
#             detail=str(exc),
#         ) from exc
#     except ValueError as exc:
#         raise HTTPException(
#             status_code=status.HTTP_400_BAD_REQUEST,
#             detail=str(exc),
#         ) from exc


# @router.get(
#     "/me",
#     response_model=AuthMeResponse,
#     status_code=status.HTTP_200_OK,
#     summary="Get current authenticated user profile",
# )
# def get_me(current_user: User = Depends(get_current_active_user)):
#     """
#     Return the authenticated user's profile summary.
#     """
#     return AuthMeResponse(
#         id=current_user.id,
#         email=current_user.email,
#         first_name=current_user.first_name,
#         last_name=current_user.last_name,
#         other_names=current_user.other_names,
#         is_verified=current_user.is_verified,
#         is_superuser=current_user.is_superuser,
#         is_active=current_user.is_active,
#     )


#app/routes/auth_routes.py
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_active_user
from app.db.database import get_db
from app.models.all_models import User
from app.repositories.auth_repository import AuthRepository
from app.schemas.auth_schemas import (
    AuthMeResponse,
    LoginChallengeResponse,
    LoginRequest,
    OtpVerifyRequest,
    RefreshTokenRequest,
    ResendOtpRequest,
    ResendOtpResponse,
    TokenResponse,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


def get_auth_service(db: Session = Depends(get_db)) -> AuthService:
    """
    Dependency factory for AuthService.
    """
    repository = AuthRepository(db)
    return AuthService(repository)


@router.post(
    "/login",
    response_model=LoginChallengeResponse,
    status_code=status.HTTP_200_OK,
    summary="Login with identifier and password, then trigger OTP",
)
def login(
    payload: LoginRequest,
    request: Request,
    service: AuthService = Depends(get_auth_service),
):
    """
    First authentication step.

    Validates:
    - email/phone
    - password

    Then:
    - revokes any existing active challenge in same context
    - creates a new OTP challenge
    - sends OTP through best available delivery channel
    """
    try:
        return service.login_with_password(
            payload,
            requested_ip=request.client.host if request.client else None,
            requested_user_agent=request.headers.get("user-agent"),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc


@router.post(
    "/verify-otp",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify OTP and issue access/refresh tokens",
)
def verify_otp_login(
    payload: OtpVerifyRequest,
    service: AuthService = Depends(get_auth_service),
):
    """
    Second authentication step.

    Validates OTP against the challenge and, if successful:
    - marks challenge as used
    - issues JWT access token
    - issues JWT refresh token
    """
    try:
        return service.verify_login_otp(payload)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/refresh-token",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Refresh access token using a valid refresh token",
)
def refresh_token(
    payload: RefreshTokenRequest,
    service: AuthService = Depends(get_auth_service),
):
    """
    Exchange a refresh token for a new access/refresh token pair.
    """
    try:
        return service.refresh_access_token(payload)
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc


@router.post(
    "/resend-otp",
    response_model=ResendOtpResponse,
    status_code=status.HTTP_200_OK,
    summary="Resend OTP for an existing challenge context",
)
def resend_otp(
    payload: ResendOtpRequest,
    request: Request,
    service: AuthService = Depends(get_auth_service),
):
    """
    Revoke active challenge in the same context and send a fresh OTP,
    subject to resend cooldown rules.
    """
    try:
        return service.resend_login_otp(
            payload,
            requested_ip=request.client.host if request.client else None,
            requested_user_agent=request.headers.get("user-agent"),
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/me",
    response_model=AuthMeResponse,
    status_code=status.HTTP_200_OK,
    summary="Get current authenticated user profile",
)
def get_me(current_user: User = Depends(get_current_active_user)):
    """
    Return the authenticated user's profile summary.
    """
    return AuthMeResponse(
        id=current_user.id,
        email=current_user.email,
        first_name=current_user.first_name,
        last_name=current_user.last_name,
        other_names=current_user.other_names,
        is_verified=current_user.is_verified,
        is_superuser=current_user.is_superuser,
        is_active=current_user.is_active,
    )