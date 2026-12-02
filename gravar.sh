#!/bin/sh
# Grava a pasta dada na main, se algo mudou. Uso: sh gravar.sh <pasta> "<mensagem>"
set -e
git config user.name "dados-mercado"
git config user.email "actions@users.noreply.github.com"
git add -A "$1"
if git diff --cached --quiet; then echo "Sem dados novos."; exit 0; fi
git commit -q -m "$2"
git pull -q --rebase -X theirs origin main
git push -q origin HEAD:main
echo "Gravado: $2"
