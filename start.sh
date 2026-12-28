#!/bin/bash
# MedTrack - Start Backend + Frontend
PROJECT="/Users/arshkhan/Documents/medtrack.berynx/MedTrack"

# Open Terminal with Backend
osascript <<EOF
tell application "Terminal"
    activate
    do script "cd '$PROJECT' && source .venv/bin/activate && python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload"
    do script "cd '$PROJECT/frontend' && npm run dev"
end tell
EOF

echo "MedTrack starting... open http://localhost:5173 in browser"
