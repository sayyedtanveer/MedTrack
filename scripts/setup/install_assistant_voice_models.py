"""Install the pinned, Apache-licensed Vosk models for MedTrack voice commands."""

from argparse import ArgumentParser
from hashlib import file_digest
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

MODELS = {
    "vosk-model-small-en-in-0.4": "20663dcac4d5cb783a579c54d98339344a688e4ec6e1b4a4b059fd1235454cc7",
    "vosk-model-small-hi-0.22": "7c50a10866889f0ac21d912c20537a055a597ed09fc1d3e5bcd798f9f0017e48",
}


def install_models(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for model, checksum in MODELS.items():
        destination = directory / model
        if destination.joinpath("am", "final.mdl").is_file() and destination.joinpath("conf", "model.conf").is_file():
            print(f"{model} is already installed.")
            continue
        if destination.exists():
            raise ValueError(f"{destination} exists without a complete model. Choose an empty model directory.")
        with TemporaryDirectory(dir=directory) as temp:
            stage = Path(temp).resolve()
            archive = stage / "model.zip"
            url = f"https://alphacephei.com/vosk/models/{model}.zip"
            with urlopen(url, timeout=60) as response, archive.open("wb") as output:
                copyfileobj(response, output)
            with archive.open("rb") as source:
                if file_digest(source, "sha256").hexdigest() != checksum:
                    raise ValueError(f"Unexpected checksum for {model}.")
            with ZipFile(archive) as contents:
                if not all((stage / name).resolve().is_relative_to(stage / model) for name in contents.namelist()):
                    raise ValueError(f"Unexpected file path in {model}.")
                contents.extractall(stage)
            (stage / model).rename(destination)
        print(f"Installed {model}.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Path to use for ASSISTANT_VOICE_MODEL_DIR")
    arguments = parser.parse_args()
    install_models(arguments.directory.resolve())
