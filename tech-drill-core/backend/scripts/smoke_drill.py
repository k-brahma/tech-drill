"""drill API のスモークテスト。

`python manage.py shell -c "exec(open('scripts/smoke_drill.py').read())"` で実行する。
AI チャット以外の主要エンドポイントを Django test Client で一巡する。
事前に import_cards 済みのユーザー（drill-test@example.com）を前提とする。
"""

import json

from django.test import Client

from accounts.models import CustomUser

EMAIL = 'drill-test@example.com'
PASSWORD = 'smoke-test-pass-123'

user = CustomUser.objects.get(email=EMAIL)
user.set_password(PASSWORD)
user.email_verified = True
user.save()

client = Client()

login = client.post(
    '/api/auth/login',
    data=json.dumps({'email': EMAIL, 'password': PASSWORD}),
    content_type='application/json',
)
print('login:', login.status_code)
auth = {'HTTP_AUTHORIZATION': f'Bearer {login.json()["access"]}'}

tags = client.get('/api/drill/tags/', **auth)
print('tags:', tags.status_code, [t['name'][:8] for t in tags.json()])

nxt = client.get('/api/drill/questions/next/', **auth)
question = nxt.json()['question']
print('next:', nxt.status_code, 'Q', question['number'], 'links', len(question['links']))

session = client.post(
    '/api/drill/sessions/',
    data=json.dumps({'mode': 'set', 'set_size': 2}),
    content_type='application/json',
    **auth,
)
print('session:', session.status_code)
session_id = session.json()['id']

for i in range(3):
    step = client.get(f'/api/drill/sessions/{session_id}/next/', **auth)
    q = step.json()['question']
    if q is None:
        print(f'step{i}: exhausted ->', step.json()['message'])
        break
    result = ['correct', 'wrong', 'partial'][i]
    ans = client.post(
        '/api/drill/answers/',
        data=json.dumps({'question_id': q['id'], 'result': result, 'session_id': session_id}),
        content_type='application/json',
        **auth,
    )
    print(f'step{i}: Q{q["number"]} -> {result} ({ans.status_code})')

done = client.post(f'/api/drill/sessions/{session_id}/complete/', **auth)
print('complete:', done.status_code, done.json()['answered'], 'answered')

summary = client.get('/api/drill/summary/', **auth)
print('summary:', summary.status_code, summary.json())

weak = client.get('/api/drill/questions/next/?weak_only=true', **auth)
weak_question = weak.json()['question']
print('weak next:', weak.status_code, 'Q', weak_question['number'] if weak_question else None)

listing = client.get('/api/drill/questions/?sort=weakness', **auth)
top = listing.json()[0]
print('list top weakness:', top['number'], top['stats']['weakness'])

thread = client.get(f'/api/drill/questions/{question["id"]}/thread/', **auth)
print('thread:', thread.status_code, 'messages', len(thread.json()['messages']))

history = client.get('/api/drill/answers/', **auth)
print('history:', history.status_code, len(history.json()), 'records')

unauth = Client().get('/api/drill/summary/')
print('unauthenticated summary:', unauth.status_code)
