"""Tests for extract_chart_right_edge.py using synthetic images."""

import sys

import cv2
import extract_chart_right_edge as ecre
import numpy as np
import pytest


def make_image(path, size=(200, 100)):
    img = np.full((size[1], size[0], 3), 255, dtype=np.uint8)
    img[:, -1] = (0, 0, 255)
    assert cv2.imwrite(str(path), img)
    return str(path)


class TestExtractRightEdge:
    def test_default_output_path_and_size(self, tmp_path):
        src = make_image(tmp_path / "chart.png")
        out = ecre.extract_right_edge(src)
        assert out == str(tmp_path / "chart_right_edge.png")
        im = cv2.imread(str(out))
        assert im.shape[1::-1] == (50, 100)
        assert tuple(im[0, 49]) == (0, 0, 255)

    def test_custom_percent_and_output(self, tmp_path):
        src = make_image(tmp_path / "chart.png")
        dest = tmp_path / "out.png"
        out = ecre.extract_right_edge(src, 40, str(dest))
        assert out == str(dest)
        im = cv2.imread(str(dest))
        assert im.shape[1::-1] == (80, 100)

    def test_jpeg_quality_save(self, tmp_path):
        src = make_image(tmp_path / "chart.jpg")
        out = ecre.extract_right_edge(src, 50)
        assert out.endswith("chart_right_edge.jpg")
        im = cv2.imread(str(out))
        assert im.shape[1::-1] == (100, 100)


class TestExtractWithMarker:
    def test_creates_cropped_and_marked(self, tmp_path):
        src = make_image(tmp_path / "chart.png")
        cropped, marked = ecre.extract_right_edge_with_marker(src, 25)
        assert cropped == str(tmp_path / "chart_right_edge.png")
        assert marked == str(tmp_path / "chart_marked.png")
        im = cv2.imread(str(cropped))
        assert im.shape[1::-1] == (50, 100)
        im = cv2.imread(str(marked))
        assert im.shape[1::-1] == (200, 100)
        # boundary line drawn in red at x = 150
        assert tuple(im[50, 150]) == (0, 0, 255)

    def test_explicit_output_path(self, tmp_path):
        src = make_image(tmp_path / "chart.png")
        dest = tmp_path / "custom.png"
        cropped, _ = ecre.extract_right_edge_with_marker(src, 50, str(dest))
        assert cropped == str(dest)
        im = cv2.imread(str(dest))
        assert im.shape[1::-1] == (100, 100)

    @pytest.mark.parametrize("ext", ["gif", "webp", "png"])
    def test_formats(self, tmp_path, ext):
        src = make_image(tmp_path / f"chart.{ext}")
        cropped, marked = ecre.extract_right_edge_with_marker(src)
        assert cv2.imread(cropped).shape[:2] == (100, 50)
        assert cv2.imread(marked).shape[:2] == (100, 200)

    def test_write_failure(self, tmp_path, monkeypatch):
        src = make_image(tmp_path / "chart.png")
        monkeypatch.setattr(cv2, "imwrite", lambda *args: False)
        with pytest.raises(OSError, match="Cannot write"):
            ecre.extract_right_edge(src)


class TestProcessBreadthCharts:
    def test_processes_images_skips_derived_and_non_images(self, tmp_path, capsys):
        make_image(tmp_path / "SP500_breadth.png")
        make_image(tmp_path / "random.png")
        make_image(tmp_path / "old_right_edge.png")
        make_image(tmp_path / "old_marked.png")
        (tmp_path / "notes.txt").write_text("x")
        results = ecre.process_breadth_charts(str(tmp_path), 25)
        assert sorted(results) == sorted(
            [str(tmp_path / "SP500_breadth.png"), str(tmp_path / "random.png")]
        )
        assert (tmp_path / "SP500_breadth_right_edge.png").exists()
        assert "Processed: SP500_breadth.png" in capsys.readouterr().out

    def test_corrupt_image_reported_on_stderr(self, tmp_path, capsys):
        (tmp_path / "broken.png").write_bytes(b"not an image")
        make_image(tmp_path / "good.png")
        results = ecre.process_breadth_charts(str(tmp_path))
        captured = capsys.readouterr()
        assert list(results) == [str(tmp_path / "good.png")]
        assert "Error processing broken.png" in captured.err


class TestMain:
    def _run(self, monkeypatch, *argv):
        monkeypatch.setattr(sys, "argv", ["prog", *argv])
        ecre.main()

    def test_single_image(self, tmp_path, monkeypatch, capsys):
        src = make_image(tmp_path / "chart.png")
        self._run(monkeypatch, src, "--percent", "50")
        out = capsys.readouterr().out
        assert "Extracting right 50%" in out
        assert "Saved to:" in out
        im = cv2.imread(str(tmp_path / "chart_right_edge.png"))
        assert im.shape[1::-1] == (100, 100)

    def test_single_image_mark(self, tmp_path, monkeypatch, capsys):
        src = make_image(tmp_path / "chart.png")
        self._run(monkeypatch, src, "--mark")
        out = capsys.readouterr().out
        assert "Cropped image saved to" in out
        assert "Marked image saved to" in out
        assert (tmp_path / "chart_marked.png").exists()

    def test_dir_mode(self, tmp_path, monkeypatch, capsys):
        make_image(tmp_path / "a.png")
        self._run(monkeypatch, "--dir", str(tmp_path))
        assert "Processed 1 images" in capsys.readouterr().out

    def test_dir_not_found(self, tmp_path, monkeypatch, capsys):
        with pytest.raises(SystemExit) as exc:
            self._run(monkeypatch, "--dir", str(tmp_path / "missing"))
        assert exc.value.code == 1
        assert "Directory not found" in capsys.readouterr().err

    def test_no_args_prints_help(self, monkeypatch, capsys):
        with pytest.raises(SystemExit) as exc:
            self._run(monkeypatch)
        assert exc.value.code == 1
        assert "usage:" in capsys.readouterr().out

    def test_file_not_found(self, tmp_path, monkeypatch, capsys):
        with pytest.raises(SystemExit) as exc:
            self._run(monkeypatch, str(tmp_path / "nope.png"))
        assert exc.value.code == 1
        assert "File not found" in capsys.readouterr().err
