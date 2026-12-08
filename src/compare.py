"""Compare Granite Docling V2 against the archived Markdown from the first run."""

import argparse
import gc
import os
from html import escape
from pathlib import Path
from time import perf_counter
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
FIRST_RUN = ROOT / "data" / "processed" / "first-run"
COMPARISONS = ROOT / "data" / "comparisons"
MODELS = (
    ("500M", "5c755096c2bda47ca448794fb842f758dd959a58"),
    ("2B", "1188de9c73d1944d15bbd03ea8691fffe9d1ac09"),
)


def model_repo(size: str) -> str:
    return f"ibm-granite/granite-docling-v2-{size.lower()}"


def download_models() -> None:
    from huggingface_hub import snapshot_download

    for size, revision in MODELS:
        repo = model_repo(size)
        print(f"Downloading {repo}", flush=True)
        print(snapshot_download(repo, revision=revision, token=False))


def parse_range(value: str) -> tuple[int, int]:
    start, separator, end = value.partition("-")
    try:
        first, last = int(start), int(end if separator else start)
    except ValueError:
        raise argparse.ArgumentTypeError(
            "Use a number or an inclusive range like 4-7."
        ) from None
    if first < 1 or last < first:
        raise argparse.ArgumentTypeError("Use positive numbers in ascending order.")
    return first, last


def build_granite_converter(size: str, revision: str):
    from docling.datamodel.accelerator_options import AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import VlmConvertOptions, VlmPipelineOptions
    from docling.datamodel.vlm_engine_options import TransformersVlmEngineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.pipeline.vlm_pipeline import VlmPipeline

    options = VlmConvertOptions.from_preset(
        f"granite_docling_v2_{size.lower()}",
        engine_options=TransformersVlmEngineOptions(compile_model=False),
    )
    options.model_spec = options.model_spec.model_copy(
        deep=True, update={"revision": revision}
    )
    if size == "500M":
        options.model_spec.extra_generation_config["extra_processor_kwargs"] = {
            "fine_route": "auto"
        }

    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(
                pipeline_cls=VlmPipeline,
                pipeline_options=VlmPipelineOptions(
                    accelerator_options=AcceleratorOptions(device="cuda"),
                    vlm_options=options,
                ),
            )
        }
    )


def convert_granite(
    pdf: Path, pages: tuple[int, int], size: str, revision: str
) -> tuple[str, float]:
    from docling.datamodel.base_models import ConversionStatus
    from docling.datamodel.settings import scoped, settings

    started = perf_counter()
    converter = build_granite_converter(size, revision)
    try:
        # Keep peak GPU memory bounded when the selected range includes dense pages.
        with scoped(perf=settings.perf.model_copy(update={"page_batch_size": 1})):
            result = converter.convert(pdf, page_range=pages, raises_on_error=False)
        try:
            if result.status != ConversionStatus.SUCCESS:
                errors = "\n".join(error.error_message for error in result.errors)
                raise RuntimeError(f"Granite {size} returned {result.status.value}.\n{errors}")
            markdown = result.document.export_to_markdown(page_break_placeholder="\n\n---\n\n")
        finally:
            result.input.release()
    finally:
        # Drop the single-use pipeline before loading the next model or exiting.
        converter.initialized_pipelines.clear()
    return markdown, perf_counter() - started


