# #app/cooperative_contributor_routes.py
# from __future__ import annotations

# """
# Routes for cooperative contributor onboarding and management.

# Important route design notes
# ----------------------------
# - The onboarding endpoints are intentionally open and do not require login.
# - Both JSON and multipart onboarding variants are provided.
# - The multipart onboarding endpoint accepts a JSON string in ``payload_json``
#   and optional files for KYC document, photo, and signatory.
# """

# from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
# from pydantic import ValidationError
# from sqlalchemy.orm import Session

# from app.auth.dependencies import get_current_active_user, require_any_role
# from app.db.database import get_db
# from app.models.all_models import User
# from app.repositories.cooperative_contributor_repository import (
#     CooperativeContributorRepository,
# )
# from app.schemas.cooperative_contributor_schemas import (
#     CooperativeContributorActionResponse,
#     CooperativeContributorBankAccountUpdate,
#     CooperativeContributorClassificationStatusUpdate,
#     CooperativeContributorKycReview,
#     CooperativeContributorKycSubmission,
#     CooperativeContributorListResponse,
#     CooperativeContributorNextOfKinUpdate,
#     CooperativeContributorOnboardingCreate,
#     CooperativeContributorOnboardingResponse,
#     CooperativeContributorProfileUpdate,
#     CooperativeContributorRead,
# )
# from app.services.cooperative_contributor_service import CooperativeContributorService

# router = APIRouter() #prefix="/cooperative-contributors", tags=["Cooperative Contributors"])


# def get_cooperative_contributor_service(
#     db: Session = Depends(get_db),
# ) -> CooperativeContributorService:
#     """
#     Dependency factory for the contributor service.
#     """
#     repository = CooperativeContributorRepository(db)
#     return CooperativeContributorService(repository)


# @router.post(
#     "/cooperative-contributors/onboarding",
#     response_model=CooperativeContributorOnboardingResponse,
#     status_code=status.HTTP_201_CREATED,
#     summary="Public contributor onboarding (JSON)",
# )
# def onboard_contributor(
#     payload: CooperativeContributorOnboardingCreate,
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     """
#     Open JSON onboarding endpoint for prospective contributors.

#     This endpoint is useful when the client already has document/image URLs and
#     does not need to upload files directly in the same request.
#     """
#     try:
#         return service.onboard_contributor(payload)
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


# @router.post(
#     "/cooperative-contributors/onboarding/multipart",
#     response_model=CooperativeContributorOnboardingResponse,
#     status_code=status.HTTP_201_CREATED,
#     summary="Public contributor onboarding (multipart)",
# )
# def onboard_contributor_multipart(
#     payload_json: str = Form(..., description="JSON string matching CooperativeContributorOnboardingCreate"),
#     kyc_document_file: UploadFile | None = File(
#         default=None,
#         description="Optional KYC/supporting document file to upload to S3.",
#     ),
#     photo_file: UploadFile | None = File(
#         default=None,
#         description="Optional contributor passport/profile photo file to upload to S3.",
#     ),
#     signatory_file: UploadFile | None = File(
#         default=None,
#         description="Optional contributor signature/signatory image to upload to S3.",
#     ),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     """
#     Open multipart onboarding endpoint for prospective contributors.

#     Request contract
#     ----------------
#     - ``payload_json``: JSON string matching ``CooperativeContributorOnboardingCreate``
#     - optional file parts: ``kyc_document_file``, ``photo_file``, ``signatory_file``

#     Why this shape is used
#     ----------------------
#     It keeps the complex business payload in a single JSON schema while also
#     supporting binary file uploads in one HTTP request.
#     """
#     try:
#         payload = CooperativeContributorOnboardingCreate.from_payload_json(payload_json)
#     except ValidationError as exc:
#         raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.errors()) from exc

#     try:
#         return service.onboard_contributor(
#             payload,
#             kyc_document_file=kyc_document_file,
#             photo_file=photo_file,
#             signatory_file=signatory_file,
#         )
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


# @router.get(
#     "/cooperative-contributors/",
#     response_model=CooperativeContributorListResponse,
#     summary="List contributors",
# )
# def list_contributors(
#     program_id: int | None = Query(default=None, ge=1),
#     include_inactive: bool = Query(default=False),
#     skip: int = Query(default=0, ge=0),
#     limit: int = Query(default=100, ge=1, le=500),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
#     _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
# ):
#     """
#     Administrative contributor listing endpoint.
#     """
#     return service.list_contributors(
#         program_id=program_id,
#         include_inactive=include_inactive,
#         skip=skip,
#         limit=limit,
#     )


