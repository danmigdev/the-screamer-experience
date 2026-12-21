# Third-party notices

The Screamer Experience's own code is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE).
The components below keep their own licences. None of them is stored in this repository: the build
downloads or uses them on your machine.

| Component | How it is used | Licence and terms |
|---|---|---|
| [ymfm (7c14828)](https://github.com/aaronsgiles/ymfm/tree/7c14828549bcfc0fde5347aa32518eb25386d68b) | Source builds fetch and verify the FM chip library, then link it into `tse.exe` to render timed OPL register writes. | [BSD-3-Clause](https://github.com/aaronsgiles/ymfm/blob/7c14828549bcfc0fde5347aa32518eb25386d68b/LICENSE). The Windows ZIP includes the copyright, conditions and disclaimer in `licenses/ymfm/LICENSE`. Preserve them in source distributions. Endorsement requires prior written permission. |
| NVIDIA Streamline SDK (v2.14.16) | Source builds fetch the SDK from NVIDIA. The Windows ZIP includes the integration and offers a separate [runtime installation](README.md#optional-dlss-on-windows). | The ZIP includes the SDK licence at `licenses/nvidia-streamline/license.txt` and component notices at `licenses/nvidia-streamline/3rd-party-licenses.md`. |
| NVIDIA DLSS (`nvngx_dlss.dll`, delivered with Streamline) | Optional upscaling and anti-aliasing at run time. | NVIDIA RTX SDKs License (`bin/nvngx_dlss.license.txt`). Applications that use DLSS must attribute it and show the NVIDIA marks on splash screens, in the about box (if present) and in the credits. |
| Microsoft DirectX Shader Compiler (`dxc`) | Compiles the shaders at build time; part of the Windows SDK. | Microsoft Windows SDK licence terms. |
| [Python 3.12.6](https://www.python.org/downloads/release/python-3126/), [NumPy 2.5.5](https://pypi.org/project/numpy/2.5.5/), [Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/), [SciPy 1.18.1](https://pypi.org/project/scipy/1.18.1/) | Optional [private runtime](docs/INSTALLATION.md#private-python-runtime) for local generation. Setup downloads the embeddable interpreter from python.org and wheels from PyPI. The Windows ZIP contains none of these downloads. | Python (PSF License), NumPy (BSD-3-Clause, 0BSD, MIT, Zlib, CC0-1.0), Pillow (MIT-CMU) and SciPy (BSD-3-Clause). See `LICENSE.txt` and the licence files in each wheel's `.dist-info` directory for additional component notices. |
| Upscayl NCNN/Vulkan backend (`upscayl-bin.exe`) | Standalone executable for local Real-ESRGAN upscaling. Setup downloads it from [Upscayl 2.15.0](https://github.com/upscayl/upscayl/tree/4f39acfc6f88260d105920a64deff8431d5e1544/resources/win/bin). | [Upscayl identifies the backend as AGPLv3](https://github.com/upscayl/upscayl/blob/v2.15.0/README.md#L175-L178). See [backend source and licence](https://github.com/upscayl/upscayl-ncnn). |
| Microsoft OpenMP runtime (`vcomp140.dll`) | Setup downloads the release DLL from the same [upstream Windows directory](https://github.com/upscayl/upscayl/tree/4f39acfc6f88260d105920a64deff8431d5e1544/resources/win/bin) for the backend. | [Microsoft Visual C++ Runtime 2015–2022 terms](https://visualstudio.microsoft.com/license-terms/vs2022-cruntime/). |
| Upscayl Standard 4× (`upscayl-standard-4x.bin` and `.param`) | Setup downloads the weights and parameters from [Upscayl's model directory](https://github.com/upscayl/upscayl/tree/4f39acfc6f88260d105920a64deff8431d5e1544/resources/models). Upstream [renamed Real-ESRGAN x4plus](https://github.com/upscayl/upscayl/commit/6cfaf45b2aae2847cba4f2313b57ca20a0ddd79c) without changing either file. | Upscayl includes [Xintao Wang's BSD-3-Clause Real-ESRGAN notice](https://github.com/upscayl/upscayl/blob/v2.15.0/Real-ESRGAN_LICENSE.txt). We found no separate terms for these weights. |
| PyTorch | Runs the music tools' models in their own user-managed environments. | BSD-3-Clause. |
| ACE-Step 1.5 and its weights | Optional: `tools/gen_music.py` and `tools/music_style.py` generate new music from text descriptions, in ACE-Step's own environment created by the user; the weights are downloaded from Hugging Face by the tool. | MIT (code and weights); its text encoder Qwen3-Embedding-0.6B: Apache-2.0. |
| FFmpeg | Optional: `tse.exe --record` sends the frames to an `ffmpeg.exe` the user installed (found on `PATH` or given with `--ffmpeg`); it runs as a separate program. | LGPL-2.1 or later, or GPL, depending on how the user's build was configured. |

The Windows ZIP excludes all four Upscayl files. [Setup](docs/INSTALLATION.md#real-esrgan-and-cpu-bicubic)
downloads them only on request. Any proposal to redistribute the executable, runtime or weights
requires a separate review of the applicable terms.

Screamer and its data belong to their rights holders. They are not part of this project and never
distributed by it; each user generates the game-derived content locally from their own copy.

If you add a dependency, add it here with its licence, how it is obtained, and what it requires.
