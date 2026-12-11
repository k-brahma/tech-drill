import uuid

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.utils import timezone

from accounts.models import MFASettings

User = get_user_model()


@pytest.mark.django_db
class TestCustomUserManager:
    def test_create_user_success(self):
        email = 'test@example.com'
        password = 'testpassword123'
        user = User.objects.create_user(email=email, password=password)

        assert user.email == email
        assert user.check_password(password)
        assert user.is_active is True
        assert user.is_staff is False
        assert user.is_superuser is False
        assert isinstance(user.id, uuid.UUID)

    def test_create_user_without_email_raises_error(self):
        with pytest.raises(ValueError, match='The Email field must be set'):
            User.objects.create_user(email='', password='testpassword123')

    def test_create_user_normalizes_email(self):
        email = 'Test@EXAMPLE.COM'
        user = User.objects.create_user(email=email, password='testpassword123')
        assert user.email == 'Test@example.com'

    def test_create_user_with_extra_fields(self):
        email = 'test@example.com'
        full_name = 'Test User'
        user = User.objects.create_user(
            email=email, password='testpassword123', full_name=full_name
        )
        assert user.full_name == full_name

    def test_create_superuser_success(self):
        email = 'superuser_test@example.com'
        password = 'adminpassword123'
        user = User.objects.create_superuser(email=email, password=password)

        assert user.email == email
        assert user.check_password(password)
        assert user.is_active is True
        assert user.is_staff is True
        assert user.is_superuser is True

    def test_create_superuser_with_is_staff_false_raises_error(self):
        with pytest.raises(ValueError, match='Superuser must have is_staff=True'):
            User.objects.create_superuser(
                email='superuser_staff_test@example.com',
                password='adminpassword123',
                is_staff=False,
            )

    def test_create_superuser_with_is_superuser_false_raises_error(self):
        with pytest.raises(ValueError, match='Superuser must have is_superuser=True'):
            User.objects.create_superuser(
                email='superuser_perm_test@example.com',
                password='adminpassword123',
                is_superuser=False,
            )


