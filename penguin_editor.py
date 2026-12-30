import base64, ctypes, shutil, urllib.request, io, json, math, os, re, subprocess, sys, tempfile
import imageio_ffmpeg
from PySide6.QtCore import QElapsedTimer, QEvent, QSettings, QPointF, QRectF, QSizeF, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QImage, QKeySequence, QPixmap, QPainter, QPainterPath, QPalette, QPen, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from PySide6.QtWidgets import *

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SIZES = {"1080p (16:9)": (1920, 1080), "720p (16:9)": (1280, 720),
         "Vertical (9:16)": (1080, 1920), "Quadrado (1:1)": (1080, 1080)}

def probe(path):
    err = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True,
                         text=True, encoding="utf-8", errors="ignore", creationflags=NOWIN).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    if not m or "Video:" not in err:
        return None
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s), "Audio:" in err

AUDIO_EXT = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")

def audio_length(path):
    err = subprocess.run([FFMPEG, "-hide_banner", "-i", path], capture_output=True,
                         text=True, encoding="utf-8", errors="ignore", creationflags=NOWIN).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m and "Audio:" in err else 0

def tool_icon(kind):
    pix = QPixmap(40, 40)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#e4e7ec"), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    lines = {"in": [(16, 8, 10, 8), (10, 8, 10, 32), (10, 32, 16, 32), (19, 20, 32, 20)],
             "out": [(24, 8, 30, 8), (30, 8, 30, 32), (30, 32, 24, 32), (8, 20, 21, 20)],
             "split": [(20, 5, 20, 35), (8, 12, 14, 20), (14, 20, 8, 28), (32, 12, 26, 20), (26, 20, 32, 28)],
             "copy": [(8, 8, 26, 8), (8, 8, 8, 26), (14, 14, 33, 14), (33, 14, 33, 33), (33, 33, 14, 33), (14, 33, 14, 14)],
             "trash": [(9, 11, 31, 11), (16, 7, 24, 7), (12, 11, 14, 34), (14, 34, 26, 34), (26, 34, 28, 11)],
             "start": [(10, 9, 10, 31), (30, 9, 16, 20), (16, 20, 30, 31), (30, 31, 30, 9)],
             "play": [(13, 8, 31, 20), (31, 20, 13, 32), (13, 32, 13, 8)],
             "pause": [(14, 9, 14, 31), (26, 9, 26, 31)]}[kind]
    for line in lines:
        p.drawLine(*line)
    p.end()
    return QIcon(pix)

def text_png(text, w, h, path):
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    font = QFont("Arial", weight=QFont.Bold)
    font.setPixelSize(min(w, h) // 14)
    shape = QPainterPath()
    shape.addText(0, 0, font, text)
    r = shape.boundingRect()
    scale = min(1.0, w * 0.92 / max(r.width(), 1))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(w / 2, h * 0.88)
    p.scale(scale, scale)
    p.translate(-r.center().x(), 0)
    p.strokePath(shape, QPen(QColor("black"), 8))
    p.fillPath(shape, QColor("white"))
    p.end()
    img.save(path)

ICON_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAQAAAAEACAYAAABccqhmAAAAAXNSR0IArs4c6QAABTxJREFUeJzt3b1xFFkUgFHYwlMGY5CD"
    "XCIgBDLAxyIEWfI3A0LYCHCVA8ZkIJu1VDU0+htNT7/u+c7x2Cpmuyjx1b2vu4d37wAAAAAAAAAAgM17P/oCON7H6+vfo6/h"
    "Kb/u7vxMbcg/oy8AGEcAIEwAIMy+Nsia9/hRnB8szwQAYQIAYQIAYXaumdjpl+fM4HQmAAgTAAgzQh3BmL8tVoSXmQAgTAAg"
    "TAAgzI50wI7f4ozABABpAgBhAgBh6R3Izs+D6nmACQDCBADCBADCUnuPnZ/XqpwJmAAgTAAgTAAg7KL2HDs+S7mUMwITAIQJ"
    "AIQJAIRtfo+x97MGWz0TMAFAmABAmABA2Ob2Fjs/W7CVMwETAIQJAIR9GH0BI93v96MvgRW72u1GX8LZrX5POefOLwA8Z84A"
    "rPVMwAoAYQIAYekzgMd8vb0dfQkM8O+3b6MvYQgTAIQJAIQJAISt7gzAo75cosOf6zXdEjQBQJgAQJgAQNjwMwA7PzXTn/mR"
    "ZwImAAgTAAgTAAhb/AzAzg9/GnkmYAKAMAGAMAGAMAGAsOEPAq1N9YshaDIBQJgAQNjZ7zeu+b6/rwXnOWv5dwHO+VyACQDC"
    "HAI+4r+fP0dfAgv7/OnT6EsYwgQAYQIAYQIAYQIAYQIAYbPfBVjzfX/YonN+X4AJAMIEAMIEAMIEAMI8CvyI6mOh9JgAIEwA"
    "IEwAIMwZwMTX29vRl8AA1e+CNAFA2CwTgMd/YTlzPhpsAoAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwbwNOVN8K"
    "o8kEAGECAGECAGFveo/4Ut7/v9/v//pvX75/H3AlrMGPm5s/fn212w26ktMc8/0AJoAD/vJTIwAQJgAQJgAQJgAQJgAQJgAQ"
    "JgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQJgAQ"
    "JgAQJgAQJgAQJgAQJgAQJgAQ9uEtv+nX3d37w19/vL7+Pc/lAMea/n08hgkAwgQAwgQAwgQAwgQAwgQAwgQAwgQAwgQAwgQA"
    "wgQAwgQAwgQAwgQAwgQAwt70fQBTh+8j+24AOK9T3v+fMgFA2CwTwKX4cXMz+hJgUSYACBMACBMACEufAVztdqMvAYYyAUCY"
    "AECYAECYAECYAEDYbM8UP8W7AXCaOZ/9nzIBQJgAQJgAQJgAQJgAQJgAQNjZbwNOuS24Pvf7/Zt/70svVM352ad81kuff+pn"
    "z/li2Tlv+02ZACBMACBMACAs/YUgPO65fXbkrnzsecOS/6+tMgFAmABAmABA2OJnANN7nJ4LoG7J+/5TJgAIEwAIEwAIG/4c"
    "gDOB9TnnPe5jPnvkP9xyzj+DkTv/lAkAwgQAwgQAwoafAUw5Exhvre8CLGnudwHWtPcfMgFAmABAmABAmABAmABAmABAmABA"
    "2OqeA5jyXMDyvAtwurXe958yAUCYAEDYJsaU51gJWIOtjPxTJgAIEwAIEwAI2+Te8hTnASxlqzv/lAkAwgQAwgQAwi5ij3kt"
    "ZwS81qXs+C8xAUCYAECYAEBYYs95ijMBHlR2/ikTAIQJAIQJAIQl956nOBNoqe79h0wAECYAECYAEJbfgY7hjGBb7PgvMwFA"
    "mABAmABAmB1pJs4HlmfHP50JAMIEAMIEAMLsUIM4M/ibnX55JgAIEwAIM3JtxFZWBmP8tpgAIEwAIEwAIMy+dgGOPR+wp/PA"
    "BABhAgBhAgAAAAAAAAAAAAAAANvyP/9P8WDC/PQQAAAAAElFTkSuQmCC"
)

