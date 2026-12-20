"""Measure a local ZIP without uploading anything or modifying the build."""

from pathlib import Path
from tempfile import TemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

artifact = Path(".aws-sam/build/FoundationFunction")
if not (artifact / "app/handlers/api.py").is_file():
    raise SystemExit("Build FoundationFunction first")
mib = 1024 ** 2
with TemporaryFile() as stream:
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        for file in artifact.rglob("*"):
            if file.is_file():
                archive.write(file, file.relative_to(artifact))
        total = sum(entry.file_size for entry in archive.infolist())
    compressed = stream.tell()
print(f"Uncompressed: {total:,} bytes ({total / mib:.2f} MiB)")
print(f"ZIP: {compressed:,} bytes ({compressed / mib:.2f} MiB)")
if total >= 250 * mib:
    raise SystemExit("Lambda uncompressed size limit reached")
print(f"Remaining before layers: {(250 * mib - total) / mib:.2f} MiB")
if compressed > 50 * mib:
    print("Cloud deployment would require S3-backed packaging. Direct ZIP upload exceeds 50 MiB.")