def render_report(
    pdf: Path,
    pages: tuple[int, int],
    baseline: Path,
    baseline_lines: tuple[int, int] | None,
    outputs: list[tuple[str, str, str, str]],
) -> str:
    from markdown_it import MarkdownIt

    renderer = MarkdownIt("commonmark", {"html": False}).enable("table").disable("image")
    panels = "\n".join(
        f'<section class="panel"><header><h2 id="{filename}">{escape(label)}</h2>'
        f'<p>{escape(detail)} · <a href="{filename}">Markdown</a></p></header>'
        f'<article tabindex="0" aria-labelledby="{filename}">'
        f'{renderer.render(markdown) or "<p>No Markdown content was extracted.</p>"}'
        '</article></section>'
        for label, detail, filename, markdown in outputs
    )
    book = escape(pdf.stem)
    first, last = pages
    page_label = f"PDF page {first}" if first == last else f"PDF pages {first}–{last}"
    if baseline_lines:
        start, end = baseline_lines
        baseline_note = f"First-run lines {start}–{end} were selected manually."
    else:
        baseline_note = (
            "The first-run column contains the whole book. "
            "Search for a heading to locate the sampled passage."
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{book} · Docling comparison</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 1rem; background: #f3f5f7; color: #182431;
          font: 1rem/1.5 system-ui, sans-serif; }}
  h1 {{ margin: 0; font-size: 1.5rem; }}
  h2 {{ margin: 0; font-size: 1.2rem; }}
  p {{ margin: .4rem 0 1rem; }}
  a {{ color: #135488; }}
  main {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: .75rem; }}
  .panel {{ display: flex; flex-direction: column; min-width: 0; overflow: hidden;
             background: white; border: 1px solid #c8d0d8; border-radius: .5rem; }}
  .panel header {{ padding: .75rem; background: #e7eef5; }}
  .panel header p {{ margin: .25rem 0 0; font-size: .88rem; }}
  article {{ height: 72vh; overflow: auto; padding: 1rem; overflow-wrap: anywhere; }}
  table {{ border-collapse: collapse; margin-bottom: 1rem; }}
  th, td {{ border: 1px solid #c8d0d8; padding: .25rem .4rem; text-align: left; }}
  pre {{ white-space: pre-wrap; }}
  @media (max-width: 800px) {{ main {{ grid-template-columns: 1fr; }} }}
</style>
</head>
<body>
<h1>{book}</h1>
<p>{page_label} · <a href="{escape(pdf.as_uri())}#page={first}">Source PDF</a> ·
<a href="{escape(baseline.as_uri())}">Archived first-run Markdown</a></p>
<p>{baseline_note}</p>
<main>{panels}</main>
</body>
</html>
"""


def compare(
    pdf: Path,
    pages: tuple[int, int],
    baseline: Path,
    baseline_lines: tuple[int, int] | None,
) -> Path:
    import pypdfium2

    if not pdf.is_file() or pdf.suffix.lower() != ".pdf":
        raise ValueError(f"Expected a PDF file at {pdf}.")
    if not baseline.is_file():
        raise ValueError(f"No archived Markdown at {baseline}. Supply it with --baseline.")
    with pypdfium2.PdfDocument(pdf) as source:
        if pages[1] > len(source):
            raise ValueError(f"The PDF has {len(source)} pages. Adjust --pages.")

    original = baseline.read_text(encoding="utf-8")
    baseline_detail = "Whole book"
    if baseline_lines:
        first, last = baseline_lines
        lines = original.splitlines(keepends=True)
        if last > len(lines):
            raise ValueError(
                f"The first-run Markdown has {len(lines)} lines. Adjust --baseline-lines."
            )
        original = "".join(lines[first - 1 : last])
        baseline_detail = f"Lines {first}–{last}"
    outputs = [("First run", baseline_detail, "first-run.md", original)]

    import torch
    from huggingface_hub import try_to_load_from_cache

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable. Check the Granite environment and NVIDIA driver.")
    for size, revision in MODELS:
        weight = try_to_load_from_cache(model_repo(size), "model.safetensors", revision=revision)
        if not isinstance(weight, str):
            raise RuntimeError(f"Granite {size} is missing. Run `python -m src.compare download` first.")
    for size, revision in MODELS:
        print(f"Converting PDF pages {pages[0]}-{pages[1]} with Granite {size}", flush=True)
        markdown, elapsed = convert_granite(pdf, pages, size, revision)
        outputs.append((
            f"Granite {size}",
            f"{elapsed:.1f} s including model load",
            f"granite-{size.lower()}.md",
            markdown,
        ))
        gc.collect()
        torch.cuda.empty_cache()

    report = render_report(pdf, pages, baseline, baseline_lines, outputs)
    run_dir = COMPARISONS / f"{pdf.stem[:60]}-p{pages[0]}-{pages[1]}-{uuid4().hex[:12]}"
    # Inherit workspace permissions so the report opens in the user's browser.
    run_dir.mkdir(parents=True)
    for _, _, filename, markdown in outputs:
        (run_dir / filename).write_text(markdown, encoding="utf-8")
    html_path = run_dir / "comparison.html"
    html_path.write_text(report, encoding="utf-8")
    return html_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("download", help="Cache both Granite model checkpoints.")
    run = commands.add_parser("run", help="Compare selected PDF pages and write a local HTML report.")
    run.add_argument("pdf", type=Path)
    run.add_argument("--pages", required=True, type=parse_range, help="PDF page or range, starting at 1.")
    run.add_argument(
        "--baseline", type=Path,
        help="First-run Markdown path. Defaults to the archived file for this book.",
    )
    run.add_argument(
        "--baseline-lines", type=parse_range,
        help="Optional first-run line or range, starting at 1.",
    )
    args = parser.parse_args()

    os.environ.setdefault("HF_HOME", str(ROOT / ".granite-cache"))
    if args.command == "download":
        download_models()
    else:
        configure_offline_inference()
        baseline = args.baseline or FIRST_RUN / f"{args.pdf.stem}.md"
        try:
            report = compare(
                args.pdf.resolve(), args.pages, baseline.resolve(), args.baseline_lines
            )
        except (ValueError, RuntimeError) as error:
            run.exit(1, f"{error}\n")
        print(f"Open {report}")


def configure_offline_inference() -> None:
    os.environ.setdefault("HF_HOME", str(ROOT / ".granite-cache"))
    os.environ["HF_HUB_OFFLINE"] = "1"
    # Use PyTorch's packaged kernels so inference needs only the cached checkpoints.
    os.environ["USE_HUB_KERNELS"] = "NO"


if __name__ == "__main__":
    main()
