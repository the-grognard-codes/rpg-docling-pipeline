"""Convert every PDF in the raw folder with the cached Granite Docling V2 2B model."""

import argparse
import gc
import hashlib
import msvcrt
from pathlib import Path
from time import perf_counter

from src.compare import MODELS, ROOT, build_granite_converter, configure_offline_inference


RAW = ROOT / "data" / "raw"
OUTPUT = ROOT / "data" / "processed" / "granite-2b"


def book_order(pdf: Path) -> tuple[int, str]:
    name = pdf.stem.casefold()
    if name == "heroes unlimited - rpg - 2e":
        return 0, name
    if name.startswith("heroes unlimited"):
        return 1, name
    if name == "aliens unlimited":
        return 2, name
    return 3, name


def write_markdown(path: Path, markdown: str) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(markdown, encoding="utf-8")
    temporary.replace(path)


def convert_page(converter, pdf: Path, page: int) -> str:
    from docling.datamodel.base_models import ConversionStatus

    result = converter.convert(pdf, page_range=(page, page), raises_on_error=False)
    try:
        if result.status != ConversionStatus.SUCCESS or list(result.document.pages) != [page]:
            details = "; ".join(error.error_message for error in result.errors)
            raise RuntimeError(f"{result.status.value} {details}".strip())
        return result.document.export_to_markdown().strip()
    finally:
        result.input.release()


def convert_book(converter, pdf: Path, output: Path, revision: str) -> list[int]:
    import pypdfium2

    with pdf.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    with pypdfium2.PdfDocument(pdf) as source:
        page_count = len(source)
    if not page_count:
        raise ValueError(f"{pdf.name} has no pages")

    checkpoints = output / ".pages" / pdf.stem / f"{revision}-{digest}"
    checkpoints.mkdir(parents=True, exist_ok=True)
    pages = [checkpoints / f"{page:05}.md" for page in range(1, page_count + 1)]
    missing = [(page, path) for page, path in enumerate(pages, 1) if not path.is_file()]
    print(f"{pdf.name}: {page_count} pages, {page_count - len(missing)} already saved", flush=True)

    failed = []
    for page, path in missing:
        started = perf_counter()
        try:
            markdown = convert_page(converter, pdf, page)
        except RuntimeError as error:
            failed.append(page)
            print(f"{pdf.stem} page {page}/{page_count} FAILED: {error}", flush=True)
            continue
        write_markdown(path, markdown)
        print(f"{pdf.stem} page {page}/{page_count} saved ({perf_counter() - started:.1f}s)", flush=True)

    if failed:
        print(f"{pdf.name}: {len(failed)} incomplete pages: {failed}", flush=True)
    else:
        content = "\n\n".join(
            f"<!-- PDF page {page} -->\n\n{path.read_text(encoding='utf-8').strip()}".rstrip()
            for page, path in enumerate(pages, 1)
        )
        final_path = output / f"{pdf.stem}.md"
        write_markdown(final_path, content + "\n")
        print(f"Completed {final_path} ({page_count} pages)", flush=True)
    return failed


def run(raw: Path, output: Path) -> bool:
    configure_offline_inference()
    import torch
    from docling.datamodel.settings import scoped, settings
    from huggingface_hub import try_to_load_from_cache

    books = sorted(
        (pdf for pdf in raw.iterdir() if pdf.is_file() and pdf.suffix.lower() == ".pdf"),
        key=book_order,
    )
    if not books:
        raise SystemExit(f"No PDF files in {raw}")
    revision = dict(MODELS)["2B"]
    model = "ibm-granite/granite-docling-v2-2b"
    weight = try_to_load_from_cache(model, "model.safetensors", revision=revision)
    if not isinstance(weight, str):
        raise SystemExit("The 2B model is missing. Run python -m src.compare download first.")
    if not torch.cuda.is_available():
        raise SystemExit("PyTorch cannot access CUDA.")

    output.mkdir(parents=True, exist_ok=True)
    with (output / ".conversion.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit(f"Another conversion is already writing to {output}") from None
        print(f"Using {model} on {torch.cuda.get_device_name(0)} for {len(books)} PDFs", flush=True)
        converter = build_granite_converter("2B", revision)
        incomplete = []
        try:
            with scoped(perf=settings.perf.model_copy(update={"page_batch_size": 1})):
                for pdf in books:
                    try:
                        if convert_book(converter, pdf, output, revision):
                            incomplete.append(pdf.name)
                    except (OSError, ValueError, RuntimeError) as error:
                        incomplete.append(pdf.name)
                        print(f"{pdf.name} FAILED: {error}", flush=True)
        finally:
            converter.initialized_pipelines.clear()
            gc.collect()
            torch.cuda.empty_cache()

    if incomplete:
        print(f"Incomplete books: {', '.join(incomplete)}", flush=True)
    else:
        print(f"Completed all {len(books)} PDFs", flush=True)
    return not incomplete


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.raw_dir.resolve(), args.output_dir.resolve()) else 1)


if __name__ == "__main__":
    main()
