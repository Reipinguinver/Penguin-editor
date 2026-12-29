import json, os, re, subprocess, sys, tempfile
import imageio_ffmpeg
from PySide6.QtCore import Qt, QThread, QUrl, Signal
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

class Editor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Penguin Editor")
        self.resize(1150, 720)
        self.clips, self.music, self.job, self.loading = [], "", None, False
        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        top = QHBoxLayout()
        main.addLayout(top, 1)

        left = QVBoxLayout()
        top.addLayout(left, 1)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.select)
        left.addWidget(QLabel("Linha do tempo (ordem final)"))
        left.addWidget(self.list)
        for name, fn in [("Adicionar vídeos", self.add), ("Subir", lambda: self.move_clip(-1)),
                         ("Descer", lambda: self.move_clip(1)), ("Duplicar", self.duplicate),
                         ("Remover", self.remove), ("Abrir projeto", self.open_project),
                         ("Salvar projeto", self.save_project)]:
            left.addWidget(self.button(name, fn))

        mid = QVBoxLayout()
        top.addLayout(mid, 3)
        video = QVideoWidget()
        mid.addWidget(video, 1)
        self.player, self.audio = QMediaPlayer(), QAudioOutput()
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(video)
        self.seek = QSlider(Qt.Horizontal)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.time = QLabel("0.00 s")
        self.player.durationChanged.connect(lambda d: self.seek.setMaximum(d))
        self.player.positionChanged.connect(self.tick)
        mid.addWidget(self.seek)
        bar = QHBoxLayout()
        mid.addLayout(bar)
        for name, fn in [("Play / Pausa", self.toggle), ("Marcar início", lambda: self.mark("start")),
                         ("Marcar fim", lambda: self.mark("end")), ("Dividir aqui", self.split)]:
            bar.addWidget(self.button(name, fn))
        bar.addWidget(self.time)

        form = QFormLayout()
        top.addLayout(form, 1)
        self.fields = {}
        for key, label, lo, hi, cls in [
                ("start", "Início (s)", 0, 86400, QDoubleSpinBox), ("end", "Fim (s)", 0, 86400, QDoubleSpinBox),
                ("speed", "Velocidade", 0.5, 4, QDoubleSpinBox), ("vol", "Volume %", 0, 300, QSpinBox),
                ("bright", "Brilho", -50, 50, QSpinBox), ("contrast", "Contraste %", 50, 200, QSpinBox),
                ("sat", "Saturação %", 0, 300, QSpinBox)]:
            box = cls()
            box.setRange(lo, hi)
            box.valueChanged.connect(lambda v, k=key: self.change(k, v))
            self.fields[key] = box
            form.addRow(label, box)
        self.rot = QComboBox()
        self.rot.addItems(["0", "90", "180", "270"])
        self.rot.currentTextChanged.connect(lambda v: self.change("rot", int(v)))
        self.text = QLineEdit()
        self.text.textChanged.connect(lambda v: self.change("text", v))
        self.fade = QCheckBox("Fade de entrada e saída")
        self.fade.toggled.connect(lambda v: self.change("fade", v))
        form.addRow("Rotação", self.rot)
        form.addRow("Legenda", self.text)
        form.addRow(self.fade)

        bottom = QHBoxLayout()
        main.addLayout(bottom)
        self.music_btn = self.button("Música de fundo", self.pick_music)
        self.music_vol = QSpinBox()
        self.music_vol.setRange(0, 200)
        self.music_vol.setValue(30)
        self.music_vol.setSuffix(" %")
        self.size = QComboBox()
        self.size.addItems(SIZES)
        self.bar = QProgressBar()
        self.export_btn = self.button("Exportar MP4", self.export)
        for widget in (self.music_btn, self.music_vol, self.size, self.bar, self.export_btn,
                       self.button("Cancelar", self.cancel)):
            bottom.addWidget(widget)

        self.setAcceptDrops(True)
        for key, fn in [("Space", self.toggle), ("I", lambda: self.mark("start")),
                        ("O", lambda: self.mark("end")), ("S", self.split), ("Delete", self.remove),
                        ("Ctrl+S", self.save_project), ("Ctrl+O", self.open_project)]:
            QShortcut(QKeySequence(key), self).activated.connect(fn)
        self.statusBar().showMessage(
            "Arraste vídeos para a janela  |  Espaço: play  I: início  O: fim  S: dividir  Del: remover")
        self.total = QLabel()
        left.addWidget(self.total)
        self.update_total()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        exts = (".mp4", ".mov", ".mkv", ".avi", ".webm")
        self.load([u.toLocalFile() for u in event.mimeData().urls()
                   if u.toLocalFile().lower().endswith(exts)])

    def update_total(self):
        t = sum((c["end"] - c["start"]) / c["speed"] for c in self.clips)
        self.total.setText(f"Duração final: {int(t // 60)}:{t % 60:04.1f}")

    def button(self, name, fn):
        b = QPushButton(name)
        b.clicked.connect(lambda _=False: fn())
        return b

    def current(self):
        i = self.list.currentRow()
        return self.clips[i] if 0 <= i < len(self.clips) else None

    def refresh(self, row):
        self.list.blockSignals(True)
        self.list.clear()
        for c in self.clips:
            self.list.addItem(f"{os.path.basename(c['path'])}  [{c['start']:.1f} – {c['end']:.1f}]")
        self.list.blockSignals(False)
        self.update_total()
        self.list.setCurrentRow(min(row, len(self.clips) - 1))
        self.select()

    def add(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Vídeos", "", "Vídeos (*.mp4 *.mov *.mkv *.avi *.webm)")
        self.load(files)

    def load(self, files):
        for path in files:
            info = probe(path)
            if not info:
                QMessageBox.warning(self, "Erro", f"Não consegui ler: {path}")
                continue
            self.clips.append(dict(path=path, duration=info[0], audio=info[1], start=0.0, end=info[0],
                                   speed=1.0, vol=100, bright=0, contrast=100, sat=100,
                                   rot=0, text="", fade=False))
        self.refresh(len(self.clips) - 1)

    def select(self, *_):
        c = self.current()
        if not c:
            self.player.setSource(QUrl())
            return
        self.loading = True
        for k, box in self.fields.items():
            box.setValue(c[k])
        self.rot.setCurrentText(str(c["rot"]))
        self.text.setText(c["text"])
        self.fade.setChecked(c["fade"])
        self.loading = False
        self.player.setSource(QUrl.fromLocalFile(c["path"]))
        self.player.pause()
        self.player.setPosition(int(c["start"] * 1000))

    def change(self, key, value):
        c = self.current()
        if not c or self.loading:
            return
        if key == "start":
            value = max(0, min(value, c["end"] - 0.1))
        if key == "end":
            value = min(c["duration"], max(value, c["start"] + 0.1))
        c[key] = value
        self.update_total()
        i = self.list.currentRow()
        self.list.item(i).setText(f"{os.path.basename(c['path'])}  [{c['start']:.1f} – {c['end']:.1f}]")

    def tick(self, ms):
        self.seek.setValue(ms)
        self.time.setText(f"{ms/1000:.2f} s")

    def toggle(self):
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.player.pause() if playing else self.player.play()

    def mark(self, key):
        if self.current():
            self.fields[key].setValue(self.player.position() / 1000)

    def split(self):
        c, t, i = self.current(), self.player.position() / 1000, self.list.currentRow()
        if c and c["start"] + 0.1 < t < c["end"] - 0.1:
            self.clips.insert(i + 1, dict(c, start=t))
            c["end"] = t
            self.refresh(i + 1)

    def move_clip(self, step):
        i = self.list.currentRow()
        j = i + step
        if i >= 0 and 0 <= j < len(self.clips):
            self.clips[i], self.clips[j] = self.clips[j], self.clips[i]
            self.refresh(j)

    def duplicate(self):
        if self.current():
            i = self.list.currentRow()
            self.clips.insert(i + 1, dict(self.current()))
            self.refresh(i + 1)

    def remove(self):
        if self.current():
            i = self.list.currentRow()
            del self.clips[i]
            self.refresh(i)

    def pick_music(self):
        self.music, _ = QFileDialog.getOpenFileName(self, "Música", "", "Áudio (*.mp3 *.wav *.m4a *.aac *.ogg)")
        self.music_btn.setText(os.path.basename(self.music) or "Música de fundo")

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
        self.job.progress.connect(self.bar.setValue)
        self.job.done.connect(self.finished)
        self.export_btn.setEnabled(False)
        self.bar.setValue(0)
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
    app.setApplicationName("Penguin Editor")
    pal = QPalette()
    for role, color in [("Window", "#1e2229"), ("WindowText", "#eef2f7"), ("Base", "#15181d"),
                        ("AlternateBase", "#1e2229"), ("Text", "#eef2f7"), ("Button", "#2b313b"),
                        ("ButtonText", "#eef2f7"), ("Highlight", "#f59e0b"),
                        ("HighlightedText", "#111111"), ("ToolTipBase", "#2b313b"),
                        ("ToolTipText", "#eef2f7")]:
        pal.setColor(getattr(QPalette, role), QColor(color))
    app.setPalette(pal)
    win = Editor()
    win.show()
    sys.exit(app.exec())
