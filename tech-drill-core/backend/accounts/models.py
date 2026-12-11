import secrets
import uuid

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone

from .crypto import decrypt_secret, encrypt_secret


class CustomUserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('The Email field must be set')
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        return self.create_user(email, password, **extra_fields)


class CustomUser(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    # Profile fields
    full_name = models.CharField(max_length=255, blank=True)
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)

    # Email verification
    email_verified = models.BooleanField(default=False)
    email_verification_token = models.CharField(max_length=255, blank=True, null=True)
    email_verification_sent_at = models.DateTimeField(blank=True, null=True)

    # Password reset fields
    password_reset_token = models.CharField(max_length=255, blank=True, null=True)
    password_reset_sent_at = models.DateTimeField(blank=True, null=True)

    # OAuth fields
    google_id = models.CharField(max_length=255, blank=True, null=True, unique=True)
    oauth_provider = models.CharField(max_length=50, blank=True, null=True)

    # Timezone field
    timezone = models.CharField(max_length=50, default='Asia/Tokyo', help_text='User timezone')
    locale = models.CharField(max_length=10, default='ja', help_text='Preferred UI locale')

    # 猶予期間方式だった頃の削除予約。削除は確認直後に即時行うので新しく入ることはなく、
    # 残っている予約だけを定期ジョブ（delete_due_accounts）が消す。予約が 0 件なのを
    # 本番で確かめたら、ジョブごと削除してよい。
    deletion_requested_at = models.DateTimeField(blank=True, null=True)
    deletion_scheduled_for = models.DateTimeField(blank=True, null=True, db_index=True)

    objects = CustomUserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    def __str__(self):
        return self.email


class MFASettings(models.Model):
    """二段階認証の設定"""

    user = models.OneToOneField(CustomUser, on_delete=models.CASCADE, related_name='mfa_settings')
    secret_key = models.CharField(max_length=255)  # Now stores encrypted secret
    is_enabled = models.BooleanField(default=False)
    backup_codes = models.JSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = 'MFA Setting'
        verbose_name_plural = 'MFA Settings'

    def get_decrypted_secret(self):
        """TOTPシークレットを復号化して返す"""
        return decrypt_secret(self.secret_key)

    def set_encrypted_secret(self, value):
        """TOTPシークレットを暗号化して保存"""
        self.secret_key = encrypt_secret(value)

    def consume_backup_code(self, code):
        """バックアップコードを使用する（ハッシュ化対応）"""
        # バックアップコードのリストをコピー（元のリストを変更しない）
        remaining_codes = self.backup_codes.copy()

        for i, hashed_code in enumerate(self.backup_codes):
            if check_password(code, hashed_code):
                # 使用したコードを削除
                remaining_codes.pop(i)
                self.backup_codes = remaining_codes
                self.save()
                return True
        return False

    def generate_backup_codes(self, count=8):
        """新しいバックアップコードを生成（ハッシュ化対応）"""
        plain_codes = []  # ユーザーに返す平文コード
        hashed_codes = []  # データベースに保存するハッシュ化コード

        for _ in range(count):
            code = ''.join(secrets.choice('0123456789') for _ in range(8))
            formatted = f'{code[:4]}-{code[4:]}'
            plain_codes.append(formatted)
            # ハッシュ化して保存
            hashed_codes.append(make_password(formatted))

        self.backup_codes = hashed_codes
        self.save()
        return plain_codes  # 生成時のみ平文を返す

    def __str__(self):
        return f'MFA Settings for {self.user.email}'


class APIKey(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='api_keys')
    name = models.CharField(max_length=255, help_text='Description of the API key usage')
    key = models.CharField(max_length=128, unique=True, db_index=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, help_text='Optional expiration date')

    class Meta:
        db_table = 'accounts_api_key'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user.email} - {self.name} (...{self.get_suffix()})'

    @classmethod
    def generate_key(cls):
        """Generate a secure random API key"""
        return f'sk_{secrets.token_urlsafe(48)}'

    def save(self, *args, **kwargs):
        if not self.key:
            self.key = self.generate_key()
        super().save(*args, **kwargs)

    def get_suffix(self):
        """Return the last 4 characters for display purposes."""
        return self.key[-4:]

    def is_valid(self):
        """Check if the API key is valid"""
        if not self.is_active:
            return False
        if self.expires_at and self.expires_at < timezone.now():
            return False
        return True

    def update_last_used(self):
        """Update the last used timestamp"""
        self.last_used_at = timezone.now()
        self.save(update_fields=['last_used_at'])


class AccountDeletionRequest(models.Model):
    """アカウント削除確認メールのトークンを管理する。

    責務境界:

    - 削除確認メールに載せるトークンの **ハッシュ値** だけを保持する。生トークンは保存しない。
    - トークンは ``secrets.token_urlsafe`` 由来の CSPRNG で、``SECRET_KEY`` に依存しない。
    - 有効期限 / 使用済み / 無効化 を別カラムで持ち、1 回限りの使用を保証する。

    確認画面でトークンを消費すると、アカウントはその場で物理削除される
    （このモデルの行もユーザーと一緒に CASCADE で消える）。
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='deletion_requests')
    token_hash = models.CharField(max_length=128, unique=True, db_index=True)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)
    requested_ip = models.GenericIPAddressField(null=True, blank=True)
    requested_user_agent = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'AccountDeletionRequest for {self.user_id} ({self.created_at:%Y-%m-%d %H:%M})'

    def is_consumable(self, now=None):
        """このトークンが確認 POST に使える状態かを返す。

        :return: 未使用かつ未無効化かつ期限内なら ``True``。
        """
        now = now or timezone.now()
        return self.used_at is None and self.invalidated_at is None and self.expires_at > now


class AccountDeletionAuditLog(models.Model):
    """アカウント削除フローの監査ログ。

    物理削除後もイベントを参照できるよう、``CustomUser`` への FK は持たず、
    ``user_id_text`` に UUID を文字列として保存する。生メールアドレスや
    トークンは保存しない。IP / UA / 失敗理由などは ``detail`` JSON に入れる。
    """

    REQUESTED = 'requested'
    RATE_LIMITED = 'rate_limited'
    PURGE_STARTED = 'purge_started'
    PURGE_SUCCEEDED = 'purge_succeeded'
    PURGE_FAILED = 'purge_failed'
    FILE_DELETE_FAILED = 'file_delete_failed'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user_id_text = models.CharField(max_length=36, db_index=True)
    event_type = models.CharField(max_length=40)
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.event_type} for {self.user_id_text} ({self.created_at:%Y-%m-%d %H:%M})'
