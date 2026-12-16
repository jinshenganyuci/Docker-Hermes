#!/bin/bash
set -euo pipefail
cd /opt/hermes
test "$(id -u)" = 10000
test -z "${DOCKER_HOST:-}" && test ! -e /var/run/docker.sock
for b in Xvnc xfce4-panel xfwm4 xfdesktop xfsettingsd chromium cua-driver thunar mousepad xdotool xclip dbus-run-session pdftotext pdfinfo qpdf pandoc tesseract soffice exiftool node npm pnpm ffmpeg ffprobe uv uvx rg just gh bws iron-proxy llama-server; do command -v "$b" >/dev/null || { echo "missing $b"; exit 1; }; done
hermes --version
cua-driver --version
cua-driver manifest > /dev/null
echo "CJK"; fc-match 'sans:lang=zh-cn' | grep -Ei 'Noto|CJK'
for code in eng chi_sim chi_tra; do tesseract --list-langs 2>/dev/null | grep -qx "$code"; done
mkdir -p /tmp/smoketest
cd /tmp/smoketest
python -B - <<'PY'
import importlib,os,pathlib,sys
from pm import installed_package as pkg
for name in 'cua-driver gh pnpm just bws iron-proxy llamacpp-cpu chromium ffmpeg ripgrep'.split():
 p=pkg(name); assert p and os.access(p.binary,os.X_OK),name
print('PM binaries ready')
for mod in ('browser_harness','mcp','anthropic','openai','av','pilk','piper','edge_tts','faster_whisper','sounddevice','sherpa_onnx','numpy','elevenlabs','mistralai','pypdf','pdfplumber','pypdfium2','docx','pptx','openpyxl','reportlab','ddgs','firecrawl','exa_py','parallel','modal','daytona','lark_oapi','telegram','discord','slack_sdk','mautrix','olm','google.cloud.pubsub_v1'):
 try:importlib.import_module(mod)
 except Exception as e:raise RuntimeError(mod) from e
from docx import Document
d=Document();d.add_paragraph('Hermes 104 Portable Test');d.save("word.docx")
from openpyxl import Workbook
w=Workbook();w.active["A1"]="OK";w.save("sheet.xlsx")
from pptx import Presentation
p=Presentation();p.slides.add_slide(p.slide_layouts[0]);p.save("slides.pptx")
print("documents written")
PY
soffice -env:UserInstallation=file:///tmp/lo-lab --headless --convert-to pdf word.docx sheet.xlsx slides.pptx
for f in word.pdf sheet.pdf slides.pdf; do qpdf --check "$f"; done
pdftotext word.pdf - | grep "Hermes 104 Portable Test"
ffmpeg -hide_banner -loglevel error -f lavfi -i sine=frequency=440:duration=1 -c:a libopus -y sample.ogg
ffprobe -v error -show_entries stream=codec_name -of default=noprint_wrappers=1 sample.ogg
python - <<'PY'
from PIL import Image, ImageDraw, ImageFont
im=Image.new("RGB",(800,140),"white")
ImageDraw.Draw(im).text((12,8),"HELLO 12345",fill="black",font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",74))
im.save("ocr.png")
PY
tesseract ocr.png stdout -l eng --psm 7 2>/dev/null | grep HELLO
cd /opt/hermes/scripts/whatsapp-bridge
test "$(sha256sum package.json | cut -c1-16)" = "$(cat node_modules/.hermes-pkg-hash)"
node --input-type=module -e "await import('@whiskeysockets/baileys'); await import('playwright-core'); console.log('WhatsApp bridge imports OK')"
echo DONE
