@echo off
cd /d C:\Users\shuhe\tmp\vp-poc-376-lib
set UV=C:\Users\shuhe\.local\bin\uv.exe
%UV% venv --python 3.12 nemo-venv
%UV% pip install --python nemo-venv\Scripts\python.exe "torch==2.11.0+cu128" "torchaudio==2.11.0+cu128" "nemo-toolkit[asr]==3.0.0" --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match
nemo-venv\Scripts\python.exe -c "import torch, nemo; print(torch.__version__, torch.cuda.is_available(), nemo.__version__)"
