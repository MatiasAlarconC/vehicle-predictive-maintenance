#!/bin/bash
# E9: Conv1D con semillas 1 a 3 (la 42 es la del experimento E5) y ventanas de 40 y 120 s; One-Class SVM con cinco submuestras.
cd "$(dirname "$0")"
mkdir -p logs
run(){ python3 robustez.py "$@" > logs/e9_$1_$2_$3.log 2>&1; }
( run conv 60 1; run conv 60 2; run conv 60 3; run ocsvm 60 42; run ocsvm 60 1; run ocsvm 60 2 ) &
( run conv 40 42; run conv 120 42; run ocsvm 60 3; run ocsvm 60 4 ) &
wait
