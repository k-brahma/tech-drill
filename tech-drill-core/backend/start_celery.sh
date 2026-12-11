#!/bin/sh

# Wait for RabbitMQ and PostgreSQL to be ready
echo "Waiting for services..."
sleep 10

# Start Celery worker
echo "Starting Celery worker..."
celery -A core worker -l info