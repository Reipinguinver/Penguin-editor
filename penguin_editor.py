import json, os, re, subprocess, sys, tempfile
import imageio_ffmpeg
from PySide6.QtCore import QRectF, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPainterPath, QPalette, QPen, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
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

class Export(QThread):
    progress = Signal(int)
    done = Signal(str)

    def __init__(self, clips, size, music, music_vol, out):
        super().__init__()
        self.clips, self.size, self.music = clips, size, music
        self.music_vol, self.out, self.proc, self.stop = music_vol, out, None, False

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
                if self.music:
                    args += ["-stream_loop", "-1", "-i", self.music, "-filter_complex",
                             f"[1:a]volume={self.music_vol/100}[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-shortest"]
                else:
                    args += ["-c", "copy"]
                self.run_ff(args + [self.out])
            self.progress.emit(100)
            self.done.emit("")
        except Exception as e:
            self.done.emit(str(e))

QSS = """
* {font-family:'Segoe UI';font-size:13px;color:#e4e7ec}
QMainWindow,QDialog,QMessageBox {background:#17181b}
#panel {background:#24262b}
QLabel#title {color:#8f96a1;font-weight:bold;padding:4px 0}
QLabel#section {font-weight:bold;border-top:1px solid #3a3f48;padding-top:8px}
QPushButton {background:#2d3138;border:0;border-radius:7px;padding:8px 12px}
QPushButton:hover {background:#3a3f48}
QPushButton:disabled {color:#8f96a1}
QPushButton#accent {background:#ff7a2f;color:white;font-weight:bold}
QListWidget,QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox {background:#1c1e22;border:1px solid #32363d;border-radius:6px;padding:5px}
QListWidget::item:selected {background:#ff7a2f;border-radius:4px}
QScrollArea {border:0;background:#1c1e22}
QProgressBar {background:#1c1e22;border:0;border-radius:6px;text-align:center}
QProgressBar::chunk {background:#ff7a2f;border-radius:6px}
"""

class Timeline(QWidget):
    clicked = Signal(int, float)

    def __init__(self, editor):
        super().__init__()
        self.ed, self.pps, self.playhead = editor, 60, 0.0
        self.setMinimumHeight(130)

    def refresh(self):
        self.setMinimumWidth(int(90 + self.ed.total_time() * self.pps + 100))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#1c1e22"))
        p.setPen(QColor("#8f96a1"))
        step = max(1, int(60 / self.pps + 0.99))
        for s in range(0, int((self.width() - 90) / self.pps) + 1, step):
            x = 90 + int(s * self.pps)
            p.drawText(x + 2, 15, f"{s // 60}:{s % 60:02d}")
            p.drawLine(x, 18, x, 24)
        p.drawText(10, 58, "▶ Vídeo")
        p.drawText(10, 104, "♪ Música")
        x = 90.0
        for i, c in enumerate(self.ed.clips):
            w = (c["end"] - c["start"]) / c["speed"] * self.pps
            r = QRectF(x + 1, 32, max(w - 2, 2), 42)
            p.setPen(QPen(QColor("#ffffff"), 2) if i == self.ed.row else Qt.NoPen)
            p.setBrush(QColor("#ff7a2f" if i == self.ed.row else "#9a5430"))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(QColor("white"))
            p.drawText(r.adjusted(6, 0, -4, 0), Qt.AlignVCenter, os.path.basename(c["path"]))
            x += w
        if self.ed.music and self.ed.clips:
            p.fillRect(QRectF(90, 84, x - 90, 30), QColor("#2a9d8f"))
            p.drawText(96, 104, os.path.basename(self.ed.music))
        head = int(90 + self.playhead * self.pps)
        p.setPen(QPen(QColor("#ff5d3a"), 2))
        p.drawLine(head, 0, head, self.height())

    def mousePressEvent(self, e):
        t, acc = max(0, (e.position().x() - 90) / self.pps), 0.0
        for i, c in enumerate(self.ed.clips):
            d = (c["end"] - c["start"]) / c["speed"]
            if t < acc + d:
                self.clicked.emit(i, c["start"] + (t - acc) * c["speed"])
                return
            acc += d

    mouseMoveEvent = mousePressEvent