# @router.get(
#     "/cooperative-contributors/me",
#     response_model=CooperativeContributorRead,
#     summary="Get my contributor profile",
# )
# def get_my_contributor_profile(
#     current_user: User = Depends(get_current_active_user),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     try:
#         return service.get_my_contributor_profile(current_user.id)
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# @router.get(
#     "/cooperative-contributors/{contributor_id}",
#     response_model=CooperativeContributorRead,
#     summary="Get a contributor by ID",
# )
# def get_contributor(
#     contributor_id: int,
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
#     _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
# ):
#     try:
#         return service.get_contributor(contributor_id)
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


# @router.patch(
#     "/cooperative-contributors/me/profile",
#     response_model=CooperativeContributorActionResponse,
#     summary="Update my contributor profile",
# )
# def update_my_contributor_profile(
#     payload: CooperativeContributorProfileUpdate,
#     current_user: User = Depends(get_current_active_user),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     try:
#         contributor = service.update_my_profile(current_user.id, payload)
#         return CooperativeContributorActionResponse(
#             message="Contributor profile updated successfully.",
#             contributor=contributor,
#         )
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


# @router.patch(
#     "/cooperative-contributors/{contributor_id}/profile",
#     response_model=CooperativeContributorActionResponse,
#     summary="Update contributor profile",
# )
# def update_contributor_profile(
#     contributor_id: int,
#     payload: CooperativeContributorProfileUpdate,
#     current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     try:
#         contributor = service.update_profile(
#             contributor_id,
#             payload,
#             actor_user_id=current_user.id,
#         )
#         return CooperativeContributorActionResponse(
#             message="Contributor profile updated successfully.",
#             contributor=contributor,
#         )
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


# @router.patch(
#     "/cooperative-contributors/{contributor_id}/classification-status",
#     response_model=CooperativeContributorActionResponse,
#     summary="Update contributor classification and status",
# )
# def update_classification_status(
#     contributor_id: int,
#     payload: CooperativeContributorClassificationStatusUpdate,
#     current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     try:
#         contributor = service.update_classification_status(
#             contributor_id,
#             payload,
#             actor_user_id=current_user.id,
#         )
#         return CooperativeContributorActionResponse(
#             message="Contributor classification/status updated successfully.",
#             contributor=contributor,
#         )
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# @router.post(
#     "/cooperative-contributors/me/kyc-submission",
#     response_model=CooperativeContributorActionResponse,
#     summary="Submit my KYC details",
# )
# def submit_my_kyc(
#     payload: CooperativeContributorKycSubmission,
#     current_user: User = Depends(get_current_active_user),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     try:
#         my_contributor = service.get_my_contributor_profile(current_user.id)
#         updated = service.submit_kyc(
#             my_contributor["id"],
#             payload,
#             actor_user_id=current_user.id,
#         )
#         return CooperativeContributorActionResponse(
#             message="KYC details submitted successfully.",
#             contributor=updated,
#         )
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# @router.post(
#     "/cooperative-contributors/{contributor_id}/kyc-review",
#     response_model=CooperativeContributorActionResponse,
#     summary="Review contributor KYC",
# )
# def review_contributor_kyc(
#     contributor_id: int,
#     payload: CooperativeContributorKycReview,
#     current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     try:
#         contributor = service.review_kyc(
#             contributor_id,
#             payload,
#             actor_user_id=current_user.id,
#         )
#         return CooperativeContributorActionResponse(
#             message="Contributor KYC reviewed successfully.",
#             contributor=contributor,
#         )
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# @router.put(
#     "/cooperative-contributors/{contributor_id}/bank-account",
#     response_model=CooperativeContributorActionResponse,
#     summary="Create or update contributor bank account",
# )
# def upsert_contributor_bank_account(
#     contributor_id: int,
#     payload: CooperativeContributorBankAccountUpdate,
#     current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     try:
#         contributor = service.upsert_bank_account(
#             contributor_id,
#             payload,
#             actor_user_id=current_user.id,
#         )
#         return CooperativeContributorActionResponse(
#             message="Contributor bank account saved successfully.",
#             contributor=contributor,
#         )
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# @router.put(
#     "/cooperative-contributors/me/bank-account",
#     response_model=CooperativeContributorActionResponse,
#     summary="Create or update my bank account",
# )
# def upsert_my_bank_account(
#     payload: CooperativeContributorBankAccountUpdate,
#     current_user: User = Depends(get_current_active_user),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     try:
#         contributor = service.upsert_my_bank_account(current_user.id, payload)
#         return CooperativeContributorActionResponse(
#             message="Contributor bank account saved successfully.",
#             contributor=contributor,
#         )
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# @router.put(
#     "/cooperative-contributors/{contributor_id}/next-of-kin",
#     response_model=CooperativeContributorActionResponse,
#     summary="Create or update contributor next-of-kin details",
# )
# def upsert_contributor_next_of_kin(
#     contributor_id: int,
#     payload: CooperativeContributorNextOfKinUpdate,
#     current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     try:
#         contributor = service.upsert_next_of_kin(
#             contributor_id,
#             payload,
#             actor_user_id=current_user.id,
#         )
#         return CooperativeContributorActionResponse(
#             message="Contributor next-of-kin details saved successfully.",
#             contributor=contributor,
#         )
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# @router.put(
#     "/cooperative-contributors/me/next-of-kin",
#     response_model=CooperativeContributorActionResponse,
#     summary="Create or update my next-of-kin details",
# )
# def upsert_my_next_of_kin(
#     payload: CooperativeContributorNextOfKinUpdate,
#     current_user: User = Depends(get_current_active_user),
#     service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
# ):
#     try:
#         contributor = service.upsert_my_next_of_kin(current_user.id, payload)
#         return CooperativeContributorActionResponse(
#             message="Contributor next-of-kin details saved successfully.",
#             contributor=contributor,
#         )
#     except LookupError as exc:
#         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
#     except ValueError as exc:
#         raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc




