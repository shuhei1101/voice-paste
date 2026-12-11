@echo off
cd /d C:\Users\shuhe\tmp\vp-poc-376-lib
set UV=C:\Users\shuhe\.local\bin\uv.exe
%UV% venv --python 3.12 nemotron-venv
%UV% pip install --python nemotron-venv\Scripts\python.exe "torch==2.11.0+cu128" "transformers>=5.27" numpy --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match
nemotron-venv\Scripts\python.exe -c "import torch, transformers; print(torch.__version__, torch.cuda.is_available(), transformers.__version__)"
