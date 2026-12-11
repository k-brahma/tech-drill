#!/bin/bash

# Create backup directory if it doesn't exist
BACKUP_DIR="/app/backups"
mkdir -p "$BACKUP_DIR"

# Generate timestamp for backup filename
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_FILE="$BACKUP_DIR/techdrill_backup_${TIMESTAMP}.json"

# Run Django dumpdata command
echo "Creating backup: $BACKUP_FILE"
python manage.py dumpdata --exclude contenttypes --exclude auth.permission --exclude sessions --indent 2 --output "$BACKUP_FILE"

# Check if backup was successful
if [ $? -eq 0 ]; then
    # Compress the backup
    gzip "$BACKUP_FILE"
    echo "Backup created successfully: ${BACKUP_FILE}.gz"
    
    # List all backups
    echo "Available backups:"
    ls -lh "$BACKUP_DIR"/*.gz 2>/dev/null | awk '{print "  - " $9 " (" $5 ")"}'
else
    echo "Backup failed!"
    exit 1
fi