from __future__ import annotations

"""
app/cooperative_contributor_routes.py

Routes for cooperative contributor onboarding and management.

Important route design notes
----------------------------
- The onboarding endpoints are intentionally open and do not require login.
- Both JSON and multipart onboarding variants are provided.
- The multipart onboarding endpoint accepts a JSON string in ``payload_json``
  and optional files for KYC document, photo, and signatory.
- Administrative endpoints are protected using role-based dependencies.
- Excel migration support includes:
  1. template download
  2. bulk contributor upload
"""

import os

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_active_user, require_any_role
from app.db.database import get_db
from app.models.all_models import User
from app.repositories.cooperative_contributor_repository import (
    CooperativeContributorRepository,
)
from app.schemas.cooperative_contributor_schemas import (
    CooperativeContributorActionResponse,
    CooperativeContributorBankAccountUpdate,
    CooperativeContributorClassificationStatusUpdate,
    CooperativeContributorKycReview,
    CooperativeContributorKycSubmission,
    CooperativeContributorListResponse,
    CooperativeContributorMigrationResponse,
    CooperativeContributorNextOfKinUpdate,
    CooperativeContributorOnboardingCreate,
    CooperativeContributorOnboardingResponse,
    CooperativeContributorProfileUpdate,
    CooperativeContributorRead,
)
from app.services.cooperative_contributor_service import CooperativeContributorService

router = APIRouter()


def get_cooperative_contributor_service(
    db: Session = Depends(get_db),
) -> CooperativeContributorService:
    """
    Dependency factory for the cooperative contributor service.

    Why this helper exists
    ----------------------
    It keeps route handlers clean and ensures each request gets a service
    instance backed by the current SQLAlchemy session.
    """
    repository = CooperativeContributorRepository(db)
    return CooperativeContributorService(repository)


