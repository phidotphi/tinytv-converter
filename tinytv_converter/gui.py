"""PySide6 GUI mirroring the official TinyTV Converter app."""

from __future__ import annotations

import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import __version__, ffmpeg_cmds
from .convert import ConversionCancelled, ConversionError, convert
from .probe import VideoInfo, probe
from .specs import (
    INPUT_EXTENSIONS,
    SPECS,
    ModelSpec,
    OutputFormat,
    ScalingMode,
    TVModel,
    estimate_output_bytes,
    output_size,
)

MODEL_ORDER = [TVModel.TINYTV_2, TVModel.TINYTV_MINI, TVModel.TINYTV_DIY]
SCALE_LABELS = [
    ("Contain / Letterbox", ScalingMode.CONTAIN),
    ("Cover / Zoom", ScalingMode.COVER),
    ("Fill / Stretch", ScalingMode.FILL),
]
FORMAT_LABELS = [
    (".AVI", OutputFormat.AVI),
    (".TSV", OutputFormat.TSV),
    (".MP4", OutputFormat.MP4),
]


class ConvertWorker(QThread):
    file_started = Signal(int, str)
    file_progress = Signal(int)      # 0..100 for current file
    file_finished = Signal(int, str, str)  # index, outfile, error ("" if ok)
    all_done = Signal(int, int)      # ok_count, fail_count

    def __init__(self, files: list[Path], outdir: Path | None, model: TVModel,
                 fmt: OutputFormat, mode: ScalingMode, normalize: bool):
        super().__init__()
        self.files = files
        self.outdir = outdir
        self.model = model
        self.fmt = fmt
        self.mode = mode
        self.normalize = normalize
        self.cancel_event = threading.Event()

    def run(self):
        ok = failed = 0
        for i, infile in enumerate(self.files):
            if self.cancel_event.is_set():
                break
            outdir = self.outdir or infile.parent
            outfile = outdir / (infile.stem + "." + self.fmt.value)
            self.file_started.emit(i, infile.name)
            try:
                convert(
                    infile, outfile, self.model, self.fmt, self.mode,
                    normalize=self.normalize,
                    progress=lambda f: self.file_progress.emit(int(f * 100)),
                    cancel=self.cancel_event,
                )
                ok += 1
                self.file_finished.emit(i, str(outfile), "")
            except ConversionCancelled:
                self.file_finished.emit(i, "", "cancelled")
                break
            except (ConversionError, ValueError, OSError) as exc:
                failed += 1
                self.file_finished.emit(i, "", str(exc))
        self.all_done.emit(ok, failed)

    def cancel(self):
        self.cancel_event.set()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"TinyTV Converter {__version__} (Linux)")
        self.setAcceptDrops(True)
        self.worker: ConvertWorker | None = None
        self.outdir: Path | None = None
        self._current_info: VideoInfo | None = None
        self._build_ui()
        self._on_settings_changed()

    # ---------- UI construction ----------

    def _build_ui(self):
        root = QWidget()
        layout = QHBoxLayout(root)

        # Left: queue
        queue_box = QGroupBox("Videos")
        ql = QVBoxLayout(queue_box)
        self.file_list = QListWidget()
        self.file_list.currentRowChanged.connect(self._on_selection_changed)
        ql.addWidget(self.file_list)
        row = QHBoxLayout()
        for label, slot in (("Add Videos…", self._add_videos),
                            ("Add Folder…", self._add_folder),
                            ("Remove", self._remove_selected),
                            ("Clear", self._clear)):
            b = QPushButton(label)
            b.clicked.connect(slot)
            row.addWidget(b)
        ql.addLayout(row)
        hint = QLabel("Tip: drag && drop video files anywhere in the window")
        hint.setStyleSheet("color: gray")
        ql.addWidget(hint)
        layout.addWidget(queue_box, stretch=1)

        # Right: settings + preview + convert
        right = QVBoxLayout()

        settings_box = QGroupBox("Output Settings")
        form = QFormLayout(settings_box)
        self.model_combo = QComboBox()
        for m in MODEL_ORDER:
            self.model_combo.addItem(SPECS[m].display_name, m)
        self.scale_combo = QComboBox()
        for label, mode in SCALE_LABELS:
            self.scale_combo.addItem(label, mode)
        self.format_combo = QComboBox()
        for label, fmt in FORMAT_LABELS:
            self.format_combo.addItem(label, fmt)
        self.normalize_check = QCheckBox("Normalize audio volume")
        self.mp4_warning = QLabel(
            "MP4 requires firmware 1.3.0+ — see tinytv.us/Update")
        self.mp4_warning.setStyleSheet("color: #d03030")
        self.mp4_warning.hide()
        form.addRow("TV Type:", self.model_combo)
        form.addRow("Scaling:", self.scale_combo)
        form.addRow("Format:", self.format_combo)
        form.addRow(self.normalize_check)
        form.addRow(self.mp4_warning)
        for combo in (self.model_combo, self.scale_combo, self.format_combo):
            combo.currentIndexChanged.connect(self._on_settings_changed)
        right.addWidget(settings_box)

        preview_box = QGroupBox("Preview")
        pv = QVBoxLayout(preview_box)
        self.preview_label = QLabel("Add a video to see a preview")
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setMinimumSize(420, 280)
        self.info_label = QLabel("")
        self.info_label.setAlignment(Qt.AlignCenter)
        pv.addWidget(self.preview_label)
        pv.addWidget(self.info_label)
        right.addWidget(preview_box, stretch=1)

        out_row = QHBoxLayout()
        self.outdir_label = QLabel("Output: next to each input file")
        outdir_btn = QPushButton("Choose Output Folder…")
        outdir_btn.clicked.connect(self._choose_outdir)
        out_row.addWidget(self.outdir_label, stretch=1)
        out_row.addWidget(outdir_btn)
        right.addLayout(out_row)

        self.progress = QProgressBar()
        self.progress.setFormat("%p%")
        self.status_label = QLabel("Ready")
        self.convert_btn = QPushButton("Convert")
        self.convert_btn.clicked.connect(self._start_or_cancel)
        right.addWidget(self.progress)
        right.addWidget(self.status_label)
        right.addWidget(self.convert_btn)

        layout.addLayout(right, stretch=1)
        self.setCentralWidget(root)

    # ---------- queue management ----------

    def _add_paths(self, paths: list[Path]):
        existing = {self.file_list.item(i).data(Qt.UserRole)
                    for i in range(self.file_list.count())}
        for p in paths:
            if p in existing or p.suffix.lower() not in INPUT_EXTENSIONS:
                continue
            item = QListWidgetItem(p.name)
            item.setData(Qt.UserRole, p)
            item.setToolTip(str(p))
            self.file_list.addItem(item)
        if self.file_list.currentRow() < 0 and self.file_list.count():
            self.file_list.setCurrentRow(0)

    def _add_videos(self):
        patterns = " ".join(f"*{e}" for e in sorted(INPUT_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(
            self, "Open Videos", "", f"Videos ({patterns});;All files (*)")
        self._add_paths([Path(f) for f in files])

    def _add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Open Directory")
        if folder:
            self._add_paths(sorted(
                f for f in Path(folder).rglob("*")
                if f.is_file() and f.suffix.lower() in INPUT_EXTENSIONS))

    def _remove_selected(self):
        row = self.file_list.currentRow()
        if row >= 0:
            self.file_list.takeItem(row)

    def _clear(self):
        self.file_list.clear()
        self.preview_label.setText("Add a video to see a preview")
        self.preview_label.setPixmap(QPixmap())
        self.info_label.setText("")

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent):
        paths = []
        for url in event.mimeData().urls():
            p = Path(url.toLocalFile())
            if p.is_dir():
                paths.extend(sorted(
                    f for f in p.rglob("*")
                    if f.is_file() and f.suffix.lower() in INPUT_EXTENSIONS))
            else:
                paths.append(p)
        self._add_paths(paths)

    # ---------- settings / preview ----------

    def _selected(self) -> tuple[TVModel, ModelSpec, OutputFormat, ScalingMode]:
        model = self.model_combo.currentData()
        return (model, SPECS[model], self.format_combo.currentData(),
                self.scale_combo.currentData())

    def _on_settings_changed(self, *_):
        model, spec, fmt, _ = self._selected()
        self.mp4_warning.setVisible(fmt is OutputFormat.MP4)
        if fmt is OutputFormat.MP4 and not spec.supports_mp4:
            QMessageBox.warning(
                self, "Not supported",
                f"{spec.display_name} does not support MP4 output.\n"
                "Switching back to .AVI.")
            self.format_combo.setCurrentIndex(0)
            return
        self._on_selection_changed(self.file_list.currentRow())

    def _on_selection_changed(self, row: int):
        if row < 0:
            return
        path: Path = self.file_list.item(row).data(Qt.UserRole)
        model, spec, fmt, mode = self._selected()
        try:
            info = probe(str(path))
        except (subprocess.CalledProcessError, ValueError, OSError):
            self.info_label.setText(f"{path.name}: cannot read video")
            return
        est = estimate_output_bytes(spec, fmt, info.duration_s)
        mins, secs = divmod(int(info.duration_s), 60)
        self.info_label.setText(
            f"{path.name} · {info.width}x{info.height} · {mins}:{secs:02d}"
            f" · output ~{est / 1e6:.1f} MB")
        self._render_preview(path, info, spec, fmt, mode)

    def _render_preview(self, path: Path, info: VideoInfo, spec: ModelSpec,
                        fmt: OutputFormat, mode: ScalingMode):
        w, h = output_size(spec, fmt)
        pw, ph = w * 2, h * 2  # official app previews at 2x output size
        cmd = ffmpeg_cmds.preview_frame_command(
            str(path), info.duration_s / 2, pw, ph, mode)
        try:
            raw = subprocess.run(cmd, capture_output=True, timeout=15,
                                 check=True).stdout
        except (subprocess.SubprocessError, OSError):
            self.preview_label.setText("Preview unavailable")
            return
        if len(raw) < pw * ph * 3:
            self.preview_label.setText("Preview unavailable")
            return
        img = QImage(raw[:pw * ph * 3], pw, ph, pw * 3, QImage.Format_RGB888)
        pix = QPixmap.fromImage(img).scaled(
            self.preview_label.size(), Qt.KeepAspectRatio,
            Qt.SmoothTransformation)
        self.preview_label.setPixmap(pix)

    def _choose_outdir(self):
        folder = QFileDialog.getExistingDirectory(self, "Output Folder")
        if folder:
            self.outdir = Path(folder)
            self.outdir_label.setText(f"Output: {folder}")

    # ---------- conversion ----------

    def _start_or_cancel(self):
        if self.worker is not None:
            self.worker.cancel()
            self.convert_btn.setEnabled(False)
            return
        files = [self.file_list.item(i).data(Qt.UserRole)
                 for i in range(self.file_list.count())]
        if not files:
            QMessageBox.information(self, "Nothing to convert",
                                    "Add one or more videos first.")
            return
        model, _, fmt, mode = self._selected()
        self.worker = ConvertWorker(files, self.outdir, model, fmt, mode,
                                    self.normalize_check.isChecked())
        self.worker.file_started.connect(self._on_file_started)
        self.worker.file_progress.connect(self.progress.setValue)
        self.worker.file_finished.connect(self._on_file_finished)
        self.worker.all_done.connect(self._on_all_done)
        self.convert_btn.setText("Cancel")
        self._set_controls_enabled(False)
        self.worker.start()

    def _on_file_started(self, index: int, name: str):
        total = self.file_list.count()
        self.status_label.setText(f"Converting {index + 1}/{total}: {name}")
        self.progress.setValue(0)
        self.file_list.setCurrentRow(index)

    def _on_file_finished(self, index: int, outfile: str, error: str):
        item = self.file_list.item(index)
        if error == "cancelled":
            self.status_label.setText("Cancelled")
        elif error:
            item.setText(f"✗ {item.data(Qt.UserRole).name}")
            item.setToolTip(error)
        else:
            item.setText(f"✓ {item.data(Qt.UserRole).name}")
            item.setToolTip(f"Saved to {outfile}")

    def _on_all_done(self, ok: int, failed: int):
        self.worker = None
        self.convert_btn.setText("Convert")
        self.convert_btn.setEnabled(True)
        self._set_controls_enabled(True)
        self.progress.setValue(100 if ok and not failed else self.progress.value())
        summary = f"Done: {ok} converted"
        if failed:
            summary += f", {failed} failed (hover ✗ items for details)"
        self.status_label.setText(summary)

    def _set_controls_enabled(self, enabled: bool):
        for w in (self.model_combo, self.scale_combo, self.format_combo,
                  self.normalize_check, self.file_list):
            w.setEnabled(enabled)

    def closeEvent(self, event):
        if self.worker is not None:
            self.worker.cancel()
            self.worker.wait(10_000)
        event.accept()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("TinyTV Converter")
    win = MainWindow()
    win.resize(980, 560)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
