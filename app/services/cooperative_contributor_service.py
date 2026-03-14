from __future__ import annotations

"""
Service layer for cooperative contributor onboarding and management.

This module coordinates validation, persistence, audit logging, and file uploads.
It keeps repository methods non-committing so related database changes can be
committed once at the end of each business transaction.
"""

import json
import os
import re
import uuid
from typing import Dict, Iterable, List, Optional

from fastapi import UploadFile

from app.auth.security import get_password_hash
from app.models.all_models import (
    ActionEnum,
    CooperativeMemberStatus,
    CooperativeMemberType,
    CooperativeVerificationStatus,
)
from app.repositories.cooperative_contributor_repository import (
    CooperativeContributorRepository,
)
from app.schemas.cooperative_contributor_schemas import (
    CooperativeContributorBankAccountUpdate,
    CooperativeContributorClassificationStatusUpdate,
    CooperativeContributorKycReview,
    CooperativeContributorKycSubmission,
    CooperativeContributorNextOfKinUpdate,
    CooperativeContributorOnboardingCreate,
    CooperativeContributorProfileUpdate,
)

# ---------------------------------------------------------------------------
# Utility imports with fallback paths.
# ---------------------------------------------------------------------------
# from utils.gmt_plus_one_utils import get_current_gmt_plus_one
# from utils.s3_utils import upload_file_to_s3
try:  # pragma: no cover - import path depends on project layout
    from app.utils.gmt_plus_one_utils import get_current_gmt_plus_one
except Exception:  # pragma: no cover
    try:
        from app.utils.gmt_plus_one_utils import get_current_gmt_plus_one
    except Exception:  # pragma: no cover
        try:
            from utils.gmt_plus_one_utils import get_current_gmt_plus_one
        except Exception:  # pragma: no cover
            from utils.gmt_plus_one_utils import get_current_gmt_plus_one

try:  # pragma: no cover - import path depends on project layout
    from app.utils.s3_utils import upload_file_to_s3
except Exception:  # pragma: no cover
    try:
        from app.utils.s3_utils import upload_file_to_s3
    except Exception:  # pragma: no cover
        try:
            from utils.s3_utils import upload_file_to_s3
        except Exception:  # pragma: no cover
            from utils.s3_utils import upload_file_to_s3


