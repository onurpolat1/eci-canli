#!/usr/bin/env bash
# veri/ klasöründeki değişiklikleri `veri` dalına yazar. Dal hep tek commit'tir (amend); geçmiş birikmez.
# Dal bu sırada başka bir yerden değiştiyse push reddedilir ve iş başarısız olur; üzerine yazılmaz.
set -euo pipefail
cd veri
once=$(git rev-parse HEAD)
git add -A
if git diff --cached --quiet; then
  echo "veri dalında değişiklik yok"
  exit 0
fi
git -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
  commit --quiet --amend --reset-author -m "veri $(date -u +%FT%TZ)"
git push --quiet --force-with-lease="veri:$once" origin HEAD:refs/heads/veri
echo "veri dalı güncellendi"
