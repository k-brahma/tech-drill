"""API キー関連エンドポイントを検証する。"""

import json
import uuid
from datetime import timedelta

from django.test import Client, TestCase
from django.utils import timezone

from accounts.auth import get_tokens_for_user
from accounts.auth_api_key import APIKeyAuth
from accounts.models import APIKey, CustomUser


class APIKeyModelTest(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(email='test@example.com', password='testpass123')

    def test_api_key_creation(self):
        """Test API key is created with correct format"""
        api_key = APIKey.objects.create(user=self.user, name='Test Key')

        self.assertTrue(api_key.key.startswith('sk_'))
        self.assertEqual(api_key.user, self.user)
        self.assertTrue(api_key.is_active)

    def test_api_key_uniqueness(self):
        """Test that API keys are unique"""
        key1 = APIKey.objects.create(user=self.user, name='Key 1')
        key2 = APIKey.objects.create(user=self.user, name='Key 2')

        self.assertNotEqual(key1.key, key2.key)

    def test_api_key_is_valid(self):
        """Test API key validation"""
        # Active key
        api_key = APIKey.objects.create(user=self.user, name='Test Key')
        self.assertTrue(api_key.is_valid())

        # Inactive key
        api_key.is_active = False
        api_key.save()
        self.assertFalse(api_key.is_valid())

        # Expired key
        api_key.is_active = True
        api_key.expires_at = timezone.now() - timedelta(hours=1)
        api_key.save()
        self.assertFalse(api_key.is_valid())

    def test_update_last_used(self):
        """Test updating last used timestamp"""
        api_key = APIKey.objects.create(user=self.user, name='Test Key')

        self.assertIsNone(api_key.last_used_at)

        api_key.update_last_used()
        api_key.refresh_from_db()

        self.assertIsNotNone(api_key.last_used_at)
        self.assertTrue((timezone.now() - api_key.last_used_at).total_seconds() < 1)

    def test_get_suffix(self):
        """Test suffix helper for display"""
        api_key = APIKey.objects.create(user=self.user, name='Test Key')

        self.assertEqual(api_key.get_suffix(), api_key.key[-4:])


class APIKeyAuthTest(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            email='test@example.com', password='testpass123', email_verified=True
        )
        self.api_key = APIKey.objects.create(user=self.user, name='Test Key')
        self.auth = APIKeyAuth()

    def test_authenticate_with_valid_key(self):
        """Test authentication with valid API key"""
        request = type('Request', (), {})()
        authenticated_user = self.auth.authenticate(request, self.api_key.key)

        self.assertEqual(authenticated_user, self.user)

    def test_authenticate_with_invalid_key(self):
        """Test authentication with invalid API key"""
        request = type('Request', (), {})()
        authenticated_user = self.auth.authenticate(request, 'invalid_key')

        self.assertIsNone(authenticated_user)

    def test_authenticate_with_inactive_key(self):
        """Test authentication with inactive API key"""
        self.api_key.is_active = False
        self.api_key.save()

        request = type('Request', (), {})()
        authenticated_user = self.auth.authenticate(request, self.api_key.key)

        self.assertIsNone(authenticated_user)

    def test_authenticate_with_expired_key(self):
        """Test authentication with expired API key"""
        self.api_key.expires_at = timezone.now() - timedelta(hours=1)
        self.api_key.save()

        request = type('Request', (), {})()
        authenticated_user = self.auth.authenticate(request, self.api_key.key)

        self.assertIsNone(authenticated_user)


class APIKeyEndpointsTest(TestCase):
    """Test API key management endpoints in api_key_api.py"""

    def setUp(self):
        self.client = Client()
        self.user = CustomUser.objects.create_user(
            email='apiuser@example.com', password='testpass123', email_verified=True
        )
        # Get JWT token for authentication
        tokens = get_tokens_for_user(self.user)
        self.token = tokens['access']

    def test_list_api_keys(self):
        """Test GET /api/auth/api-keys/ - List all API keys"""
        # Create some API keys
        APIKey.objects.create(user=self.user, name='Key 1')
        APIKey.objects.create(user=self.user, name='Key 2')

        response = self.client.get('/api/auth/api-keys/', HTTP_AUTHORIZATION=f'Bearer {self.token}')

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 2)
        # API keys may be returned in any order, so check both are present
        names = [key['name'] for key in data]
        self.assertIn('Key 1', names)
        self.assertIn('Key 2', names)
        # Verify full key is not exposed
        self.assertNotIn('key', data[0])

    def test_list_api_keys_empty(self):
        """Test listing API keys when user has none"""
        response = self.client.get('/api/auth/api-keys/', HTTP_AUTHORIZATION=f'Bearer {self.token}')

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data), 0)

    def test_create_api_key(self):
        """Test POST /api/auth/api-keys/ - Create new API key"""
        response = self.client.post(
            '/api/auth/api-keys/',
            data=json.dumps({'name': 'New Test Key', 'expires_at': None}),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.token}',
        )

        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data['name'], 'New Test Key')
        self.assertTrue(data['key'].startswith('sk_'))
        self.assertIn('suffix', data)
        self.assertEqual(data['suffix'], data['key'][-4:])
        self.assertIn('created_at', data)

        # Verify key was created in database
        api_key = APIKey.objects.get(id=data['id'])
        self.assertEqual(api_key.user, self.user)
        self.assertEqual(api_key.name, 'New Test Key')

    def test_create_api_key_with_expiration(self):
        """Test creating API key with expiration date"""
        expires_at = (timezone.now() + timedelta(days=30)).isoformat()

        response = self.client.post(
            '/api/auth/api-keys/',
            data=json.dumps({'name': 'Expiring Key', 'expires_at': expires_at}),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {self.token}',
        )

        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data['name'], 'Expiring Key')

    def test_delete_api_key(self):
        """Test DELETE /api/auth/api-keys/{key_id} - Delete API key"""
        api_key = APIKey.objects.create(user=self.user, name='To Delete')

        response = self.client.delete(
            f'/api/auth/api-keys/{api_key.id}', HTTP_AUTHORIZATION=f'Bearer {self.token}'
        )

        self.assertEqual(response.status_code, 204)

        # Verify key was deleted
        self.assertFalse(APIKey.objects.filter(id=api_key.id).exists())

    def test_delete_api_key_not_found(self):
        """Test deleting non-existent API key"""
        fake_id = uuid.uuid4()

        response = self.client.delete(
            f'/api/auth/api-keys/{fake_id}', HTTP_AUTHORIZATION=f'Bearer {self.token}'
        )

        self.assertEqual(response.status_code, 404)

    def test_delete_api_key_of_another_user(self):
        """Test that users cannot delete other users' API keys"""
        other_user = CustomUser.objects.create_user(
            email='otheruser@example.com', password='testpass123', email_verified=True
        )
        other_key = APIKey.objects.create(user=other_user, name='Other Key')

        response = self.client.delete(
            f'/api/auth/api-keys/{other_key.id}', HTTP_AUTHORIZATION=f'Bearer {self.token}'
        )

        self.assertEqual(response.status_code, 404)
        # Verify key still exists
        self.assertTrue(APIKey.objects.filter(id=other_key.id).exists())

    def test_deactivate_api_key(self):
        """Test PATCH /api/auth/api-keys/{key_id}/deactivate"""
        api_key = APIKey.objects.create(user=self.user, name='Active Key')
        self.assertTrue(api_key.is_active)

        response = self.client.patch(
            f'/api/auth/api-keys/{api_key.id}/deactivate', HTTP_AUTHORIZATION=f'Bearer {self.token}'
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data['is_active'])

        # Verify in database
        api_key.refresh_from_db()
        self.assertFalse(api_key.is_active)

    def test_activate_api_key(self):
        """Test PATCH /api/auth/api-keys/{key_id}/activate"""
        api_key = APIKey.objects.create(user=self.user, name='Inactive Key')
        api_key.is_active = False
        api_key.save()

        response = self.client.patch(
            f'/api/auth/api-keys/{api_key.id}/activate', HTTP_AUTHORIZATION=f'Bearer {self.token}'
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['is_active'])

        # Verify in database
        api_key.refresh_from_db()
        self.assertTrue(api_key.is_active)

    def test_deactivate_api_key_of_another_user(self):
        """Test that users cannot deactivate other users' API keys"""
        other_user = CustomUser.objects.create_user(
            email='otheruser2@example.com', password='testpass123', email_verified=True
        )
        other_key = APIKey.objects.create(user=other_user, name='Other Key')

        response = self.client.patch(
            f'/api/auth/api-keys/{other_key.id}/deactivate',
            HTTP_AUTHORIZATION=f'Bearer {self.token}',
        )

        self.assertEqual(response.status_code, 404)
        # Verify key is still active
        other_key.refresh_from_db()
        self.assertTrue(other_key.is_active)

    def test_activate_api_key_of_another_user(self):
        """Test that users cannot activate other users' API keys"""
        other_user = CustomUser.objects.create_user(
            email='otheruser3@example.com', password='testpass123', email_verified=True
        )
        other_key = APIKey.objects.create(user=other_user, name='Other Key')
        other_key.is_active = False
        other_key.save()

        response = self.client.patch(
            f'/api/auth/api-keys/{other_key.id}/activate', HTTP_AUTHORIZATION=f'Bearer {self.token}'
        )

        self.assertEqual(response.status_code, 404)
        # Verify key is still inactive
        other_key.refresh_from_db()
        self.assertFalse(other_key.is_active)