@router.post(
    "/cooperative-contributors/onboarding",
    response_model=CooperativeContributorOnboardingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Public contributor onboarding (JSON)",
)
def onboard_contributor(
    payload: CooperativeContributorOnboardingCreate,
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Open JSON onboarding endpoint for prospective contributors.

    This endpoint is suitable when the client already has document/image URLs
    and does not need to upload files directly in the same request.
    """
    try:
        return service.onboard_contributor(payload)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/cooperative-contributors/onboarding/multipart",
    response_model=CooperativeContributorOnboardingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Public contributor onboarding (multipart)",
)
def onboard_contributor_multipart(
    payload_json: str = Form(
        ...,
        description="JSON string matching CooperativeContributorOnboardingCreate",
    ),
    kyc_document_file: UploadFile | None = File(
        default=None,
        description="Optional KYC/supporting document file to upload to S3.",
    ),
    photo_file: UploadFile | None = File(
        default=None,
        description="Optional contributor passport/profile photo file to upload to S3.",
    ),
    signatory_file: UploadFile | None = File(
        default=None,
        description="Optional contributor signature/signatory image to upload to S3.",
    ),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Open multipart onboarding endpoint for prospective contributors.

    Request contract
    ----------------
    - ``payload_json``: JSON string matching ``CooperativeContributorOnboardingCreate``
    - optional file parts:
      - ``kyc_document_file``
      - ``photo_file``
      - ``signatory_file``

    Why this shape is used
    ----------------------
    It keeps the structured business payload in a single JSON contract while
    supporting binary uploads in one HTTP request.
    """
    try:
        payload = CooperativeContributorOnboardingCreate.from_payload_json(payload_json)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(),
        ) from exc

    try:
        return service.onboard_contributor(
            payload,
            kyc_document_file=kyc_document_file,
            photo_file=photo_file,
            signatory_file=signatory_file,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/cooperative-contributors/migration/template",
    summary="Download contributor migration Excel template",
)
def download_contributor_migration_template(
    background_tasks: BackgroundTasks,
    program_id: int = Query(..., ge=1),
    current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Download the Excel template used for contributor bulk migration.

    Access control
    --------------
    Only administrative users are allowed to download the migration template.

    Response
    --------
    Returns the generated Excel file as a streamed file response.

    Cleanup behavior
    ----------------
    The generated file is written to a temporary directory by the service.
    This route schedules post-response cleanup to remove both the file and
    its temporary directory.
    """
    try:
        result = service.generate_contributor_migration_template(
            program_id=program_id,
            actor_user_id=current_user.id,
        )

        # Remove the generated file and its temp directory after the response
        # has been fully sent to the client.
        background_tasks.add_task(os.remove, result["file_path"])
        background_tasks.add_task(os.rmdir, os.path.dirname(result["file_path"]))

        return FileResponse(
            path=result["file_path"],
            filename=result["file_name"],
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/cooperative-contributors/migration/upload",
    response_model=CooperativeContributorMigrationResponse,
    summary="Migrate contributors from Excel",
)
def migrate_contributors_from_excel(
    program_id: int = Form(..., ge=1),
    file: UploadFile = File(
        ...,
        description="Excel workbook (.xlsx) containing contributor rows.",
    ),
    current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Bulk migrate contributors from an uploaded Excel workbook.

    Access control
    --------------
    Only administrative users are allowed to run contributor migration.

    Request contract
    ----------------
    - ``program_id``: target cooperative program id
    - ``file``: Excel workbook in ``.xlsx`` format

    Response
    --------
    Returns a migration summary containing:
    - processed row counts
    - created contributor ids
    - row-level error details for failed rows
    """
    try:
        return service.migrate_contributors_from_excel(
            program_id=program_id,
            upload_file=file,
            actor_user_id=current_user.id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/cooperative-contributors/",
    response_model=CooperativeContributorListResponse,
    summary="List contributors",
)
def list_contributors(
    program_id: int | None = Query(default=None, ge=1),
    include_inactive: bool = Query(default=False),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    """
    Administrative contributor listing endpoint.

    Supports optional filtering by cooperative program and standard pagination.
    """
    return service.list_contributors(
        program_id=program_id,
        include_inactive=include_inactive,
        skip=skip,
        limit=limit,
    )


@router.get(
    "/cooperative-contributors/me",
    response_model=CooperativeContributorRead,
    summary="Get my contributor profile",
)
def get_my_contributor_profile(
    current_user: User = Depends(get_current_active_user),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Get the contributor profile linked to the authenticated user.
    """
    try:
        return service.get_my_contributor_profile(current_user.id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/cooperative-contributors/{contributor_id}",
    response_model=CooperativeContributorRead,
    summary="Get a contributor by ID",
)
def get_contributor(
    contributor_id: int,
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
    _: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
):
    """
    Get a single contributor by id.

    This endpoint is restricted to administrative users.
    """
    try:
        return service.get_contributor(contributor_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.patch(
    "/cooperative-contributors/me/profile",
    response_model=CooperativeContributorActionResponse,
    summary="Update my contributor profile",
)
def update_my_contributor_profile(
    payload: CooperativeContributorProfileUpdate,
    current_user: User = Depends(get_current_active_user),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Update the authenticated contributor's own profile.
    """
    try:
        contributor = service.update_my_profile(current_user.id, payload)
        return CooperativeContributorActionResponse(
            message="Contributor profile updated successfully.",
            contributor=contributor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.patch(
    "/cooperative-contributors/{contributor_id}/profile",
    response_model=CooperativeContributorActionResponse,
    summary="Update contributor profile",
)
def update_contributor_profile(
    contributor_id: int,
    payload: CooperativeContributorProfileUpdate,
    current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Update a contributor profile as an administrator.
    """
    try:
        contributor = service.update_profile(
            contributor_id,
            payload,
            actor_user_id=current_user.id,
        )
        return CooperativeContributorActionResponse(
            message="Contributor profile updated successfully.",
            contributor=contributor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.patch(
    "/cooperative-contributors/{contributor_id}/classification-status",
    response_model=CooperativeContributorActionResponse,
    summary="Update contributor classification and status",
)
def update_classification_status(
    contributor_id: int,
    payload: CooperativeContributorClassificationStatusUpdate,
    current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Update contributor classification and membership status.

    This endpoint is restricted to administrative users.
    """
    try:
        contributor = service.update_classification_status(
            contributor_id,
            payload,
            actor_user_id=current_user.id,
        )
        return CooperativeContributorActionResponse(
            message="Contributor classification/status updated successfully.",
            contributor=contributor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/cooperative-contributors/me/kyc-submission",
    response_model=CooperativeContributorActionResponse,
    summary="Submit my KYC details",
)
def submit_my_kyc(
    payload: CooperativeContributorKycSubmission,
    current_user: User = Depends(get_current_active_user),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Submit KYC details for the authenticated contributor.
    """
    try:
        my_contributor = service.get_my_contributor_profile(current_user.id)
        updated = service.submit_kyc(
            my_contributor["id"],
            payload,
            actor_user_id=current_user.id,
        )
        return CooperativeContributorActionResponse(
            message="KYC details submitted successfully.",
            contributor=updated,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/cooperative-contributors/{contributor_id}/kyc-review",
    response_model=CooperativeContributorActionResponse,
    summary="Review contributor KYC",
)
def review_contributor_kyc(
    contributor_id: int,
    payload: CooperativeContributorKycReview,
    current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Review and record a contributor KYC decision as an administrator.
    """
    try:
        contributor = service.review_kyc(
            contributor_id,
            payload,
            actor_user_id=current_user.id,
        )
        return CooperativeContributorActionResponse(
            message="Contributor KYC reviewed successfully.",
            contributor=contributor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put(
    "/cooperative-contributors/{contributor_id}/bank-account",
    response_model=CooperativeContributorActionResponse,
    summary="Create or update contributor bank account",
)
def upsert_contributor_bank_account(
    contributor_id: int,
    payload: CooperativeContributorBankAccountUpdate,
    current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Create or update bank account details for a contributor as an administrator.
    """
    try:
        contributor = service.upsert_bank_account(
            contributor_id,
            payload,
            actor_user_id=current_user.id,
        )
        return CooperativeContributorActionResponse(
            message="Contributor bank account saved successfully.",
            contributor=contributor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put(
    "/cooperative-contributors/me/bank-account",
    response_model=CooperativeContributorActionResponse,
    summary="Create or update my bank account",
)
def upsert_my_bank_account(
    payload: CooperativeContributorBankAccountUpdate,
    current_user: User = Depends(get_current_active_user),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Create or update bank account details for the authenticated contributor.
    """
    try:
        contributor = service.upsert_my_bank_account(current_user.id, payload)
        return CooperativeContributorActionResponse(
            message="Contributor bank account saved successfully.",
            contributor=contributor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put(
    "/cooperative-contributors/{contributor_id}/next-of-kin",
    response_model=CooperativeContributorActionResponse,
    summary="Create or update contributor next-of-kin details",
)
def upsert_contributor_next_of_kin(
    contributor_id: int,
    payload: CooperativeContributorNextOfKinUpdate,
    current_user: User = Depends(require_any_role(["ADMIN", "SUPER_ADMIN"])),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Create or update next-of-kin details for a contributor as an administrator.
    """
    try:
        contributor = service.upsert_next_of_kin(
            contributor_id,
            payload,
            actor_user_id=current_user.id,
        )
        return CooperativeContributorActionResponse(
            message="Contributor next-of-kin details saved successfully.",
            contributor=contributor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put(
    "/cooperative-contributors/me/next-of-kin",
    response_model=CooperativeContributorActionResponse,
    summary="Create or update my next-of-kin details",
)
def upsert_my_next_of_kin(
    payload: CooperativeContributorNextOfKinUpdate,
    current_user: User = Depends(get_current_active_user),
    service: CooperativeContributorService = Depends(get_cooperative_contributor_service),
):
    """
    Create or update next-of-kin details for the authenticated contributor.
    """
    try:
        contributor = service.upsert_my_next_of_kin(current_user.id, payload)
        return CooperativeContributorActionResponse(
            message="Contributor next-of-kin details saved successfully.",
            contributor=contributor,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc