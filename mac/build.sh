#!/bin/bash
# Construye "Reel Studio.app" y ReelStudio.dmg. Necesita una Mac (lo corre GitHub Actions).
set -euo pipefail
cd "$(dirname "$0")/.."
SHA="${GITHUB_SHA:-$(git rev-parse HEAD)}"
REPO="${GITHUB_REPOSITORY:-iamalexlora/reel-studio}"
VERSION="$(python3 -c 'import json;print(json.load(open("app/static/novedades.json"))[0]["v"])')"
rm -rf build dist && mkdir -p build dist

APP="build/Reel Studio.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/reel-studio"

echo "▸ Compilando"
for arch in arm64 x86_64; do
  swiftc -O -target "$arch-apple-macos12.0" -o "build/ReelStudio-$arch" mac/ReelStudio.swift \
    -framework Cocoa -framework WebKit
done
lipo -create -output "$APP/Contents/MacOS/ReelStudio" build/ReelStudio-arm64 build/ReelStudio-x86_64

echo "▸ Armando la app"
sed -e "s/__VERSION__/$VERSION/" -e "s/__BUILD__/${SHA:0:7}/" mac/Info.plist > "$APP/Contents/Info.plist"
cp assets/ReelStudio.icns "$APP/Contents/Resources/ReelStudio.icns"
# El archivo sigue llamándose "Reel Studio.app" para que la versión instalada pueda actualizarse sola; en pantalla se ve "Zenda"
for l in es en; do
  mkdir -p "$APP/Contents/Resources/$l.lproj"
  printf 'CFBundleName = "Zenda";\nCFBundleDisplayName = "Zenda";\n' > "$APP/Contents/Resources/$l.lproj/InfoPlist.strings"
done
git archive HEAD | tar -x -C "$APP/Contents/Resources/reel-studio"
echo "$SHA" > "$APP/Contents/Resources/reel-studio/VERSION"
mkdir -p "$APP/Contents/Resources/reel-studio/config"
printf '{\n "repo": "%s",\n "branch": "main",\n "token": "",\n "skipToken": true\n}\n' "$REPO" \
  > "$APP/Contents/Resources/reel-studio/config/update.json"
plutil -lint "$APP/Contents/Info.plist"
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

echo "▸ Creando el DMG"
# Fondo con flecha e instrucciones (pantallas normales y Retina en un solo TIFF)
tiffutil -cathidpicheck mac/dmg/fondo.png mac/dmg/fondo@2x.png -out build/fondo.tiff
python3 -m venv build/dmgenv
build/dmgenv/bin/pip install -q dmgbuild
if ! build/dmgenv/bin/dmgbuild -s mac/dmg/settings.py -D app="$APP" -D bg=build/fondo.tiff "Zenda" dist/Zenda.dmg; then
  echo "dmgbuild falló; armo un DMG simple"
  mkdir -p build/dmg && cp -R "$APP" build/dmg/ && ln -s /Applications build/dmg/Aplicaciones
  hdiutil create -volname "Zenda" -srcfolder build/dmg -ov -format UDZO dist/Zenda.dmg
fi
ls -la dist
