import base64
from io import BytesIO
from typing import List

import pyotp
import qrcode
from ninja import Router, Schema
from ninja.errors import HttpError

from ..auth import AuthBearer
from ..models import MFASettings
from ..schemas import ErrorSchema

router = Router()
auth_bearer = AuthBearer()


# MFA Schemas
class MFASetupResponse(Schema):
    qr_code: str
    secret: str
    backup_codes: List[str]


class MFAVerifyRequest(Schema):
    code: str


class MFAStatusResponse(Schema):
    enabled: bool
    backup_codes_remaining: int


@router.post('/setup', auth=auth_bearer, response={200: MFASetupResponse, 400: ErrorSchema})
def setup_mfa(request):
    """MFA設定を開始する"""
    user = request.auth

    # 既存の設定があれば削除
    MFASettings.objects.filter(user=user).delete()

    # 新しいシークレットキー生成
    secret = pyotp.random_base32()

    # QRコード生成
    totp_uri = pyotp.totp.TOTP(secret).provisioning_uri(name=user.email, issuer_name='TechDrill')

    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(totp_uri)
    qr.make(fit=True)

    img = qr.make_image(fill_color='black', back_color='white')
    buffer = BytesIO()
    img.save(buffer, format='PNG')
    qr_code_base64 = base64.b64encode(buffer.getvalue()).decode()

    # MFA設定を作成（まだ無効状態）
    mfa_settings = MFASettings(user=user, is_enabled=False)
    mfa_settings.set_encrypted_secret(secret)
    mfa_settings.save()

    # バックアップコード生成
    backup_codes = mfa_settings.generate_backup_codes()

    return MFASetupResponse(
        qr_code=f'data:image/png;base64,{qr_code_base64}', secret=secret, backup_codes=backup_codes
    )


@router.post('/verify', auth=auth_bearer, response={200: dict, 400: ErrorSchema})
def verify_mfa(request, data: MFAVerifyRequest):
    """TOTPコードを検証してMFAを有効化"""
    user = request.auth

    try:
        mfa_settings = user.mfa_settings
    except MFASettings.DoesNotExist:
        raise HttpError(400, 'MFA setup not found')

    # TOTP検証
    totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
    if totp.verify(data.code, valid_window=1):
        mfa_settings.is_enabled = True
        mfa_settings.save()
        return {'success': True, 'message': 'MFA has been enabled successfully'}

    raise HttpError(400, 'Invalid code')


@router.post('/disable', auth=auth_bearer, response={200: dict, 400: ErrorSchema})
def disable_mfa(request, data: MFAVerifyRequest):
    """MFAを無効化"""
    user = request.auth

    try:
        mfa_settings = user.mfa_settings
    except MFASettings.DoesNotExist:
        raise HttpError(400, 'MFA not enabled')

    # 現在のコードで本人確認
    totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
    if totp.verify(data.code, valid_window=1) or mfa_settings.consume_backup_code(data.code):
        mfa_settings.delete()
        return {'success': True, 'message': 'MFA has been disabled'}

    raise HttpError(401, 'Invalid code')


@router.get('/status', auth=auth_bearer, response=MFAStatusResponse)
def get_mfa_status(request):
    """MFA設定状態を取得"""
    user = request.auth

    try:
        mfa_settings = user.mfa_settings
        return MFAStatusResponse(
            enabled=mfa_settings.is_enabled, backup_codes_remaining=len(mfa_settings.backup_codes)
        )
    except MFASettings.DoesNotExist:
        return MFAStatusResponse(enabled=False, backup_codes_remaining=0)


@router.post('/regenerate-backup-codes', auth=auth_bearer, response={200: dict, 400: ErrorSchema})
def regenerate_backup_codes(request, data: MFAVerifyRequest):
    """バックアップコードを再生成"""
    user = request.auth

    try:
        mfa_settings = user.mfa_settings
    except MFASettings.DoesNotExist:
        raise HttpError(400, 'MFA not enabled')

    # 現在のコードで本人確認
    totp = pyotp.TOTP(mfa_settings.get_decrypted_secret())
    if totp.verify(data.code, valid_window=1):
        backup_codes = mfa_settings.generate_backup_codes()
        return {
            'success': True,
            'backup_codes': backup_codes,
            'message': 'New backup codes generated',
        }

    raise HttpError(401, 'Invalid code')
