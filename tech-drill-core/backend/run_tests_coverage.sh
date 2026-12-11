#!/bin/bash
export DJANGO_SETTINGS_MODULE=core.settings
python -m pytest --cov=accounts --cov=life --cov=chats --cov=tasks --cov-report=term-missing --cov-report=html