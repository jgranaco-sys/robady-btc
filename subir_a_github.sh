#!/data/data/com.termux/files/usr/bin/bash
# Sube (o actualiza) Robady Bitcoin en tu repositorio PÚBLICO robady-btc y carga las claves de .env como secrets.
# Úsalo desde la carpeta del bot:  bash subir_a_github.sh
set -e
cd "$(dirname "$0")"
command -v git >/dev/null || pkg install -y git
command -v gh  >/dev/null || pkg install -y gh
git config --global --add safe.directory '*'
gh auth status >/dev/null 2>&1 || gh auth login --git-protocol https --web
[ -d .git ] || git init -b main
LOGIN="$(gh api user --jq .login)"; ID="$(gh api user --jq .id)"
git config user.name  "$LOGIN"
git config user.email "${ID}+${LOGIN}@users.noreply.github.com"     # correo privado de GitHub, nunca el tuyo
# Nunca se sube: .env (claves) — está en .gitignore. Revisión extra por si acaso:
git rm -q --cached .env 2>/dev/null || true
git add -A
git commit -m "Robady Bitcoin $(date +%Y-%m-%d_%H:%M)" || echo "(sin cambios en los archivos)"
if ! git remote get-url origin >/dev/null 2>&1; then
  if gh repo view "$LOGIN/robady-btc" >/dev/null 2>&1; then
    git remote add origin "https://github.com/$LOGIN/robady-btc.git"
    git pull --rebase --autostash origin main --allow-unrelated-histories || true
    git push -u origin main
  else
    gh repo create robady-btc --public --source . --remote origin --push \
      --description "Robady Bitcoin: perfil de volumen (aceptación fuera del área de valor), cuenta demo"
  fi
else
  git pull --rebase --autostash origin main || { git rebase --abort 2>/dev/null; echo "No pude combinar con GitHub; avísale a Claude."; exit 1; }
  git push -u origin main
fi
if [ -f .env ]; then
  while IFS='=' read -r clave valor; do
    clave="$(echo "$clave" | tr -d '[:space:]')"
    case "$valor" in
      [\"\']*) valor="$(printf '%s' "$valor" | sed -e 's/^"\([^"]*\)".*$/\1/' -e "s/^'\\([^']*\\)'.*\$/\\1/")" ;;
      *) valor="$(printf '%s' "$valor" | sed -e 's/[[:space:]][[:space:]]*#.*$//')" ;;
    esac
    valor="$(echo "$valor" | sed -e 's/^[[:space:]"'"'"']*//' -e 's/[[:space:]"'"'"']*$//')"
    case "$clave" in ""|\#*) continue;; esac
    [ -z "$valor" ] && continue
    gh secret set "$clave" --body "$valor" --repo "$LOGIN/robady-btc"
  done < .env
  echo "Claves de .env cargadas como secrets de GitHub (el archivo .env NO se sube)."
else
  echo "OJO: no hay .env en esta carpeta; copia .env.example a .env y llénalo."
fi
echo
echo "Listo. Prueba sin órdenes:  gh workflow run 'Robady Bitcoin' --repo $LOGIN/robady-btc -f prueba=true"
echo "Desde ahí corre solo cada 30 minutos, todos los días."
