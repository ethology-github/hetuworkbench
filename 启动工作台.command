#!/bin/bash
cd "$(dirname "$0")"
python3 -m hetu.server &
sleep 2
open http://127.0.0.1:8765
wait
