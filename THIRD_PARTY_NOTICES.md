# Third-party notices

The Screamer Experience's own code is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE).
The components below keep their own licences. None of them is stored in this repository: the build
downloads or uses them on your machine.

| Component | How it is used | Licence and terms |
|---|---|---|
| NVIDIA Streamline SDK (v2.14.16) | Source builds fetch the SDK from NVIDIA. The Windows ZIP includes the integration and offers a separate [runtime installation](README.md#optional-dlss-on-windows). | The ZIP includes the SDK licence at `licenses/nvidia-streamline/license.txt` and component notices at `licenses/nvidia-streamline/3rd-party-licenses.md`. |
| NVIDIA DLSS (`nvngx_dlss.dll`, delivered with Streamline) | Optional upscaling and anti-aliasing at run time. | NVIDIA RTX SDKs License (`bin/nvngx_dlss.license.txt`). Applications that use DLSS must attribute it and show the NVIDIA marks on splash screens, in the about box (if present) and in the credits. |
| Microsoft DirectX Shader Compiler (`dxc`) | Compiles the shaders at build time; part of the Windows SDK. | Microsoft Windows SDK licence terms. |
| [Python 3.12.6](https://www.python.org/downloads/release/python-3126/), [NumPy 2.5.5](https://pypi.org/project/numpy/2.5.5/), [Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/), [SciPy 1.18.1](https://pypi.org/project/scipy/1.18.1/) | Optional [private runtime](docs/INSTALLATION.md#private-python-runtime) for local generation. Setup downloads the embeddable interpreter from python.org and wheels from PyPI. The Windows ZIP contains none of these downloads. | Python (PSF License), NumPy (BSD-3-Clause, 0BSD, MIT, Zlib, CC0-1.0), Pillow (MIT-CMU) and SciPy (BSD-3-Clause). See `LICENSE.txt` and the licence files in each wheel's `.dist-info` directory for additional component notices. |
| Real-ESRGAN and its models | Optional HD upscaling during the local generation, provisioned by the user (see [docs/REALESRGAN.md](docs/REALESRGAN.md)). | BSD-3-Clause (Real-ESRGAN); see the tool's and the models' own licence files. |
| PyTorch | Runs Real-ESRGAN and the music tools' models; installed by the user in those tools' own environments. | BSD-3-Clause. |
| ACE-Step 1.5 and its weights | Optional: `tools/gen_music.py` and `tools/music_style.py` generate new music from text descriptions, in ACE-Step's own environment created by the user; the weights are downloaded from Hugging Face by the tool. | MIT (code and weights); its text encoder Qwen3-Embedding-0.6B: Apache-2.0. |
| FFmpeg | Optional: `tse.exe --record` sends the frames to an `ffmpeg.exe` the user installed (found on `PATH` or given with `--ffmpeg`); it runs as a separate program. | LGPL-2.1 or later, or GPL, depending on how the user's build was configured. |

Screamer and its data belong to their rights holders. They are not part of this project and never
distributed by it; each user generates the game-derived content locally from their own copy.

If you add a dependency, add it here with its licence, how it is obtained, and what it requires.
