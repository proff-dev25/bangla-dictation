#!/bin/bash
cd "$(dirname "$0")"
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements-mac.txt
chmod +x run_mac.command
echo "Setup done. Now double-click run_mac.command"