class Editor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Penguin Editor")
        self.resize(1280, 780)
        self.setAcceptDrops(True)
        self.clips, self.row, self.music, self.job = [], -1, "", None
        self.loading, self.pending, self.history, self.future, self.last = False, None, [], [], None
        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(4)

        head = self.panel(main, QHBoxLayout)
        head.addWidget(QLabel("🐧 <b>Penguin Editor</b>"))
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

        top = QHBoxLayout()
        main.addLayout(top, 1)
        left = self.panel(top, QVBoxLayout, 230)
        left.addWidget(self.label("BIBLIOTECA"))
        left.addWidget(self.button("＋ Importar vídeos", self.add, True))
        self.library = QListWidget()
        self.library.itemDoubleClicked.connect(lambda it: self.load([it.toolTip()]))
        left.addWidget(self.library)
        left.addWidget(self.label("Duplo clique adiciona à timeline"))
        self.music_btn = self.button("♪ Música de fundo", self.pick_music)
        left.addWidget(self.music_btn)
        left.addWidget(self.button("Remover música", self.clear_music))
        self.music_vol = QSpinBox()
        self.music_vol.setRange(0, 200)
        self.music_vol.setValue(30)
        self.music_vol.setPrefix("Volume da música: ")
        self.music_vol.setSuffix(" %")
        left.addWidget(self.music_vol)

        mid = QVBoxLayout()
        top.addLayout(mid, 1)
        video = QVideoWidget()
        mid.addWidget(video, 1)
        self.player, self.audio = QMediaPlayer(), QAudioOutput()
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(video)
        self.player.positionChanged.connect(self.tick)
        self.player.mediaStatusChanged.connect(self.media_status)

        right = self.panel(top, QVBoxLayout, 270)
        right.addWidget(self.label("PROPRIEDADES"))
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
        self.text = QLineEdit()
        self.text.setPlaceholderText("Legenda do clipe")
        self.text.textChanged.connect(lambda v: self.change("text", v))
        self.rot = QComboBox()
        self.rot.addItems(["0", "90", "180", "270"])
        self.rot.currentTextChanged.connect(lambda v: self.change("rot", int(v)))
        self.fade = QCheckBox("Fade de entrada e saída")
        self.fade.toggled.connect(lambda v: self.change("fade", v))
        for w in (self.text, self.label("Rotação"), self.rot, self.fade):
            right.addWidget(w)
        right.addStretch()

        bottom = self.panel(main, QVBoxLayout)
        tools = QHBoxLayout()
        bottom.addLayout(tools)
        tools.addWidget(self.label("TIMELINE"))
        self.play_btn = self.button("▶ Reproduzir", self.toggle, True)
        tools.addWidget(self.play_btn)
        self.time = QLabel()
        tools.addWidget(self.time)
        tools.addStretch()
        for name, fn in [("[ Início", lambda: self.mark("start")), ("Fim ]", lambda: self.mark("end")),
                         ("✂ Dividir", self.split), ("Duplicar", self.duplicate),
                         ("◀ Mover", lambda: self.move_clip(-1)), ("Mover ▶", lambda: self.move_clip(1)),
                         ("Remover", self.remove)]:
            tools.addWidget(self.button(name, fn))
        zoom = QSlider(Qt.Horizontal)
        zoom.setRange(10, 200)
        zoom.setValue(60)
        zoom.setFixedWidth(100)
        tools.addWidget(self.label("Zoom"))
        tools.addWidget(zoom)
        self.timeline = Timeline(self)
        self.timeline.clicked.connect(self.select)
        zoom.valueChanged.connect(lambda v: (setattr(self.timeline, "pps", v), self.timeline.refresh()))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.timeline)
        scroll.setFixedHeight(150)
        bottom.addWidget(scroll)
        for key, fn in [("Space", self.toggle), ("I", lambda: self.mark("start")), ("O", lambda: self.mark("end")),
                        ("S", self.split), ("Delete", self.remove), ("Ctrl+S", self.save_project),
                        ("Ctrl+O", self.open_project), ("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo)]:
            QShortcut(QKeySequence(key), self).activated.connect(fn)
        self.refresh(-1)

    def panel(self, parent, kind, width=0):
        frame = QFrame()
        frame.setObjectName("panel")
        if width:
            frame.setFixedWidth(width)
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
            self.history = (self.history + [([dict(c) for c in self.clips], self.row)])[-100:]
            self.future.clear()
        self.last = key

    def restore(self, src, dst):
        if src:
            dst.append(([dict(c) for c in self.clips], self.row))
            self.clips, row = src.pop()
            self.last = None
            self.refresh(row)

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
            self.player.setSource(QUrl())
        else:
            self.loading = True
            for k, box in self.fields.items():
                box.setValue(c[k])
            self.rot.setCurrentText(str(c["rot"]))
            self.text.setText(c["text"])
            self.fade.setChecked(c["fade"])
            self.loading = False
            ms = int((c["start"] if at is None else at) * 1000)
            url = QUrl.fromLocalFile(c["path"])
            if self.player.source() != url:
                self.pending = (ms, self.player.playbackState() == QMediaPlayer.PlayingState)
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
        if self.player.playbackState() == QMediaPlayer.PlayingState and ms / 1000 >= c["end"]:
            self.next_clip()

    def next_clip(self):
        if self.row + 1 < len(self.clips):
            self.select(self.row + 1)
            if not self.pending:
                self.player.play()
            else:
                self.pending = (self.pending[0], True)
        else:
            self.player.pause()
            self.play_btn.setText("▶ Reproduzir")

    def toggle(self):
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.player.pause() if playing else self.player.play()
        self.play_btn.setText("▶ Reproduzir" if playing else "⏸ Pausar")

    def mark(self, key):
        if self.current():
            self.fields[key].setValue(self.player.position() / 1000)

    def split(self):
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
        if self.current():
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
        self.load([u.toLocalFile() for u in event.mimeData().urls()
                   if u.toLocalFile().lower().endswith(exts)])

    def pick_music(self):
        self.music, _ = QFileDialog.getOpenFileName(self, "Música", "", "Áudio (*.mp3 *.wav *.m4a *.aac *.ogg)")
        self.music_btn.setText(os.path.basename(self.music) or "♪ Música de fundo")
        self.timeline.refresh()

    def clear_music(self):
        self.music = ""
        self.music_btn.setText("♪ Música de fundo")
        self.timeline.refresh()

    def save_project(self):
        path, _ = QFileDialog.getSaveFileName(self, "Salvar", "", "Projeto (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"clips": self.clips, "music": self.music}, f)

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "Abrir", "", "Projeto (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.clips, self.music = data["clips"], data["music"]
            self.music_btn.setText(os.path.basename(self.music) or "Música de fundo")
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
        sources = [c["path"] for c in self.clips] + [self.music]
        if os.path.abspath(out) in [os.path.abspath(p) for p in sources if p]:
            QMessageBox.warning(self, "Erro", "Escolha um nome diferente dos arquivos originais.")
            return
        self.job = Export([dict(c) for c in self.clips], SIZES[self.size.currentText()],
                          self.music, self.music_vol.value(), out)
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
        self.cancel()
        if self.job:
            self.job.wait()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    win = Editor()
    win.showMaximized()
    try:
        import pyi_splash  # só existe dentro do .exe
        pyi_splash.close()
    except ImportError:
        pass
    sys.exit(app.exec())