@pytest.mark.django_db
class TestCustomUser:
    def test_str_method(self):
        email = 'test@example.com'
        user = User.objects.create_user(email=email, password='testpassword123')
        assert str(user) == email

    def test_unique_email_constraint(self):
        email = 'unique@example.com'
        User.objects.create_user(email=email, password='testpassword123')

        with pytest.raises(IntegrityError):
            User.objects.create_user(email=email, password='anotherpassword123')

    def test_default_field_values(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')

        assert user.is_active is True
        assert user.is_staff is False
        assert user.email_verified is False
        assert user.full_name == ''
        assert not user.avatar
        assert user.email_verification_token is None
        assert user.email_verification_sent_at is None
        assert user.password_reset_token is None
        assert user.password_reset_sent_at is None
        assert user.google_id is None
        assert user.oauth_provider is None

    def test_date_joined_auto_now_add(self):
        before = timezone.now()
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        after = timezone.now()

        assert before <= user.date_joined <= after

    def test_avatar_upload_to(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        assert user._meta.get_field('avatar').upload_to == 'avatars/'

    def test_unique_google_id_constraint(self):
        google_id = 'google123'
        User.objects.create_user(
            email='user1@example.com', password='testpassword123', google_id=google_id
        )

        with pytest.raises(IntegrityError):
            User.objects.create_user(
                email='user2@example.com', password='testpassword123', google_id=google_id
            )

    def test_username_field(self):
        assert User.USERNAME_FIELD == 'email'

    def test_required_fields(self):
        assert User.REQUIRED_FIELDS == []

    def test_uuid_primary_key(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        assert isinstance(user.id, uuid.UUID)
        assert user.id.version == 4


@pytest.mark.django_db
class TestMFASettings:
    def test_create_mfa_settings(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('JBSWY3DPEHPK3PXP')
        mfa_settings.save()

        assert mfa_settings.user == user
        assert mfa_settings.get_decrypted_secret() == 'JBSWY3DPEHPK3PXP'
        assert mfa_settings.is_enabled is False
        assert mfa_settings.backup_codes == []
        assert mfa_settings.created_at is not None
        assert mfa_settings.updated_at is not None

    def test_str_method(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('JBSWY3DPEHPK3PXP')
        mfa_settings.save()
        assert str(mfa_settings) == 'MFA Settings for test@example.com'

    def test_one_to_one_relationship(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('JBSWY3DPEHPK3PXP')
        mfa_settings.save()

        # 関係を確認
        assert user.mfa_settings == mfa_settings
        assert mfa_settings.user == user

        # 同じユーザーで2つ目のMFA設定を作成しようとするとエラー
        with pytest.raises(IntegrityError):
            mfa_settings2 = MFASettings(
                user=user,
            )
            mfa_settings2.set_encrypted_secret('ANOTHER_SECRET')
            mfa_settings2.save()

    def test_generate_backup_codes(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('JBSWY3DPEHPK3PXP')
        mfa_settings.save()

        # バックアップコード生成
        codes = mfa_settings.generate_backup_codes()

        assert len(codes) == 8
        assert len(mfa_settings.backup_codes) == 8

        # フォーマットの確認（XXXX-XXXX）
        for code in codes:
            assert len(code) == 9  # 8文字 + ハイフン
            assert code[4] == '-'
            assert code[:4].isdigit()
            assert code[5:].isdigit()

        # データベースに保存されているか確認（ハッシュ化されている）
        mfa_settings.refresh_from_db()
        assert len(mfa_settings.backup_codes) == 8
        # 保存されたコードはハッシュ化されているため、平文とは異なる
        for hashed_code in mfa_settings.backup_codes:
            assert hashed_code != codes[0]  # ハッシュは平文とは異なる

    def test_generate_backup_codes_custom_count(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('JBSWY3DPEHPK3PXP')
        mfa_settings.save()

        # カスタム個数でバックアップコード生成
        codes = mfa_settings.generate_backup_codes(count=10)

        assert len(codes) == 10
        assert len(mfa_settings.backup_codes) == 10

    def test_consume_backup_code_success(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('JBSWY3DPEHPK3PXP')
        mfa_settings.save()

        # バックアップコード生成（平文が返される）
        plain_codes = mfa_settings.generate_backup_codes()
        initial_count = len(mfa_settings.backup_codes)  # ハッシュ化されたコードの数
        code_to_use = plain_codes[0]

        # バックアップコードを使用
        result = mfa_settings.consume_backup_code(code_to_use)

        assert result is True
        assert len(mfa_settings.backup_codes) == initial_count - 1
        # ハッシュ化されているため、平文との直接比較はできない

        # データベースに保存されているか確認
        mfa_settings.refresh_from_db()
        assert len(mfa_settings.backup_codes) == initial_count - 1

    def test_consume_backup_code_invalid(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('JBSWY3DPEHPK3PXP')
        mfa_settings.save()

        # バックアップコード生成
        codes = mfa_settings.generate_backup_codes()
        initial_count = len(codes)

        # 無効なコードを使用
        result = mfa_settings.consume_backup_code('9999-9999')

        assert result is False
        assert len(mfa_settings.backup_codes) == initial_count

    def test_consume_backup_code_twice(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('JBSWY3DPEHPK3PXP')
        mfa_settings.save()

        # バックアップコード生成（平文が返される）
        plain_codes = mfa_settings.generate_backup_codes()
        code_to_use = plain_codes[0]

        # 1回目の使用
        result1 = mfa_settings.consume_backup_code(code_to_use)
        assert result1 is True

        # 2回目の使用（すでに消費済み）
        result2 = mfa_settings.consume_backup_code(code_to_use)
        assert result2 is False

    def test_cascade_delete(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('JBSWY3DPEHPK3PXP')
        mfa_settings.save()

        # ユーザーを削除するとMFA設定も削除される
        user_id = user.id
        mfa_id = mfa_settings.id
        user.delete()

        assert not User.objects.filter(id=user_id).exists()
        assert not MFASettings.objects.filter(id=mfa_id).exists()

    def test_timestamps(self):
        user = User.objects.create_user(email='test@example.com', password='testpassword123')

        before = timezone.now()
        mfa_settings = MFASettings(
            user=user,
        )
        mfa_settings.set_encrypted_secret('JBSWY3DPEHPK3PXP')
        mfa_settings.save()
        after = timezone.now()

        # created_atの確認
        assert before <= mfa_settings.created_at <= after
        assert before <= mfa_settings.updated_at <= after
        # 初期作成時はcreated_atとupdated_atはほぼ同じ（マイクロ秒の差は許容）
        time_diff = abs((mfa_settings.created_at - mfa_settings.updated_at).total_seconds())
        assert time_diff < 0.01  # 10ミリ秒以内

        # 更新後のupdated_atの確認
        mfa_settings.is_enabled = True
        mfa_settings.save()

        assert mfa_settings.updated_at > mfa_settings.created_at