TASK_ICON_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAQAAAAEACAYAAABccqhmAAAAAXNSR0IArs4c6QAAA0JJREFUeJzt3b1VAkEYQFH02MEG24sV"
    "WIIdmBNRAhE5HViCFdgLgTVgA+rys4D67o1n5kyyj++QzGIBAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAHGUYx/0wjvuf1jwc"
    "csh8VwJ+k/tbXwC4HQGAMAGAMAGAsMk/AQ/xstnMcQxwpO1yedZ+EwCECQCECQCECQCECQCECQCECQCECQCECQCECQCECQCE"
    "CQCECQCECQCECQCECQCECQCECQCECQCECQCECQCECQCECQCECQCECQCECQCECQCECQCECQCE3U0tGMZxf42LAJfxsdt9+52b"
    "ACBMACBMACBMACBMACBMACBMACDsYc7D3t7f5zwOmPD0+HjWfhMAhAkAhAkAhAkAhAkAhAkAhAkAhAkAhAkAhAkAhAkAhAkA"
    "hAkAhAkAhAkAhAkAhAkAhAkAhHkaDP45T4MBXxIACBMACBMACBMACBMACJvlZaCXzWaOY4AjbZfLs/abACBMACBMACBMACBM"
    "ACBMACBMACBMACBMACBMACBMACBMACBMACBMACBMACBMACBMACBMACBMACBMACBMACBMACBMACDM8+Dwz3keHPiSAECYAECY"
    "AECYAECYAEDYLM+DP69WcxwDnOB1vT55rwkAws6aAPzyw99mAoAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAw"
    "AYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAw"
    "AYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAw"
    "AYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAw"
    "AYAwAYAwAYAwAYAwAYAwAYAwAYAwAYAwAYCwu6kFwzjur3ER4DI+drtvv3MTAIQJAIQJAIQJAIQJAIQJAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAACc6BNLAiKnp4fEOwAAAABJRU5ErkJggg=="
)

def icon_pixmap(size=256, data=ICON_B64):
    pix = QPixmap()
    pix.loadFromData(base64.b64decode(data))
    mode = Qt.FastTransformation if size >= pix.width() else Qt.SmoothTransformation
    return pix.scaled(size, size, Qt.KeepAspectRatio, mode)

FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/"
FONT_FILES = ["ofl/anton/Anton-Regular.ttf", "ofl/bebasneue/BebasNeue-Regular.ttf",
              "ofl/poppins/Poppins-Bold.ttf", "ofl/lobster/Lobster-Regular.ttf",
              "ofl/pacifico/Pacifico-Regular.ttf", "ofl/bangers/Bangers-Regular.ttf",
              "ofl/pressstart2p/PressStart2P-Regular.ttf", "apache/permanentmarker/PermanentMarker-Regular.ttf"]
USER_FONTS = os.path.join(os.path.expanduser("~"), "PenguinEditor", "fonts")

def load_fonts():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    names = []
    for folder in (os.path.join(base, "fonts"), USER_FONTS):
        for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            fid = QFontDatabase.addApplicationFont(os.path.join(folder, f))
            names += QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
    return list(dict.fromkeys(names + ["Arial", "Impact", "Verdana", "Georgia"]))

