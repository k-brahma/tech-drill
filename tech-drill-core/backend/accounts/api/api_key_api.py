import uuid
from typing import List

from django.shortcuts import get_object_or_404
from ninja import Router, Status

from ..auth import AuthBearer
from ..models import APIKey
from ..schemas import APIKeyCreateSchema, APIKeySchema

router = Router()
auth_bearer = AuthBearer()


@router.get('/', auth=auth_bearer, response=List[APIKeySchema])
def list_api_keys(request):
    """List all API keys for the authenticated user"""
    api_keys = APIKey.objects.filter(user=request.auth)
    return [
        APIKeySchema(
            id=key.id,
            name=key.name,
            suffix=key.get_suffix(),
            is_active=key.is_active,
            created_at=key.created_at,
            last_used_at=key.last_used_at,
            expires_at=key.expires_at,
        )
        for key in api_keys
    ]


@router.post('/', auth=auth_bearer, response={201: dict})
def create_api_key(request, data: APIKeyCreateSchema):
    """Create a new API key"""
    api_key = APIKey.objects.create(user=request.auth, name=data.name, expires_at=data.expires_at)

    # Return the full key only on creation
    return Status(
        201,
        {
            'id': str(api_key.id),
            'name': api_key.name,
            'key': api_key.key,  # Full key shown only once
            'suffix': api_key.get_suffix(),
            'created_at': api_key.created_at.isoformat(),
        },
    )


@router.delete('/{key_id}', auth=auth_bearer, response={204: None})
def delete_api_key(request, key_id: uuid.UUID):
    """Delete an API key"""
    api_key = get_object_or_404(APIKey, id=key_id, user=request.auth)
    api_key.delete()
    return Status(204, None)


@router.patch('/{key_id}/deactivate', auth=auth_bearer, response=APIKeySchema)
def deactivate_api_key(request, key_id: uuid.UUID):
    """Deactivate an API key"""
    api_key = get_object_or_404(APIKey, id=key_id, user=request.auth)
    api_key.is_active = False
    api_key.save()

    return APIKeySchema(
        id=api_key.id,
        name=api_key.name,
        suffix=api_key.get_suffix(),
        is_active=api_key.is_active,
        created_at=api_key.created_at,
        last_used_at=api_key.last_used_at,
        expires_at=api_key.expires_at,
    )


@router.patch('/{key_id}/activate', auth=auth_bearer, response=APIKeySchema)
def activate_api_key(request, key_id: uuid.UUID):
    """Activate an API key"""
    api_key = get_object_or_404(APIKey, id=key_id, user=request.auth)
    api_key.is_active = True
    api_key.save()

    return APIKeySchema(
        id=api_key.id,
        name=api_key.name,
        suffix=api_key.get_suffix(),
        is_active=api_key.is_active,
        created_at=api_key.created_at,
        last_used_at=api_key.last_used_at,
        expires_at=api_key.expires_at,
    )