class CooperativeContributorService:
    """
    Business logic for cooperative contributor workflows.

    Responsibilities
    ----------------
    - validate contributor onboarding and update rules
    - preserve transactional integrity for database writes
    - coordinate optional S3 uploads for multipart onboarding
    - write audit-trail entries for sensitive actions
    - shape ORM objects into response-friendly dictionaries
    """

    CONTRIBUTOR_ROLE_CODE_CANDIDATES = (
        "COOPERATIVE_CONTRIBUTOR",
        "CONTRIBUTOR",
    )

    def __init__(self, cooperative_contributor_repository: CooperativeContributorRepository) -> None:
        self.cooperative_contributor_repository = cooperative_contributor_repository

    # ------------------------------------------------------------------
    # SERIALIZATION HELPERS
    # ------------------------------------------------------------------

    @staticmethod
    def _serialize_roles_from_user(user) -> List[Dict]:
        roles = []
        for link in getattr(user, "role_links", []) or []:
            role = getattr(link, "role", None)
            if role is None:
                continue
            roles.append(
                {
                    "id": role.id,
                    "code": role.code,
                    "name": role.name,
                    "description": role.description,
                }
            )
        return roles

    def _serialize_program_min(self, program) -> Optional[Dict]:
        if not program:
            return None
        base_currency = getattr(program, "base_currency", None)
        return {
            "id": program.id,
            "code": program.code,
            "name": program.name,
            "description": program.description,
            "is_active": program.is_active,
            "base_currency_id": program.base_currency_id,
            "base_currency": {
                "id": base_currency.id,
                "symbol": base_currency.symbol,
                "description": base_currency.description,
                "is_active": base_currency.is_active,
            }
            if base_currency
            else None,
        }

    def _serialize_user_min(self, user) -> Dict:
        return {
            "id": user.id,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "other_names": user.other_names,
            "email": user.email,
            "phone_number": user.phone_number,
            "is_verified": user.is_verified,
            "is_superuser": user.is_superuser,
            "is_active": user.is_active,
            "roles": self._serialize_roles_from_user(user),
        }

    @staticmethod
    def _serialize_bank_account(account) -> Optional[Dict]:
        if not account:
            return None
        bank = getattr(account, "bank", None)
        return {
            "id": account.id,
            "contributor_id": account.contributor_id,
            "bank_id": account.bank_id,
            "bank": {"id": bank.id, "name": bank.name} if bank else None,
            "account_name": account.account_name,
            "account_number": account.account_number,
            "sort_code": account.sort_code,
            "iban": account.iban,
            "swift": account.swift,
            "is_primary": account.is_primary,
            "is_active": account.is_active,
            "date_created": account.date_created,
            "date_updated": account.date_updated,
            "date_deleted": account.date_deleted,
        }

    @staticmethod
    def _serialize_next_of_kin(next_of_kin) -> Optional[Dict]:
        if not next_of_kin:
            return None
        return {
            "id": next_of_kin.id,
            "contributor_id": next_of_kin.contributor_id,
            "full_name": next_of_kin.full_name,
            "relationship_to_member": next_of_kin.relationship_to_member,
            "phone": next_of_kin.phone,
            "email": next_of_kin.email,
            "address": next_of_kin.address,
            "is_active": next_of_kin.is_active,
            "date_created": next_of_kin.date_created,
            "date_updated": next_of_kin.date_updated,
            "date_deleted": next_of_kin.date_deleted,
        }

    def _serialize_contributor(self, contributor) -> Dict:
        return {
            "id": contributor.id,
            "program_id": contributor.program_id,
            "user_id": contributor.user_id,
            "program": self._serialize_program_min(getattr(contributor, "program", None)),
            "user": self._serialize_user_min(contributor.user),
            "member_type": contributor.member_type,
            "member_status": contributor.member_status,
            "membership_class": contributor.membership_class,
            "membership_no": contributor.membership_no,
            "joined_on": contributor.joined_on,
            "organization_staff_code": contributor.organization_staff_code,
            "former_staff_code": contributor.former_staff_code,
            "employment_start_date": contributor.employment_start_date,
            "employment_end_date": contributor.employment_end_date,
            "former_department": contributor.former_department,
            "former_designation": contributor.former_designation,
            "monthly_contribution_amount": contributor.monthly_contribution_amount,
            "address": contributor.address,
            "id_document_type": contributor.id_document_type,
            "id_document_number": contributor.id_document_number,
            "kyc_document_url": contributor.kyc_document_url,
            "kyc_verification_status": contributor.kyc_verification_status,
            "kyc_verified_by_user_id": contributor.kyc_verified_by_user_id,
            "kyc_verified_at": contributor.kyc_verified_at,
            "photo_url": contributor.photo_url,
            "signatory_url": contributor.signatory_url,
            "contribution_balance_cached": contributor.contribution_balance_cached,
            "wallet_balance_cached": contributor.wallet_balance_cached,
            "outstanding_loan_balance_cached": contributor.outstanding_loan_balance_cached,
            "bank_account": self._serialize_bank_account(getattr(contributor, "bank_account", None)),
            "next_of_kin": self._serialize_next_of_kin(getattr(contributor, "next_of_kin", None)),
            "is_active": contributor.is_active,
            "date_created": contributor.date_created,
            "date_updated": contributor.date_updated,
            "date_deleted": contributor.date_deleted,
        }

    # ------------------------------------------------------------------
    # BASIC NORMALIZATION / LOOKUP HELPERS
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().lower()

    @staticmethod
    def _normalize_membership_no(membership_no: str) -> str:
        return membership_no.strip().upper()

    @staticmethod
    def _normalize_role_codes(role_codes: Iterable[str]) -> List[str]:
        return [code.strip().upper() for code in role_codes if code and code.strip()]

    def _get_role_for_contributors(self):
        role = self.cooperative_contributor_repository.get_role_by_any_code(
            self._normalize_role_codes(self.CONTRIBUTOR_ROLE_CODE_CANDIDATES)
        )
        if not role:
            raise LookupError(
                "Contributor role was not found. Seed a role with code "
                "'COOPERATIVE_CONTRIBUTOR' or 'CONTRIBUTOR'."
            )
        return role

    def _get_program_or_raise(self, program_id: int):
        program = self.cooperative_contributor_repository.get_program_by_id(program_id)
        if not program:
            raise LookupError(f"Cooperative program with id={program_id} was not found.")
        if not program.is_active:
            raise ValueError(
                f"Cooperative program with id={program_id} is inactive and cannot accept onboarding."
            )
        return program

    def _get_bank_or_raise(self, bank_id: int):
        bank = self.cooperative_contributor_repository.get_bank_by_id(bank_id)
        if not bank:
            raise LookupError(f"Bank with id={bank_id} was not found.")
        return bank

    def _get_contributor_or_raise(self, contributor_id: int):
        contributor = self.cooperative_contributor_repository.get_contributor_by_id(contributor_id)
        if not contributor:
            raise LookupError(f"Contributor with id={contributor_id} was not found.")
        return contributor

    def _get_contributor_by_user_or_raise(self, user_id: int):
        contributor = self.cooperative_contributor_repository.get_contributor_by_user_id(user_id)
        if not contributor:
            raise LookupError(f"Contributor linked to user id={user_id} was not found.")
        return contributor

    def _ensure_user_uniqueness(
        self,
        *,
        email: Optional[str],
        phone_number: Optional[str],
        exclude_user_id: Optional[int] = None,
    ) -> None:
        if email:
            existing = self.cooperative_contributor_repository.get_user_by_email(email)
            if existing and existing.id != exclude_user_id:
                raise ValueError(f"User with email '{email}' already exists.")

        if phone_number:
            existing = self.cooperative_contributor_repository.get_user_by_phone_number(phone_number)
            if existing and existing.id != exclude_user_id:
                raise ValueError(f"User with phone number '{phone_number}' already exists.")

    def _ensure_membership_no_unique(
        self,
        *,
        program_id: int,
        membership_no: str,
        exclude_contributor_id: Optional[int] = None,
    ) -> None:
        existing = self.cooperative_contributor_repository.get_contributor_by_membership_no(
            program_id=program_id,
            membership_no=membership_no,
        )
        if existing and existing.id != exclude_contributor_id:
            raise ValueError(
                f"Contributor with membership number '{membership_no}' already exists in program id={program_id}."
            )

    @staticmethod
    def _validate_member_type_consistency(
        *,
        member_type,
        former_staff_code,
        employment_end_date,
    ) -> None:
        if member_type == CooperativeMemberType.EMPLOYEE and employment_end_date is not None:
            raise ValueError("EMPLOYEE contributors cannot have an employment_end_date.")

        if member_type == CooperativeMemberType.NON_EMPLOYEE:
            if not former_staff_code and employment_end_date is None:
                raise ValueError(
                    "NON_EMPLOYEE contributors must include former_staff_code or employment_end_date."
                )

    def _write_audit_log(
        self,
        *,
        actor_user_id: Optional[int],
        model: str,
        model_id: int,
        action: ActionEnum,
        payload: Dict,
    ) -> None:
        self.cooperative_contributor_repository.create_audit_log(
            user_id=actor_user_id,
            action=action,
            model=model,
            model_id=model_id,
            changes=json.dumps(payload, default=str),
        )

    # ------------------------------------------------------------------
    # S3 FILE HELPERS
    # ------------------------------------------------------------------

    @staticmethod
    def _get_s3_bucket_name() -> str:
        bucket_name = os.getenv("AWS_S3_BUCKET_NAME")
        if not bucket_name:
            raise ValueError(
                "S3 bucket is not configured. Set S3_BUCKET_NAME before using file uploads."
            )
        return bucket_name

    @staticmethod
    def _sanitize_filename(filename: Optional[str], *, fallback_extension: str = "bin") -> str:
        """Produce a filesystem/S3-safe filename fragment."""
        name = (filename or "file").strip()
        name = os.path.basename(name)
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
        if not name:
            name = f"file.{fallback_extension}"
        if "." not in name:
            name = f"{name}.{fallback_extension}"
        return name

    def _build_contributor_upload_key(
        self,
        *,
        program_code: str,
        contributor_id: int,
        category: str,
        original_filename: Optional[str],
    ) -> str:
        """
        Build a deterministic S3 key for contributor uploads.

        The timestamp uses the GMT+1 helper so the generated key reflects the
        expected business timezone in filenames and audit investigations.
        """
        timestamp = get_current_gmt_plus_one().strftime("%Y%m%d%H%M%S")
        safe_filename = self._sanitize_filename(original_filename)
        safe_program_code = re.sub(r"[^A-Za-z0-9_-]+", "_", (program_code or "PROGRAM").upper())
        random_token = uuid.uuid4().hex[:12]
        return (
            f"cooperative/programs/{safe_program_code}/contributors/{contributor_id}/"
            f"{category}/{timestamp}_{random_token}_{safe_filename}"
        )

    def _upload_contributor_file_if_present(
        self,
        *,
        program_code: str,
        contributor_id: int,
        category: str,
        upload: Optional[UploadFile],
    ) -> Optional[str]:
        """
        Upload an optional contributor file to S3 and return the stored URL.

        Transaction note
        ----------------
        Database writes remain atomic. S3 is an external system and is therefore
        outside true ACID scope. The service uploads only after database
        validations and record creation have already succeeded locally, then it
        commits the database once all uploads and updates complete successfully.
        """
        if upload is None:
            return None

        bucket_name = self._get_s3_bucket_name()
        object_name = self._build_contributor_upload_key(
            program_code=program_code,
            contributor_id=contributor_id,
            category=category,
            original_filename=upload.filename,
        )

        # Reset the file pointer just in case Starlette or previous logic has
        # already read from the file object.
        upload.file.seek(0)
        return upload_file_to_s3(upload.file, bucket_name, object_name)

    # ------------------------------------------------------------------
    # ONBOARDING
    # ------------------------------------------------------------------

    def onboard_contributor(
        self,
        payload: CooperativeContributorOnboardingCreate,
        *,
        kyc_document_file: Optional[UploadFile] = None,
        photo_file: Optional[UploadFile] = None,
        signatory_file: Optional[UploadFile] = None,
    ):
        """
        Atomically onboard a new contributor.

        Database ACID boundary
        ----------------------
        The following database writes occur in one transaction boundary:
        - create the linked ``User``
        - assign the contributor role
        - create the ``CooperativeContributor`` profile
        - optionally create bank-account and next-of-kin records
        - persist uploaded document/image URLs when multipart files are present

        Any exception rolls back the database transaction so the system does not
        end up with a partially-onboarded contributor.
        """
        normalized_email = self._normalize_email(payload.email)
        normalized_membership_no = self._normalize_membership_no(payload.membership_no)

        program = self._get_program_or_raise(payload.program_id)
        contributor_role = self._get_role_for_contributors()

        self._ensure_user_uniqueness(email=normalized_email, phone_number=payload.phone_number)
        self._ensure_membership_no_unique(
            program_id=payload.program_id,
            membership_no=normalized_membership_no,
        )
        self._validate_member_type_consistency(
            member_type=payload.member_type,
            former_staff_code=payload.former_staff_code,
            employment_end_date=payload.employment_end_date,
        )

        if payload.bank_account:
            self._get_bank_or_raise(payload.bank_account.bank_id)

        try:
            user = self.cooperative_contributor_repository.create_user(
                first_name=payload.first_name,
                last_name=payload.last_name,
                other_names=payload.other_names,
                email=normalized_email,
                phone_number=payload.phone_number,
                password_hash=get_password_hash(payload.password),
                is_verified=False,
                is_superuser=False,
            )

            self.cooperative_contributor_repository.assign_role(
                user_id=user.id,
                role_id=contributor_role.id,
            )

            contributor = self.cooperative_contributor_repository.create_contributor(
                program_id=payload.program_id,
                user_id=user.id,
                member_type=payload.member_type,
                member_status=CooperativeMemberStatus.PENDING_APPROVAL,
                membership_class=payload.membership_class,
                membership_no=normalized_membership_no,
                joined_on=payload.joined_on,
                organization_staff_code=payload.organization_staff_code,
                former_staff_code=payload.former_staff_code,
                employment_start_date=payload.employment_start_date,
                employment_end_date=payload.employment_end_date,
                former_department=payload.former_department,
                former_designation=payload.former_designation,
                monthly_contribution_amount=payload.monthly_contribution_amount,
                address=payload.address,
                id_document_type=payload.id_document_type,
                id_document_number=payload.id_document_number,
                kyc_document_url=payload.kyc_document_url,
                photo_url=payload.photo_url,
                signatory_url=payload.signatory_url,
            )

            if payload.bank_account:
                self.cooperative_contributor_repository.create_bank_account(
                    contributor_id=contributor.id,
                    bank_id=payload.bank_account.bank_id,
                    account_name=payload.bank_account.account_name,
                    account_number=payload.bank_account.account_number,
                    sort_code=payload.bank_account.sort_code,
                    iban=payload.bank_account.iban,
                    swift=payload.bank_account.swift,
                    is_primary=payload.bank_account.is_primary,
                )

            if payload.next_of_kin:
                self.cooperative_contributor_repository.create_next_of_kin(
                    contributor_id=contributor.id,
                    full_name=payload.next_of_kin.full_name,
                    relationship_to_member=payload.next_of_kin.relationship_to_member,
                    phone=payload.next_of_kin.phone,
                    email=payload.next_of_kin.email,
                    address=payload.next_of_kin.address,
                )

            # Multipart uploads override any direct URLs included in the JSON
            # payload. This gives the API a clear source of truth when files are
            # actually uploaded with the request.
            file_updates = {}
            uploaded_kyc_url = self._upload_contributor_file_if_present(
                program_code=program.code,
                contributor_id=contributor.id,
                category="kyc_documents",
                upload=kyc_document_file,
            )
            if uploaded_kyc_url:
                file_updates["kyc_document_url"] = uploaded_kyc_url

            uploaded_photo_url = self._upload_contributor_file_if_present(
                program_code=program.code,
                contributor_id=contributor.id,
                category="photos",
                upload=photo_file,
            )
            if uploaded_photo_url:
                file_updates["photo_url"] = uploaded_photo_url

            uploaded_signatory_url = self._upload_contributor_file_if_present(
                program_code=program.code,
                contributor_id=contributor.id,
                category="signatories",
                upload=signatory_file,
            )
            if uploaded_signatory_url:
                file_updates["signatory_url"] = uploaded_signatory_url

            if file_updates:
                self.cooperative_contributor_repository.update_contributor(contributor, **file_updates)

            self._write_audit_log(
                actor_user_id=None,
                model="CooperativeContributor",
                model_id=contributor.id,
                action=ActionEnum.CREATE,
                payload={
                    "event": "public_contributor_onboarding",
                    "program_id": payload.program_id,
                    "program_code": program.code,
                    "user_id": user.id,
                    "membership_no": normalized_membership_no,
                    "member_type": payload.member_type.value,
                    "membership_class": payload.membership_class.value,
                    "files_uploaded": {
                        "kyc_document_file": bool(kyc_document_file),
                        "photo_file": bool(photo_file),
                        "signatory_file": bool(signatory_file),
                    },
                },
            )

            self.cooperative_contributor_repository.commit()
        except Exception:
            self.cooperative_contributor_repository.rollback()
            raise

        contributor = self.cooperative_contributor_repository.get_contributor_by_id(contributor.id)
        return {
            "message": "Contributor onboarded successfully.",
            "contributor": self._serialize_contributor(contributor),
        }

    # ------------------------------------------------------------------
    # READS
    # ------------------------------------------------------------------

    def get_contributor(self, contributor_id: int):
        contributor = self._get_contributor_or_raise(contributor_id)
        return self._serialize_contributor(contributor)

    def get_my_contributor_profile(self, user_id: int):
        contributor = self._get_contributor_by_user_or_raise(user_id)
        return self._serialize_contributor(contributor)

    def list_contributors(
        self,
        *,
        program_id: Optional[int] = None,
        include_inactive: bool = False,
        skip: int = 0,
        limit: int = 100,
    ):
        items = self.cooperative_contributor_repository.list_contributors(
            program_id=program_id,
            include_inactive=include_inactive,
            skip=skip,
            limit=limit,
        )
        total = self.cooperative_contributor_repository.count_contributors(
            program_id=program_id,
            include_inactive=include_inactive,
        )
        return {
            "total": total,
            "items": [self._serialize_contributor(item) for item in items],
        }

    # ------------------------------------------------------------------
    # CLASSIFICATION / STATUS MANAGEMENT
    # ------------------------------------------------------------------

    def update_classification_status(
        self,
        contributor_id: int,
        payload: CooperativeContributorClassificationStatusUpdate,
        *,
        actor_user_id: Optional[int],
    ):
        contributor = self._get_contributor_or_raise(contributor_id)
        update_data = payload.model_dump(exclude_unset=True)

        target_member_type = update_data.get("member_type", contributor.member_type)
        target_former_staff_code = update_data.get(
            "former_staff_code", contributor.former_staff_code
        )
        target_employment_end_date = update_data.get(
            "employment_end_date", contributor.employment_end_date
        )

        self._validate_member_type_consistency(
            member_type=target_member_type,
            former_staff_code=target_former_staff_code,
            employment_end_date=target_employment_end_date,
        )

        before = {
            "member_type": contributor.member_type.value,
            "membership_class": contributor.membership_class.value,
            "member_status": contributor.member_status.value,
            "former_staff_code": contributor.former_staff_code,
            "employment_end_date": contributor.employment_end_date,
            "former_department": contributor.former_department,
            "former_designation": contributor.former_designation,
        }

        try:
            self.cooperative_contributor_repository.update_contributor(contributor, **update_data)
            self._write_audit_log(
                actor_user_id=actor_user_id,
                model="CooperativeContributor",
                model_id=contributor.id,
                action=ActionEnum.UPDATE,
                payload={
                    "event": "classification_status_update",
                    "before": before,
                    "after": {
                        "member_type": contributor.member_type.value,
                        "membership_class": contributor.membership_class.value,
                        "member_status": contributor.member_status.value,
                        "former_staff_code": contributor.former_staff_code,
                        "employment_end_date": contributor.employment_end_date,
                        "former_department": contributor.former_department,
                        "former_designation": contributor.former_designation,
                    },
                },
            )
            self.cooperative_contributor_repository.commit()
        except Exception:
            self.cooperative_contributor_repository.rollback()
            raise

        contributor = self.cooperative_contributor_repository.get_contributor_by_id(contributor.id)
        return self._serialize_contributor(contributor)

    # ------------------------------------------------------------------
    # KYC / COMPLIANCE
    # ------------------------------------------------------------------

    def submit_kyc(
        self,
        contributor_id: int,
        payload: CooperativeContributorKycSubmission,
        *,
        actor_user_id: Optional[int],
    ):
        contributor = self._get_contributor_or_raise(contributor_id)
        update_data = payload.model_dump(exclude_unset=True)
        update_data.update(
            {
                "kyc_verification_status": CooperativeVerificationStatus.PENDING,
                "kyc_verified_by_user_id": None,
                "kyc_verified_at": None,
            }
        )

        try:
            self.cooperative_contributor_repository.update_contributor(contributor, **update_data)
            self._write_audit_log(
                actor_user_id=actor_user_id,
                model="CooperativeContributor",
                model_id=contributor.id,
                action=ActionEnum.UPDATE,
                payload={
                    "event": "kyc_submission",
                    "fields": list(payload.model_dump(exclude_unset=True).keys()),
                },
            )
            self.cooperative_contributor_repository.commit()
        except Exception:
            self.cooperative_contributor_repository.rollback()
            raise

        contributor = self.cooperative_contributor_repository.get_contributor_by_id(contributor.id)
        return self._serialize_contributor(contributor)

    def review_kyc(
        self,
        contributor_id: int,
        payload: CooperativeContributorKycReview,
        *,
        actor_user_id: int,
    ):
        contributor = self._get_contributor_or_raise(contributor_id)
        verified_at = get_current_gmt_plus_one()

        try:
            self.cooperative_contributor_repository.update_contributor(
                contributor,
                kyc_verification_status=payload.verification_status,
                kyc_verified_by_user_id=actor_user_id,
                kyc_verified_at=verified_at,
            )
            self._write_audit_log(
                actor_user_id=actor_user_id,
                model="CooperativeContributor",
                model_id=contributor.id,
                action=ActionEnum.UPDATE,
                payload={
                    "event": "kyc_review",
                    "verification_status": payload.verification_status.value,
                    "note": payload.note,
                    "verified_at": verified_at,
                },
            )
            self.cooperative_contributor_repository.commit()
        except Exception:
            self.cooperative_contributor_repository.rollback()
            raise

        contributor = self.cooperative_contributor_repository.get_contributor_by_id(contributor.id)
        return self._serialize_contributor(contributor)

    # ------------------------------------------------------------------
    # PROFILE MAINTENANCE
    # ------------------------------------------------------------------

    def update_profile(
        self,
        contributor_id: int,
        payload: CooperativeContributorProfileUpdate,
        *,
        actor_user_id: Optional[int],
    ):
        contributor = self._get_contributor_or_raise(contributor_id)
        update_data = payload.model_dump(exclude_unset=True)

        user_updates = {}
        for field in ("first_name", "last_name", "other_names", "email", "phone_number"):
            if field in update_data:
                user_updates[field] = update_data.pop(field)

        if "email" in user_updates and user_updates["email"] is not None:
            user_updates["email"] = self._normalize_email(user_updates["email"])

        if user_updates:
            self._ensure_user_uniqueness(
                email=user_updates.get("email"),
                phone_number=user_updates.get("phone_number"),
                exclude_user_id=contributor.user_id,
            )

        target_member_type = contributor.member_type
        target_former_staff_code = update_data.get(
            "former_staff_code", contributor.former_staff_code
        )
        target_employment_end_date = update_data.get(
            "employment_end_date", contributor.employment_end_date
        )
        self._validate_member_type_consistency(
            member_type=target_member_type,
            former_staff_code=target_former_staff_code,
            employment_end_date=target_employment_end_date,
        )

        try:
            if user_updates:
                self.cooperative_contributor_repository.update_user(contributor.user, **user_updates)

            if update_data:
                if "membership_no" in update_data and update_data["membership_no"] is not None:
                    update_data["membership_no"] = self._normalize_membership_no(update_data["membership_no"])
                    self._ensure_membership_no_unique(
                        program_id=contributor.program_id,
                        membership_no=update_data["membership_no"],
                        exclude_contributor_id=contributor.id,
                    )
                self.cooperative_contributor_repository.update_contributor(contributor, **update_data)

            self._write_audit_log(
                actor_user_id=actor_user_id,
                model="CooperativeContributor",
                model_id=contributor.id,
                action=ActionEnum.UPDATE,
                payload={
                    "event": "profile_update",
                    "user_fields": list(user_updates.keys()),
                    "contributor_fields": list(update_data.keys()),
                },
            )
            self.cooperative_contributor_repository.commit()
        except Exception:
            self.cooperative_contributor_repository.rollback()
            raise

        contributor = self.cooperative_contributor_repository.get_contributor_by_id(contributor.id)
        return self._serialize_contributor(contributor)

    def update_my_profile(self, user_id: int, payload: CooperativeContributorProfileUpdate):
        contributor = self._get_contributor_by_user_or_raise(user_id)
        return self.update_profile(contributor.id, payload, actor_user_id=user_id)

    # ------------------------------------------------------------------
    # BANK ACCOUNT MAINTENANCE
    # ------------------------------------------------------------------

    def upsert_bank_account(
        self,
        contributor_id: int,
        payload: CooperativeContributorBankAccountUpdate,
        *,
        actor_user_id: Optional[int],
    ):
        contributor = self._get_contributor_or_raise(contributor_id)
        update_data = payload.model_dump(exclude_unset=True)

        existing_account = contributor.bank_account
        bank_id = update_data.get("bank_id", existing_account.bank_id if existing_account else None)
        if bank_id is None:
            raise ValueError("bank_id is required when creating a contributor bank account.")
        self._get_bank_or_raise(bank_id)

        if not existing_account:
            missing_fields = [
                field for field in ("account_name", "account_number") if not update_data.get(field)
            ]
            if missing_fields:
                raise ValueError(
                    "The following fields are required when creating a bank account: "
                    f"{', '.join(missing_fields)}."
                )

        try:
            if existing_account:
                self.cooperative_contributor_repository.update_bank_account(existing_account, **update_data)
            else:
                self.cooperative_contributor_repository.create_bank_account(
                    contributor_id=contributor.id,
                    bank_id=bank_id,
                    account_name=update_data["account_name"],
                    account_number=update_data["account_number"],
                    sort_code=update_data.get("sort_code"),
                    iban=update_data.get("iban"),
                    swift=update_data.get("swift"),
                    is_primary=update_data.get("is_primary", True),
                )

            self._write_audit_log(
                actor_user_id=actor_user_id,
                model="CooperativeContributorBankAccount",
                model_id=contributor.id,
                action=ActionEnum.UPDATE,
                payload={
                    "event": "bank_account_upsert",
                    "bank_id": bank_id,
                    "fields": list(update_data.keys()),
                },
            )
            self.cooperative_contributor_repository.commit()
        except Exception:
            self.cooperative_contributor_repository.rollback()
            raise

        contributor = self.cooperative_contributor_repository.get_contributor_by_id(contributor.id)
        return self._serialize_contributor(contributor)

    def upsert_my_bank_account(
        self,
        user_id: int,
        payload: CooperativeContributorBankAccountUpdate,
    ):
        contributor = self._get_contributor_by_user_or_raise(user_id)
        return self.upsert_bank_account(contributor.id, payload, actor_user_id=user_id)

    # ------------------------------------------------------------------
    # NEXT-OF-KIN MAINTENANCE
    # ------------------------------------------------------------------

    def upsert_next_of_kin(
        self,
        contributor_id: int,
        payload: CooperativeContributorNextOfKinUpdate,
        *,
        actor_user_id: Optional[int],
    ):
        contributor = self._get_contributor_or_raise(contributor_id)
        update_data = payload.model_dump(exclude_unset=True)
        existing = contributor.next_of_kin

        if not existing and not update_data.get("full_name"):
            raise ValueError("full_name is required when creating next-of-kin details.")

        try:
            if existing:
                self.cooperative_contributor_repository.update_next_of_kin(existing, **update_data)
            else:
                self.cooperative_contributor_repository.create_next_of_kin(
                    contributor_id=contributor.id,
                    full_name=update_data["full_name"],
                    relationship_to_member=update_data.get("relationship_to_member"),
                    phone=update_data.get("phone"),
                    email=update_data.get("email"),
                    address=update_data.get("address"),
                )

            self._write_audit_log(
                actor_user_id=actor_user_id,
                model="CooperativeContributorNextOfKin",
                model_id=contributor.id,
                action=ActionEnum.UPDATE,
                payload={
                    "event": "next_of_kin_upsert",
                    "fields": list(update_data.keys()),
                },
            )
            self.cooperative_contributor_repository.commit()
        except Exception:
            self.cooperative_contributor_repository.rollback()
            raise

        contributor = self.cooperative_contributor_repository.get_contributor_by_id(contributor.id)
        return self._serialize_contributor(contributor)

    def upsert_my_next_of_kin(
        self,
        user_id: int,
        payload: CooperativeContributorNextOfKinUpdate,
    ):
        contributor = self._get_contributor_by_user_or_raise(user_id)
        return self.upsert_next_of_kin(contributor.id, payload, actor_user_id=user_id)