def title_png(t, w, h, path=None):
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    font = QFont(t["font"])
    font.setPixelSize(max(8, int(min(w, h) * t["size"] / 100)))
    shape = QPainterPath()
    lines = t["text"].split("\n")
    step = font.pixelSize() * 1.25
    for i, line in enumerate(lines):
        part = QPainterPath()
        part.addText(0, i * step, font, line)
        part.translate(-part.boundingRect().center().x(), 0)
        shape.addPath(part)
    center = QPointF(w * t["x"] / 100, h * t["y"] / 100)
    shape.translate(center - shape.boundingRect().center())
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    if t["box"]:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 170))
        pad = font.pixelSize() * 0.3
        p.drawRoundedRect(shape.boundingRect().adjusted(-pad, -pad, pad, pad), pad, pad)
    if t["outline"]:
        p.strokePath(shape, QPen(QColor("black"), t["outline"] * font.pixelSize() / 40, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.fillPath(shape, QColor(t["color"]))
    p.end()
    if path:
        img.save(path)
    return img

PRESETS = {"Título": dict(size=13, color="#ffffff", outline=4, box=False, y=50),
           "Legenda": dict(size=6, color="#ffffff", outline=3, box=False, y=88),
           "Destaque": dict(size=10, color="#ffd21f", outline=6, box=False, y=75),
           "Caixa": dict(size=7, color="#ffffff", outline=0, box=True, y=85)}

def make_assets():
    """Usado pelo GitHub Actions: cria o icon.ico e o splash.png."""
    from PIL import Image, ImageDraw, ImageFont
    logo = Image.open(io.BytesIO(base64.b64decode(ICON_B64))).convert("RGBA")
    sizes = [16, 24, 32, 48, 64, 128, 256]
    task = Image.open(io.BytesIO(base64.b64decode(TASK_ICON_B64))).convert("RGBA")
    frames = [task.resize((n, n), Image.NEAREST if n >= task.width else Image.LANCZOS) for n in sizes]
    frames[-1].save("icon.ico", sizes=[(n, n) for n in sizes], append_images=frames[:-1])
    splash = Image.new("RGB", (480, 320), "#1c1e22")
    mark = logo.resize((170, 170), Image.LANCZOS)
    splash.paste(mark, (50, 55), mark)
    try:
        font = ImageFont.truetype("arialbd.ttf", 60)
    except OSError:
        font = ImageFont.load_default(60)
    ImageDraw.Draw(splash).text((240, 140), "Editor", font=font, fill="#e4e7ec", anchor="lm")
    splash.save("splash.png")
    os.makedirs("fonts", exist_ok=True)
    for f in FONT_FILES:
        urllib.request.urlretrieve(FONT_URL + f, os.path.join("fonts", os.path.basename(f)))

class Loading(QWidget):
    def __init__(self):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setFixedSize(480, 320)
        self.logo, self.clock = icon_pixmap(170), QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(16)
        self.move(QApplication.primaryScreen().geometry().center() - self.rect().center())

    def paintEvent(self, _):
        t = self.clock.elapsed() / 1000
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1c1e22"))
        p.setOpacity(min(1.0, t * 2))
        p.drawPixmap(50, 55 + int(math.sin(t * 4) * 6), self.logo)
        p.setPen(QColor("#e4e7ec"))
        p.setFont(QFont("Segoe UI", 40, QFont.Bold))
        p.drawText(QRectF(240, 55, 230, 170), Qt.AlignVCenter, "Editor")
        p.setFont(QFont("Segoe UI", 11))
        p.drawText(QRectF(0, 232, 480, 24), Qt.AlignCenter, "Carregando" + "." * (int(t * 3) % 4))
        p.fillRect(90, 265, 300, 8, QColor("#32363d"))
        p.fillRect(90, 265, int(300 * min(1.0, t / 2.2)), 8, QColor("#ff7a2f"))

def migrate(data):
    """Atualiza projetos antigos para o formato atual. Devolve (projeto, arquivos ausentes)."""
    clips = [dict(dict(speed=1.0, vol=100, bright=0, contrast=100, sat=100, rot=0, text="", fade=False), **c)
             for c in data["clips"]]
    sounds, texts = data.get("sounds", []), data.get("texts", [])
    music = data.get("music")
    if music and not sounds:  # versão 1: uma música que se repetia até o fim do vídeo
        total = sum((c["end"] - c["start"]) / c["speed"] for c in clips)
        length, at = audio_length(music) if os.path.exists(music) else 0, 0.0
        while length and at < total - 0.05:
            sounds.append(dict(id=len(sounds) + 1, path=music, duration=length, start=0.0, at=at,
                               length=min(length, total - at), vol=30))
            at += length
    paths = [x["path"] for x in clips + sounds] + ([music] if music else [])
    missing = sorted({p for p in paths if not os.path.exists(p)})
    return dict(clips=clips, sounds=sounds, texts=texts), missing

class Export(QThread):
    progress = Signal(int)
    done = Signal(str)

    def __init__(self, clips, size, sounds, out, texts=()):
        super().__init__()
        self.clips, self.size, self.sounds = clips, size, sounds
        self.out, self.proc, self.stop, self.texts = out, None, False, list(texts)

    def run_ff(self, args):
        if self.stop:
            raise RuntimeError("Exportação cancelada.")
        with tempfile.TemporaryFile() as log:
            self.proc = subprocess.Popen([FFMPEG, "-y", "-hide_banner", *args],
                                         stdout=log, stderr=log, creationflags=NOWIN)
            if self.proc.wait() != 0:
                log.seek(0)
                raise RuntimeError("Exportação cancelada." if self.stop else
                                   log.read().decode(errors="ignore")[-1500:])

    def run(self):
        try:
            w, h = self.size
            enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                   "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2"]
            with tempfile.TemporaryDirectory() as tmp:
                parts = []
                for i, c in enumerate(self.clips):
                    length, sp = c["end"] - c["start"], c["speed"]
                    d = length / sp
                    vf = {90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}.get(c["rot"], [])
                    vf += [f"scale={w}:{h}:force_original_aspect_ratio=decrease",
                           f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2", "setsar=1",
                           f"eq=brightness={c['bright']/100}:contrast={c['contrast']/100}:saturation={c['sat']/100}",
                           f"setpts=(PTS-STARTPTS)/{sp}", "fps=30"]
                    af = ["asetpts=PTS-STARTPTS", f"atempo={sp}", f"volume={c['vol']/100}"]
                    if c["fade"]:
                        f = min(0.5, d / 2)
                        vf += [f"fade=t=in:d={f}", f"fade=t=out:st={d-f}:d={f}"]
                        af += [f"afade=t=in:d={f}", f"afade=t=out:st={d-f}:d={f}"]
                    args = ["-ss", str(c["start"]), "-t", str(length), "-i", c["path"]]
                    n = 1
                    audio = "0:a:0"
                    if not c["audio"]:
                        args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
                        audio, n = "1:a", 2
                    graph = f"[0:v:0]{','.join(vf)}[v0]"
                    video = "[v0]"
                    if c["text"].strip():
                        png = os.path.join(tmp, f"t{i}.png")
                        text_png(c["text"], w, h, png)
                        args += ["-i", png]
                        graph += f";[v0][{n}:v]overlay=0:0[v1]"
                        video = "[v1]"
                    graph += f";[{audio}]{','.join(af)},apad[a]"
                    part = os.path.join(tmp, f"p{i}.mp4")
                    self.run_ff(args + ["-filter_complex", graph, "-map", video, "-map", "[a]",
                                        "-t", str(d), *enc, part])
                    parts.append(part)
                    self.progress.emit(int((i + 1) / (len(self.clips) + 1) * 100))
                lst = os.path.join(tmp, "list.txt")
                with open(lst, "w", encoding="utf-8") as fh:
                    fh.writelines(f"file '{os.path.basename(p)}'\n" for p in parts)
                args = ["-f", "concat", "-safe", "0", "-i", lst]
                if self.sounds:
                    graph, names = [], "[0:a]"
                    for k, a in enumerate(self.sounds, 1):
                        args += ["-i", a["path"]]
                        graph.append(f"[{k}:a]atrim={a.get('start', 0)}:{a.get('start', 0) + a['length']},asetpts=PTS-STARTPTS,"
                                     f"aresample=48000,volume={a['vol']/100},adelay={int(a['at']*1000)}:all=1[s{k}]")
                        names += f"[s{k}]"
                    graph.append(f"{names}amix=inputs={len(self.sounds)+1}:duration=first:normalize=0[a]")
                    args += ["-filter_complex", ";".join(graph), "-map", "0:v", "-map", "[a]",
                             "-c:v", "copy", "-c:a", "aac"]
                else:
                    args += ["-c", "copy"]
                if not self.texts:
                    self.run_ff(args + [self.out])
                else:
                    base = os.path.join(tmp, "base.mp4")
                    self.run_ff(args + [base])
                    args, graph, last = ["-i", base], [], "[0:v]"
                    total = sum((c["end"] - c["start"]) / c["speed"] for c in self.clips)
                    for k, t in enumerate(self.texts, 1):
                        a, b = t["at"], t["at"] + t["length"]
                        png = os.path.join(tmp, f"title{k}.png")
                        title_png(t, w, h, png)
                        args += ["-loop", "1", "-framerate", "30", "-t", str(min(b, total) + 0.1), "-i", png]
                        f = min(0.4, t["length"] / 2)
                        fade = f",fade=t=in:st={a}:d={f}:alpha=1,fade=t=out:st={b-f}:d={f}:alpha=1" if t["fade"] else ""
                        graph.append(f"[{k}:v]format=rgba{fade}[t{k}]")
                        graph.append(f"{last}[t{k}]overlay=eof_action=pass:enable='between(t,{a},{b})'[v{k}]")
                        last = f"[v{k}]"
                    self.run_ff(args + ["-filter_complex", ";".join(graph), "-map", last, "-map", "0:a",
                                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                                        "-pix_fmt", "yuv420p", "-c:a", "copy", "-t", str(total), self.out])
            self.progress.emit(100)
            self.done.emit("")
        except Exception as e:
            self.done.emit(str(e))

QSS = """
* {font-family:'Segoe UI';font-size:13px;color:#e4e7ec}
QMainWindow,QDialog,QMessageBox {background:#17181b}
#panel {background:#22242a;border:1px solid #343841;border-radius:8px}
QSplitter::handle {background:#17181b}
QSplitter::handle:hover {background:#ff7a2f}
QLabel#title {color:#8f96a1;font-weight:bold;padding:4px 0}
QLabel#section {font-weight:bold;border-top:1px solid #3a3f48;padding-top:8px}
QPushButton {background:#2d3138;border:1px solid #3a3f48;border-radius:5px;padding:7px 12px}
QPushButton:hover {border-color:#ff7a2f}
QPushButton:disabled {color:#8f96a1}
QPushButton#accent {background:#ff7a2f;border-color:#ff7a2f;color:white;font-weight:bold}
QListWidget,QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox {background:#1c1e22;border:1px solid #32363d;border-radius:6px;padding:5px}
QListWidget::item:selected {background:#ff7a2f;border-radius:4px}
QScrollArea {border:0;background:#1c1e22}
QTabWidget::pane {border:0;border-top:1px solid #3a3f48}
QTabWidget QWidget {background:transparent}
QTabBar::tab {background:#24262b;color:#8f96a1;padding:8px 18px;border-bottom:2px solid transparent}
QTabBar::tab:selected {color:#ffffff;border-bottom:2px solid #ff7a2f}
QTabWidget QPushButton {background:#2d3138}
QPlainTextEdit,QTabWidget QComboBox,QTabWidget QDoubleSpinBox,QTabWidget QSpinBox,QTabWidget QPlainTextEdit {background:#1c1e22;border:1px solid #32363d;border-radius:6px}
QScrollBar:vertical {background:#1c1e22;width:10px}
QScrollBar:horizontal {background:#1c1e22;height:10px}
QScrollBar::handle {background:#3a3f48;border-radius:5px;min-height:30px;min-width:30px}
QCheckBox::indicator {width:14px;height:14px;border:1px solid #8f96a1;border-radius:4px}
QCheckBox::indicator:checked {background:#ff7a2f;border-color:#ff7a2f}
QScrollBar::add-line,QScrollBar::sub-line {width:0;height:0}
QProgressBar {background:#1c1e22;border:0;border-radius:6px;text-align:center}
QProgressBar::chunk {background:#ff7a2f;border-radius:6px}
"""

class Timeline(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.ed, self.pps, self.playhead, self.drag = editor, 60, 0.0, None
        self.setMouseTracking(True)

    def clip_rects(self):
        x = 90.0
        for c in self.ed.clips:
            w = (c["end"] - c["start"]) / c["speed"] * self.pps
            yield QRectF(x, 30, w, 46)
            x += w

    def rows(self):
        return [("text", i, a) for i, a in enumerate(self.ed.texts)] + [("sound", i, a) for i, a in enumerate(self.ed.sounds)]

    def row_rect(self, n, a):
        return QRectF(90 + a["at"] * self.pps, 84 + n * 36, a["length"] * self.pps, 30)

    def refresh(self):
        end = max([self.ed.total_time()] + [a["at"] + a["length"] for _, _, a in self.rows()])
        self.setMinimumSize(int(190 + end * self.pps), 124 + 36 * len(self.rows()))
        self.update()

    def block(self, p, r, color, chosen, name, right=""):
        r = r.adjusted(1, 0, -1, 0)
        p.setPen(QPen(QColor("white"), 2) if chosen else Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(QColor("white"))
        inner = r.adjusted(8, 0, -8, 0)
        p.drawText(inner, Qt.AlignVCenter | Qt.AlignLeft, name)
        if inner.width() > 160:
            p.drawText(inner, Qt.AlignVCenter | Qt.AlignRight, right)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1c1e22"))
        p.setPen(QColor("#8f96a1"))
        step = max(1, int(60 / self.pps + 0.99))
        for t in range(0, int((self.width() - 90) / self.pps) + 1, step):
            x = 90 + int(t * self.pps)
            p.drawText(x + 3, 15, f"{t // 60}:{t % 60:02d}")
            p.drawLine(x, 18, x, 26)
        p.drawText(12, 58, "Vídeo")
        for i, (c, r) in enumerate(zip(self.ed.clips, self.clip_rects())):
            chosen = self.ed.sound < 0 and i == self.ed.row
            self.block(p, r, "#ff7a2f" if chosen else "#9a5430", chosen, os.path.basename(c["path"]))
        for n, (kind, i, a) in enumerate(self.rows()):
            p.setPen(QColor("#8f96a1"))
            p.drawText(12, 104 + n * 36, f"{'Texto' if kind == 'text' else 'Som'} {i + 1}")
            end = a["at"] + a["length"]
            name = a["text"].replace("\n", " ") if kind == "text" else os.path.basename(a["path"])
            self.block(p, self.row_rect(n, a), "#7c5cbf" if kind == "text" else "#2a9d8f",
                       i == (self.ed.tsel if kind == "text" else self.ed.sound), name,
                       f"fim {int(end // 60)}:{end % 60:04.1f}")
        p.setPen(QPen(QColor("#ff5d3a"), 2))
        x = int(90 + self.playhead * self.pps)
        p.drawLine(x, 0, x, self.height())

    def mousePressEvent(self, e):
        pos = e.position()
        for n, (kind, i, a) in enumerate(self.rows()):
            r = self.row_rect(n, a)
            if r.contains(pos):
                self.ed.snapshot()
                mode = "trim" if r.right() - pos.x() < 10 else "left" if pos.x() - r.left() < 10 else "move"
                self.drag = (mode, a, (pos.x() - r.left()) / self.pps)
                self.ed.choose(kind, i)
                self.ed.seek((pos.x() - 90) / self.pps)
                return
        self.drag = ("seek", None, 0)
        if pos.y() >= 28:
            self.ed.choose()
        self.ed.seek((pos.x() - 90) / self.pps)

    def mouseMoveEvent(self, e):
        if not self.drag:
            x, edge = e.position().x(), False
            for n, (_, _, a) in enumerate(self.rows()):
                r = self.row_rect(n, a)
                edge = edge or r.contains(e.position()) and min(r.right() - x, x - r.left()) < 10
            self.setCursor(Qt.SizeHorCursor if edge else Qt.ArrowCursor)
            return
        mode, a, grab = self.drag
        t = (e.position().x() - 90) / self.pps
        if mode == "seek":
            self.ed.seek(t)
            return
        limit = a["duration"] - a.get("start", 0) if "path" in a else 3600
        if mode == "move":
            a["at"] = max(0.0, t - grab)
        elif mode == "trim":
            a["length"] = max(0.2, min(limit, t - a["at"]))
        else:
            self.ed.trim_left(a, t)
        self.ed.show_sound()
        self.ed.show_text()
        self.ed.render_texts()

    def mouseReleaseEvent(self, _):
        self.drag = None
        self.refresh()

class Editor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Penguin Editor")
        self.resize(1280, 780)
        self.setAcceptDrops(True)
        self.clips, self.row, self.job = [], -1, None
        self.sounds, self.sound, self.players, self.playing = [], -1, {}, False
        self.texts, self.tsel, self.fonts = [], -1, load_fonts()
        self.loading, self.pending, self.history, self.future, self.last = False, None, [], [], None
        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(4)

        head = self.panel(main, QHBoxLayout)
        logo = QLabel()
        logo.setPixmap(icon_pixmap(28))
        head.addWidget(logo)
        head.addWidget(QLabel("<b>Penguin Editor</b>"))
        head.addStretch()
        for name, fn in [("Abrir", self.open_project), ("Salvar", self.save_project),
                         ("↶ Desfazer", self.undo), ("↷ Refazer", self.redo)]:
            head.addWidget(self.button(name, fn))
        head.addStretch()
        self.size = QComboBox()
        self.size.addItems(SIZES)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(140)
        self.export_btn = self.button("Exportar MP4", self.export, True)
        for w in (self.size, self.progress, self.button("Cancelar", self.cancel), self.export_btn):
            head.addWidget(w)

        main.setContentsMargins(6, 6, 6, 6)
        self.vsplit = QSplitter(Qt.Vertical)
        main.addWidget(self.vsplit, 1)
        top = QSplitter(Qt.Horizontal)
        self.vsplit.addWidget(top)
        self.hsplit = top
        left = self.panel(top, QVBoxLayout, 210)
        left.addWidget(self.label("BIBLIOTECA"))
        left.addWidget(self.button("＋ Importar vídeos", self.add, True))
        self.library = QListWidget()
        self.library.itemDoubleClicked.connect(lambda it: self.load([it.toolTip()]))
        left.addWidget(self.library)
        left.addWidget(self.label("Duplo clique adiciona à timeline"))
        left.addWidget(self.button("♪ Adicionar sons", self.add_sounds, True))
        left.addWidget(self.button("T Adicionar texto", self.add_text, True))
        mid = self.panel(top, QVBoxLayout)
        self.scene = QGraphicsScene(self)
        self.scene.setBackgroundBrush(QColor("black"))
        video = QGraphicsVideoItem()
        video.setAspectRatioMode(Qt.KeepAspectRatio)
        self.scene.addItem(video)
        self.overlay = self.scene.addPixmap(QPixmap())
        self.view = QGraphicsView(self.scene)
        self.view.setStyleSheet("border:0;background:#17181b")
        self.view.viewport().installEventFilter(self)
        self.video = video
        mid.addWidget(self.view, 1)
        self.player, self.audio = QMediaPlayer(), QAudioOutput()
        self.player.setAudioOutput(self.audio)
        self.devices = QMediaDevices(self)
        self.devices.audioOutputsChanged.connect(self.use_default_device)
        self.use_default_device()
        self.player.setVideoOutput(video)
        self.player.positionChanged.connect(self.tick)
        self.player.mediaStatusChanged.connect(self.media_status)
        transport = QHBoxLayout()
        mid.addLayout(transport)
        self.time = QLabel()
        self.play_btn = self.tool("play", "Reproduzir / pausar (Espaço)", self.toggle)
        self.play_btn.setObjectName("accent")
        transport.addStretch()
        for w in (self.tool("start", "Voltar ao início", lambda: self.seek(0)), self.play_btn, self.time):
            transport.addWidget(w)
        transport.addStretch()

        side = self.panel(top, QVBoxLayout, 280)
        self.tabs = QTabWidget()
        side.addWidget(self.tabs)
        def page(name):
            w = QWidget()
            self.tabs.addTab(w, name)
            return QVBoxLayout(w)
        right = page("Clipe")
        self.fields = {}
        for title, rows in [("Tempo", [("start", "Início (s)", 0, 86400), ("end", "Fim (s)", 0, 86400),
                                       ("speed", "Velocidade", 0.5, 4)]),
                            ("Imagem", [("bright", "Brilho", -50, 50), ("contrast", "Contraste %", 50, 200),
                                        ("sat", "Saturação %", 0, 300)]),
                            ("Áudio", [("vol", "Volume %", 0, 300)])]:
            right.addWidget(self.label(title, "section"))
            form = QFormLayout()
            right.addLayout(form)
            for key, text, lo, hi in rows:
                box = QDoubleSpinBox() if key in ("start", "end", "speed") else QSpinBox()
                box.setRange(lo, hi)
                box.valueChanged.connect(lambda v, k=key: self.change(k, v))
                self.fields[key] = box
                form.addRow(text, box)
        right.addWidget(self.label("Texto e efeitos", "section"))
        self.rot = QComboBox()
        self.rot.addItems(["0", "90", "180", "270"])
        self.rot.currentTextChanged.connect(lambda v: self.change("rot", int(v)))
        self.fade = QCheckBox("Fade de entrada e saída")
        self.fade.toggled.connect(lambda v: self.change("fade", v))
        for w in (self.label("Rotação"), self.rot, self.fade):
            right.addWidget(w)
        right.addStretch()
        right = page("Texto")
        styles = QGridLayout()
        right.addLayout(styles)
        for n, name in enumerate(PRESETS):
            styles.addWidget(self.button(name, lambda k=name: self.preset(k)), n // 2, n % 2)
        self.words = QPlainTextEdit()
        self.words.setFixedHeight(70)
        self.words.textChanged.connect(lambda: self.change_text("text", self.words.toPlainText()))
        right.addWidget(self.words)
        self.font_box = QComboBox()
        self.fill_fonts()
        self.font_box.currentTextChanged.connect(lambda v: self.change_text("font", v))
        right.addWidget(self.font_box)
        right.addWidget(self.button("＋ Adicionar fonte (.ttf / .otf)", self.add_font))
        right.addWidget(self.button("Cor do texto", self.pick_color))
        form = QFormLayout()
        right.addLayout(form)
        self.text_boxes = {}
        for key, label, hi in [("size", "Tamanho", 40), ("outline", "Contorno", 12), ("x", "Posição X %", 100),
                               ("y", "Posição Y %", 100), ("at", "Começa em (s)", 86400), ("length", "Duração (s)", 86400)]:
            box = QDoubleSpinBox()
            box.setRange(0, hi)
            box.valueChanged.connect(lambda v, k=key: self.change_text(k, v))
            self.text_boxes[key] = box
            form.addRow(label, box)
        self.checks = {}
        for key, label in [("box", "Fundo atrás do texto"), ("fade", "Aparecer e sumir suave")]:
            self.checks[key] = QCheckBox(label)
            self.checks[key].toggled.connect(lambda v, k=key: self.change_text(k, v))
            right.addWidget(self.checks[key])
        right.addStretch()
        right = page("Som")
        form = QFormLayout()
        right.addLayout(form)
        self.sound_boxes = {}
        for key, text, hi in [("at", "Começa em (s)", 86400), ("length", "Duração (s)", 86400), ("vol", "Volume %", 300)]:
            box = QDoubleSpinBox()
            box.setRange(0, hi)
            box.valueChanged.connect(lambda v, k=key: self.change_sound(k, v))
            self.sound_boxes[key] = box
            form.addRow(text, box)
        right.addStretch()

        bottom = self.panel(self.vsplit, QVBoxLayout)
        tools = QHBoxLayout()
        bottom.addLayout(tools)
        tools.addWidget(self.label("TIMELINE"))
        tools.addSpacing(16)
        for group in [[("split", "Dividir (S)", self.split), ("in", "Marcar início (I)", lambda: self.mark("start")),
                       ("out", "Marcar fim (O)", lambda: self.mark("end"))],
                      [("copy", "Duplicar", self.duplicate), ("trash", "Remover (Del)", self.remove)]]:
            for kind, tip, fn in group:
                tools.addWidget(self.tool(kind, tip, fn))
            tools.addSpacing(16)
        for name, step in [("◀ Mover", -1), ("Mover ▶", 1)]:
            tools.addWidget(self.button(name, lambda s=step: self.move_clip(s)))
        tools.addStretch()
        zoom = QSlider(Qt.Horizontal)
        zoom.setRange(10, 200)
        zoom.setValue(60)
        zoom.setFixedWidth(100)
        tools.addWidget(self.label("Zoom"))
        tools.addWidget(zoom)
        self.timeline = Timeline(self)
        zoom.valueChanged.connect(lambda v: (setattr(self.timeline, "pps", v), self.timeline.refresh()))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.timeline)
        scroll.setMinimumHeight(140)
        bottom.addWidget(scroll)
        for key, fn in [("Space", self.toggle), ("I", lambda: self.mark("start")), ("O", lambda: self.mark("end")),
                        ("S", self.split), ("Delete", self.remove), ("Ctrl+S", self.save_project),
                        ("Ctrl+O", self.open_project), ("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo)]:
            QShortcut(QKeySequence(key), self).activated.connect(fn)
        self.size.currentTextChanged.connect(lambda _: self.render_texts())
        self.hsplit.setChildrenCollapsible(False)
        self.vsplit.setChildrenCollapsible(False)
        self.hsplit.setSizes([240, 740, 300])
        self.hsplit.setStretchFactor(1, 1)
        self.vsplit.setSizes([520, 260])
        self.vsplit.setStretchFactor(0, 1)
        store = QSettings("Penguin", "Editor")
        for name, split in (("h", self.hsplit), ("v", self.vsplit)):
            if store.value(name):
                split.restoreState(store.value(name))
        self.refresh(-1)
        self.render_texts()

    def selected_text(self):
        return self.texts[self.tsel] if 0 <= self.tsel < len(self.texts) else None

    def choose(self, kind="", i=-1):
        self.tsel = i if kind == "text" else -1
        self.sound = i if kind == "sound" else -1
        if kind:
            self.tabs.setCurrentIndex(1 if kind == "text" else 2)
        self.show_sound()
        self.show_text()

    def add_text(self):
        self.snapshot()
        uid = max([t["id"] for t in self.texts], default=0) + 1
        self.texts.append(dict(PRESETS["Título"], id=uid, text="Seu texto", font=self.fonts[0], x=50,
                               at=self.timeline.playhead, length=3.0, fade=True))
        self.choose("text", len(self.texts) - 1)
        self.timeline.refresh()
        self.render_texts()

    def show_text(self):
        t = self.selected_text()
        if t:
            self.loading = True
            if self.words.toPlainText() != t["text"]:
                self.words.setPlainText(t["text"])
            self.font_box.setCurrentText(t["font"])
            for k, box in self.text_boxes.items():
                box.setValue(t[k])
            for k, box in self.checks.items():
                box.setChecked(t[k])
            self.loading = False

    def change_text(self, key, value):
        t = self.selected_text()
        if t and not self.loading:
            self.snapshot(("text", t["id"], key))
            t[key] = max(0.2, value) if key == "length" else value
            self.timeline.refresh()
            self.render_texts()

    def preset(self, name):
        if not self.selected_text():
            self.add_text()
        self.snapshot()
        self.selected_text().update(PRESETS[name])
        self.show_text()
        self.render_texts()

    def pick_color(self):
        t = self.selected_text()
        if t:
            color = QColorDialog.getColor(QColor(t["color"]), self)
            if color.isValid():
                self.change_text("color", color.name())

    def fill_fonts(self):
        self.font_box.clear()
        for name in self.fonts:
            self.font_box.addItem(name)
            self.font_box.setItemData(self.font_box.count() - 1, QFont(name, 12), Qt.FontRole)

    def add_font(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Fontes", "", "Fontes (*.ttf *.otf)")
        if files:
            os.makedirs(USER_FONTS, exist_ok=True)
            for f in files:
                dest = os.path.join(USER_FONTS, os.path.basename(f))
                if not os.path.exists(dest):
                    shutil.copy(f, dest)
            self.loading = True
            self.fonts = load_fonts()
            self.fill_fonts()
            self.loading = False
            self.show_text()

    def render_texts(self):
        w, h = SIZES[self.size.currentText()]
        self.scene.setSceneRect(0, 0, w, h)
        self.video.setSize(QSizeF(w, h))
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        now = self.timeline.playhead
        for t in self.texts:
            if t["at"] <= now <= t["at"] + t["length"]:
                p.drawImage(0, 0, title_png(t, w, h))
        p.end()
        self.overlay.setPixmap(QPixmap.fromImage(img))
        self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Resize:
            self.view.fitInView(self.scene.sceneRect(), Qt.KeepAspectRatio)
        t = self.selected_text()
        if t and kind in (QEvent.MouseButtonPress, QEvent.MouseMove) and event.buttons() & Qt.LeftButton:
            pos = self.view.mapToScene(event.position().toPoint())
            self.snapshot(("drag", t["id"]))
            t["x"] = max(0, min(100, pos.x() / self.scene.width() * 100))
            t["y"] = max(0, min(100, pos.y() / self.scene.height() * 100))
            self.show_text()
            self.render_texts()
        return False

    def tool(self, kind, tip, fn):
        b = self.button("", fn)
        b.setIcon(tool_icon(kind))
        b.setToolTip(tip)
        b.setFixedSize(40, 34)
        b.setStyleSheet("padding:0")
        return b

    def use_default_device(self):
        for out in [self.audio] + [o for _, o in self.players.values()]:
            out.setDevice(QMediaDevices.defaultAudioOutput())
            out.setMuted(False)

    def set_playing(self, on):
        self.playing = on
        self.play_btn.setIcon(tool_icon("pause" if on else "play"))
        self.player.play() if on else self.player.pause()
        self.sync_sounds()

    def sync_sounds(self):
        t = self.timeline.playhead
        for a in self.sounds:
            if a["path"] + str(a["id"]) not in self.players:
                player, out = QMediaPlayer(self), QAudioOutput(self)
                player.setAudioOutput(out)
                player.setSource(QUrl.fromLocalFile(a["path"]))
                self.players[a["path"] + str(a["id"])] = (player, out)
        for key, (player, out) in self.players.items():
            a = next((x for x in self.sounds if x["path"] + str(x["id"]) == key), None)
            active = self.playing and a and a["at"] <= t < a["at"] + a["length"]
            if not active:
                player.pause()
                continue
            out.setVolume(min(a["vol"] / 100, 1))
            ms = int((a.get("start", 0) + t - a["at"]) * 1000)
            if player.playbackState() != QMediaPlayer.PlayingState or abs(player.position() - ms) > 400:
                player.setPosition(ms)
                player.play()

    def seek(self, t):
        t, acc = max(0.0, t), 0.0
        for i, c in enumerate(self.clips):
            d = (c["end"] - c["start"]) / c["speed"]
            if t < acc + d:
                self.select(i, c["start"] + (t - acc) * c["speed"])
                break
            acc += d
        self.timeline.playhead = t
        self.timeline.update()
        self.sync_sounds()
        self.render_texts()

    def show_sound(self):
        if 0 <= self.sound < len(self.sounds):
            self.loading = True
            for k, box in self.sound_boxes.items():
                box.setValue(self.sounds[self.sound][k])
            self.loading = False
        self.timeline.update()

    def change_sound(self, key, value):
        if self.loading or not 0 <= self.sound < len(self.sounds):
            return
        self.snapshot(("sound", self.sound, key))
        a = self.sounds[self.sound]
        a[key] = min(value, a["duration"] - a.get("start", 0)) if key == "length" else value
        self.timeline.refresh()

    def add_sounds(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Sons", "", "Áudio (*" + " *".join(AUDIO_EXT) + ")")
        self.load_sounds(files)

    def load_sounds(self, files):
        for path in files:
            length = audio_length(path)
            if not length:
                QMessageBox.warning(self, "Erro", f"Não consegui ler: {path}")
                continue
            self.snapshot()
            uid = max([a["id"] for a in self.sounds], default=0) + 1
            self.sounds.append(dict(id=uid, path=path, duration=length, length=length, start=0.0,
                                    at=self.timeline.playhead, vol=100))
            self.sound = len(self.sounds) - 1
        self.timeline.refresh()
        self.show_sound()

    def panel(self, parent, kind, width=0):
        frame = QFrame()
        frame.setObjectName("panel")
        if width:
            frame.setMinimumWidth(width)
        parent.addWidget(frame)
        return kind(frame)

    def label(self, text, name="title"):
        lb = QLabel(text)
        lb.setObjectName(name)
        return lb

    def button(self, name, fn, accent=False):
        b = QPushButton(name)
        b.setFocusPolicy(Qt.NoFocus)
        if accent:
            b.setObjectName("accent")
        b.clicked.connect(lambda _=False: fn())
        return b

    def current(self):
        return self.clips[self.row] if 0 <= self.row < len(self.clips) else None

    def total_time(self):
        return sum((c["end"] - c["start"]) / c["speed"] for c in self.clips)

    def snapshot(self, key=None):
        if key is None or key != self.last:
            self.history = (self.history + [self.state()])[-100:]
            self.future.clear()
        self.last = key

    def restore(self, src, dst):
        if src:
            dst.append(self.state())
            self.clips, self.sounds, self.texts, row = src.pop()
            self.sound = self.tsel = -1
            self.last = None
            self.refresh(row)
            self.render_texts()

    def state(self):
        return [dict(c) for c in self.clips], [dict(a) for a in self.sounds], [dict(t) for t in self.texts], self.row

    def undo(self):
        self.restore(self.history, self.future)

    def redo(self):
        self.restore(self.future, self.history)

    def refresh(self, row):
        self.row = -1 if not self.clips else max(0, min(row, len(self.clips) - 1))
        self.select(self.row)

    def select(self, row, at=None):
        self.row = row
        c = self.current()
        if not c:
            self.playing = False
            self.player.setSource(QUrl())
        else:
            self.loading = True
            for k, box in self.fields.items():
                box.setValue(c[k])
            self.rot.setCurrentText(str(c["rot"]))
            self.fade.setChecked(c["fade"])
            self.loading = False
            ms = int((c["start"] if at is None else at) * 1000)
            url = QUrl.fromLocalFile(c["path"])
            if self.player.source() != url:
                self.pending = (ms, self.playing)
                self.player.setSource(url)
            else:
                self.player.setPosition(ms)
            self.apply_preview()
        self.timeline.refresh()
        self.update_time(c["start"] if c and at is None else at or 0)

    def media_status(self, status):
        if status == QMediaPlayer.LoadedMedia and self.pending:
            ms, play = self.pending
            self.pending = None
            self.player.setPosition(ms)
            self.player.play() if play else self.player.pause()
        elif status == QMediaPlayer.EndOfMedia:
            self.next_clip()

    def apply_preview(self):
        c = self.current()
        self.player.setPlaybackRate(c["speed"])
        self.audio.setVolume(min(c["vol"] / 100, 1))

    def change(self, key, value):
        c = self.current()
        if not c or self.loading:
            return
        if key == "start":
            value = max(0, min(value, c["end"] - 0.1))
        if key == "end":
            value = min(c["duration"], max(value, c["start"] + 0.1))
        self.snapshot((self.row, key))
        c[key] = value
        self.apply_preview()
        self.timeline.refresh()

    def update_time(self, pos):
        c, t = self.current(), 0.0
        if c:
            t = sum((x["end"] - x["start"]) / x["speed"] for x in self.clips[:self.row])
            t += max(0, pos - c["start"]) / c["speed"]
        total = self.total_time()
        self.timeline.playhead = t
        self.timeline.update()
        self.time.setText(f"{int(t//60)}:{t%60:04.1f} / {int(total//60)}:{total%60:04.1f}")

    def tick(self, ms):
        c = self.current()
        if not c or self.pending:
            return
        self.update_time(ms / 1000)
        self.sync_sounds()
        if self.texts:
            self.render_texts()
        if self.playing and ms / 1000 >= c["end"]:
            self.next_clip()

    def next_clip(self):
        if not self.playing:
            return
        if self.row + 1 < len(self.clips):
            self.select(self.row + 1)
            if not self.pending:
                self.player.play()
        else:
            self.set_playing(False)

    def toggle(self):
        if not self.playing and self.timeline.playhead >= self.total_time() - 0.1:
            self.seek(0)
        self.set_playing(not self.playing and bool(self.clips))

    def mark(self, key):
        a, t = self.selected_text() or self.selected_sound(), self.timeline.playhead
        if a:
            if a["at"] < t < a["at"] + a["length"]:
                self.snapshot()
                if key == "start":
                    self.trim_left(a, t)
                else:
                    a["length"] = t - a["at"]
                self.timeline.refresh()
                self.show_sound()
                self.show_text()
        elif self.current():
            self.fields[key].setValue(self.player.position() / 1000)

    def selected_sound(self):
        return self.sounds[self.sound] if 0 <= self.sound < len(self.sounds) else None

    def trim_left(self, a, t):
        start = a.get("start", 0)
        delta = max(-min(start, a["at"]), min(t - a["at"], a["length"] - 0.2))
        a["at"] += delta
        a["start"] = start + delta
        a["length"] -= delta

    def split(self):
        x, t = self.selected_text(), self.timeline.playhead
        if x:
            if x["at"] + 0.1 < t < x["at"] + x["length"] - 0.1:
                self.snapshot()
                uid = max(i["id"] for i in self.texts) + 1
                self.texts.append(dict(x, id=uid, at=t, length=x["at"] + x["length"] - t))
                x["length"] = t - x["at"]
                self.timeline.refresh()
                self.show_text()
            return
        a = self.selected_sound()
        if a:
            if a["at"] + 0.1 < t < a["at"] + a["length"] - 0.1:
                self.snapshot()
                first = t - a["at"]
                uid = max(x["id"] for x in self.sounds) + 1
                self.sounds.insert(self.sound + 1, dict(a, id=uid, at=t, start=a.get("start", 0) + first,
                                                        length=a["length"] - first))
                self.sounds[self.sound]["length"] = first
                self.sound += 1
                self.timeline.refresh()
                self.show_sound()
                self.sync_sounds()
            return
        c, t = self.current(), self.player.position() / 1000
        if c and c["start"] + 0.1 < t < c["end"] - 0.1:
            self.snapshot()
            self.clips.insert(self.row + 1, dict(c, start=t))
            c["end"] = t
            self.refresh(self.row + 1)

    def move_clip(self, step):
        i, j = self.row, self.row + step
        if i >= 0 and 0 <= j < len(self.clips):
            self.snapshot()
            self.clips[i], self.clips[j] = self.clips[j], self.clips[i]
            self.refresh(j)

    def duplicate(self):
        if self.current():
            self.snapshot()
            self.clips.insert(self.row + 1, dict(self.current()))
            self.refresh(self.row + 1)

    def remove(self):
        if self.selected_text():
            self.snapshot()
            del self.texts[self.tsel]
            self.tsel = -1
            self.timeline.refresh()
            self.render_texts()
        elif 0 <= self.sound < len(self.sounds):
            self.snapshot()
            del self.sounds[self.sound]
            self.sound = -1
            self.timeline.refresh()
            self.sync_sounds()
        elif self.current():
            self.snapshot()
            del self.clips[self.row]
            self.refresh(self.row)

    def add(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Vídeos", "", "Vídeos (*.mp4 *.mov *.mkv *.avi *.webm)")
        self.load(files)

    def remember(self, path):
        if not any(self.library.item(i).toolTip() == path for i in range(self.library.count())):
            item = QListWidgetItem("🎬 " + os.path.basename(path))
            item.setToolTip(path)
            self.library.addItem(item)

    def load(self, files):
        for path in files:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            info = probe(path)
            QApplication.restoreOverrideCursor()
            if not info:
                QMessageBox.warning(self, "Erro", f"Não consegui ler: {path}")
                continue
            self.snapshot()
            self.remember(path)
            self.clips.append(dict(path=path, duration=info[0], audio=info[1], start=0.0, end=info[0],
                                   speed=1.0, vol=100, bright=0, contrast=100, sat=100,
                                   rot=0, text="", fade=False))
            self.refresh(len(self.clips) - 1)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        exts = (".mp4", ".mov", ".mkv", ".avi", ".webm")
        self.load_sounds([u.toLocalFile() for u in event.mimeData().urls()
                          if u.toLocalFile().lower().endswith(AUDIO_EXT)])
        self.load([u.toLocalFile() for u in event.mimeData().urls()
                   if u.toLocalFile().lower().endswith(exts)])

    def players_clear(self):
        for player, out in self.players.values():
            player.stop()
            player.deleteLater()
            out.deleteLater()
        self.players = {}

    def save_project(self):
        path, _ = QFileDialog.getSaveFileName(self, "Salvar", "", "Projeto (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"version": 2, "clips": self.clips, "sounds": self.sounds, "texts": self.texts}, f)

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "Abrir", "", "Projeto (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            data, missing = migrate(data)
            self.clips, self.sounds, self.texts = data["clips"], data["sounds"], data["texts"]
            self.players_clear()
            if missing:
                QMessageBox.warning(self, "Arquivos não encontrados", "\n".join(missing))
            self.sound = self.tsel = -1
            for c in self.clips:
                self.remember(c['path'])
            self.history.clear()
            self.future.clear()
            self.timeline.refresh()
            self.refresh(0)
        except Exception as e:
            QMessageBox.warning(self, "Erro", str(e))

    def export(self):
        if not self.clips or (self.job and self.job.isRunning()):
            return
        out, _ = QFileDialog.getSaveFileName(self, "Exportar", "video.mp4", "MP4 (*.mp4)")
        if not out:
            return
        sources = [x["path"] for x in self.clips + self.sounds]
        if os.path.abspath(out) in [os.path.abspath(p) for p in sources if p]:
            QMessageBox.warning(self, "Erro", "Escolha um nome diferente dos arquivos originais.")
            return
        self.job = Export([dict(c) for c in self.clips], SIZES[self.size.currentText()],
                          [dict(a) for a in self.sounds], out, [dict(t) for t in self.texts])
        self.job.progress.connect(self.progress.setValue)
        self.job.done.connect(self.finished)
        self.export_btn.setEnabled(False)
        self.progress.setValue(0)
        self.job.start()

    def cancel(self):
        if self.job and self.job.isRunning():
            self.job.stop = True
            if self.job.proc:
                self.job.proc.kill()

    def finished(self, error):
        self.export_btn.setEnabled(True)
        QMessageBox.information(self, "Exportação", error or "Vídeo exportado com sucesso!")

    def closeEvent(self, event):
        store = QSettings("Penguin", "Editor")
        store.setValue("h", self.hsplit.saveState())
        store.setValue("v", self.vsplit.saveState())
        self.cancel()
        if self.job:
            self.job.wait()
        event.accept()

if __name__ == "__main__":
    if "--assets" in sys.argv:
        make_assets()
        sys.exit()
    if sys.platform == "win32":  # ícone correto na barra de tarefas
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Penguin.Editor")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    app.setWindowIcon(QIcon(icon_pixmap(data=TASK_ICON_B64)))
    loading = Loading()
    loading.show()
    app.processEvents()
    try:
        import pyi_splash  # só existe dentro do .exe
        pyi_splash.close()
    except ImportError:
        pass
    win = Editor()

    def start():
        loading.timer.stop()
        win.showMaximized()
        loading.close()

    QTimer.singleShot(2400, start)
    sys.exit(app.exec())
