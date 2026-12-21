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
# Exercise both native modules whose rebuilt wheel bytes used to differ.
import math, struct, pilk, olm
assert set(olm.Account().identity_keys) >= {'curve25519','ed25519'}
with open('wave.pcm', 'wb') as stream:
    stream.write(b''.join(struct.pack('<h', int(8000*math.sin(i*2*math.pi*440/24000))) for i in range(24000)))
pilk.encode('wave.pcm','wave.silk',pcm_rate=24000,tencent=True)
pilk.decode('wave.silk','out.pcm',pcm_rate=24000)
samples=pathlib.Path('out.pcm').read_bytes()
assert 44000 <= len(samples) <= 50000 and any(samples), len(samples)
print('PASS olm identity and pilk round trip', len(samples))
from docx import Document
d=Document();d.add_paragraph('Hermes Desktop Portable Test');d.save("word.docx")
from openpyxl import Workbook
w=Workbook();w.active["A1"]="OK";w.save("sheet.xlsx")
from pptx import Presentation
p=Presentation();p.slides.add_slide(p.slide_layouts[0]);p.save("slides.pptx")
print("documents written")
PY
soffice -env:UserInstallation=file:///tmp/lo-lab --headless --convert-to pdf word.docx sheet.xlsx slides.pptx
for f in word.pdf sheet.pdf slides.pdf; do qpdf --check "$f"; done
pdftotext word.pdf - | grep "Hermes Desktop Portable Test"
# bash -s reads this file from stdin. FFmpeg must not consume the next command.
ffmpeg -nostdin -hide_banner -loglevel error -f lavfi -i sine=frequency=440:duration=1 -c:a libopus -y sample.ogg
ffprobe -v error -show_entries stream=codec_name -of default=noprint_wrappers=1 sample.ogg | grep -Fx 'codec_name=opus'
python - <<'PY'
from PIL import Image, ImageDraw, ImageFont
im=Image.new("RGB",(800,140),"white")
ImageDraw.Draw(im).text((12,8),"HELLO 12345",fill="black",font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",74))
im.save("ocr.png")
for lang, message in [('chi_sim', '中文测试'), ('chi_tra', '中文測試')]:
    sample=Image.new('RGB',(490,150),'white')
    font=ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',84,index=2 if lang=='chi_sim' else 3)
    ImageDraw.Draw(sample).text((28,4),message,font=font,fill='black')
    sample.save(lang+'.png')
PY
tesseract ocr.png stdout -l eng --psm 7 2>/dev/null | grep HELLO
for lang in chi_sim chi_tra; do
    output=$(tesseract "$lang.png" stdout -l "$lang" --psm 7 2>/dev/null | tr -d '[:space:]')
    echo "OCR $lang $output"
    case "$lang:$output" in chi_sim:中文测试|chi_tra:中文測試) ;; *) exit 1 ;; esac
done
printf '# Fixture\n' | pandoc -f markdown -t html | grep -F 'Fixture'
cd /opt/hermes/scripts/whatsapp-bridge
test "$(sha256sum package.json | cut -c1-16)" = "$(cat node_modules/.hermes-pkg-hash)"
node --input-type=module -e "await import('@whiskeysockets/baileys'); await import('playwright-core'); console.log('WhatsApp bridge imports OK')"
echo DONE
