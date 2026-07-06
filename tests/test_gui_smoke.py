"""GUI smoke test (offscreen): window builds, queue + preview + settings work."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from tinytv_converter.specs import OutputFormat, TVModel  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_window_and_queue(app, sample_video):
    from tinytv_converter.gui import MainWindow

    win = MainWindow()
    win._add_paths([sample_video])
    assert win.file_list.count() == 1
    # duplicate adds are ignored
    win._add_paths([sample_video])
    assert win.file_list.count() == 1
    # selection triggers probe + preview render
    app.processEvents()
    assert "sample.mp4" in win.info_label.text()
    assert win.preview_label.pixmap() and not win.preview_label.pixmap().isNull()


def test_mp4_blocked_for_diy(app, sample_video, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from tinytv_converter.gui import MainWindow

    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda *a, **k: QMessageBox.Ok))
    win = MainWindow()
    win.model_combo.setCurrentIndex(
        [win.model_combo.itemData(i) for i in range(3)].index(TVModel.TINYTV_DIY))
    win.format_combo.setCurrentIndex(
        [win.format_combo.itemData(i) for i in range(3)].index(OutputFormat.MP4))
    # must have snapped back to .AVI
    assert win.format_combo.currentData() is OutputFormat.AVI
