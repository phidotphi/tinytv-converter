"""Command-line interface: tinytv-convert."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .avicheck import check_avi
from .convert import ConversionCancelled, ConversionError, convert
from .probe import probe
from .specs import (
    INPUT_EXTENSIONS,
    SPECS,
    OutputFormat,
    ScalingMode,
    TVModel,
    estimate_output_bytes,
)

_MODEL_CHOICES = {m.value: m for m in TVModel}
_FORMAT_CHOICES = {f.value: f for f in OutputFormat}
_SCALE_CHOICES = {s.value: s for s in ScalingMode}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tinytv-convert",
        description="Convert videos for TinyCircuits TinyTV devices "
                    "(Linux port of the official TinyTV Converter).",
    )
    p.add_argument("inputs", nargs="+",
                   help="input video files or directories (recursed)")
    p.add_argument("-t", "--tv", choices=_MODEL_CHOICES, default="tv2",
                   help="target device: tv2 = TinyTV 2 (210x135), "
                        "mini = TinyTV Mini (64x64), "
                        "diy = TinyTV DIY Kit (96x64)  [default: tv2]")
    p.add_argument("-f", "--format", choices=_FORMAT_CHOICES, default="avi",
                   help="output format; mp4 needs firmware 1.3.0+ and is not "
                        "supported by the DIY Kit  [default: avi]")
    p.add_argument("-s", "--scale", choices=_SCALE_CHOICES, default="contain",
                   help="contain = letterbox, cover = zoom+crop, "
                        "fill = stretch  [default: contain]")
    p.add_argument("-n", "--normalize", action="store_true",
                   help="normalize audio volume (peak-based, like the "
                        "official app)")
    p.add_argument("-o", "--output-dir", type=Path, default=None,
                   help="output directory [default: alongside each input]")
    p.add_argument("--check", action="store_true",
                   help="after converting, verify the .avi against the "
                        "firmware parser constraints (avi format only)")
    return p


def collect_inputs(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            files.extend(sorted(
                f for f in path.rglob("*")
                if f.is_file() and f.suffix.lower() in INPUT_EXTENSIONS
            ))
        elif path.is_file():
            files.append(path)
        else:
            print(f"warning: {path} not found, skipping", file=sys.stderr)
    return files


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    model = _MODEL_CHOICES[args.tv]
    fmt = _FORMAT_CHOICES[args.format]
    mode = _SCALE_CHOICES[args.scale]
    spec = SPECS[model]

    if fmt is OutputFormat.MP4 and not spec.supports_mp4:
        print("error: the TinyTV DIY Kit does not support MP4 output "
              "(use avi or tsv)", file=sys.stderr)
        return 2

    files = collect_inputs(args.inputs)
    if not files:
        print("error: no input files found", file=sys.stderr)
        return 2

    failures = 0
    for i, infile in enumerate(files, 1):
        outdir = args.output_dir or infile.parent
        outfile = outdir / (infile.stem + "." + fmt.value)
        prefix = f"[{i}/{len(files)}] {infile.name}"
        try:
            info = probe(str(infile))
            est = estimate_output_bytes(spec, fmt, info.duration_s)
            print(f"{prefix}: {info.width}x{info.height} "
                  f"{info.duration_s:.1f}s -> {outfile.name} "
                  f"(~{est / 1e6:.1f} MB)")
            convert(infile, outfile, model, fmt, mode,
                    normalize=args.normalize,
                    progress=_ProgressPrinter(prefix))
            print()
        except KeyboardInterrupt:
            print("\ncancelled", file=sys.stderr)
            return 130
        except (ConversionError, ConversionCancelled, ValueError,
                OSError) as exc:
            print(f"\n{prefix}: FAILED: {exc}", file=sys.stderr)
            failures += 1
            continue

        if args.check and fmt is OutputFormat.AVI:
            report = check_avi(str(outfile), model)
            if report.ok:
                print(f"  check: OK ({report.video_chunks} frames, "
                      f"{report.fps:.0f} fps, max jpeg "
                      f"{report.max_video_chunk} B, max audio chunk "
                      f"{report.max_audio_chunk} B)")
            else:
                failures += 1
                print("  check: PROBLEMS", file=sys.stderr)
                for problem in report.problems:
                    print(f"    - {problem}", file=sys.stderr)

    return 1 if failures else 0


class _ProgressPrinter:
    def __init__(self, prefix: str):
        self._prefix = prefix
        self._last = -1

    def __call__(self, fraction: float) -> None:
        pct = int(fraction * 100)
        if pct != self._last and sys.stdout.isatty():
            self._last = pct
            bar = "#" * (pct // 4)
            print(f"\r  [{bar:<25}] {pct:3d}%", end="", flush=True)


if __name__ == "__main__":
    sys.exit(main())
